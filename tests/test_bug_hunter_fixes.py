"""TDD regression tests for security, bug-hunter, and code-quality audit fixes."""

from __future__ import annotations

import json
import socket
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from chronoguard.cli import main as cli_main
from chronoguard.critical_path import reconstruct_jobs_from_trace
from chronoguard.gate import evaluate_release_gate
from chronoguard.models import (
    EnvironmentFingerprint,
    FailureCategory,
    GateStatus,
    SampleRecord,
    TimingContract,
)
from chronoguard.orchestrator import (
    ALLOWED_WORKLOAD_MODES,
    QNXOrchestrator,
    TargetConfig,
    is_path_within,
    validate_target_config,
)
from chronoguard.stats_engine import compare_distributions, summarize_samples


def _env() -> EnvironmentFingerprint:
    return EnvironmentFingerprint(
        target_host="127.0.0.1:2222",
        target_uname="QNX noname 8.0.0 x86pc x86_64",
        qnx_version="8.0.0",
        cycles_per_sec=1_000_000,
        cpu_count=2,
        is_virtualized=True,
        timestamp_utc="2026-12-13T07:00:00Z",
    )


class TestBugHunterFixes(unittest.TestCase):
    def test_sibling_prefix_path_traversal_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            runs = base / "runs"
            sibling = base / "runs_evil"
            runs.mkdir()
            sibling.mkdir()
            self.assertTrue(is_path_within(runs / "ok", runs))
            self.assertFalse(is_path_within(sibling, runs))
            self.assertFalse(is_path_within(sibling / "report.json", runs))

    def test_ssh_option_injection_in_target_config_rejected(self) -> None:
        with self.assertRaises(ValueError):
            validate_target_config(TargetConfig(host="-oProxyCommand=id", port=2222, user="root"))
        with self.assertRaises(ValueError):
            validate_target_config(TargetConfig(host="127.0.0.1", port=2222, user="-oPermitLocalCommand=yes"))
        with self.assertRaises(ValueError):
            validate_target_config(TargetConfig(host="127.0.0.1;id", port=2222, user="root"))
        with self.assertRaises(ValueError):
            validate_target_config(TargetConfig(host="127.0.0.1", port=70000, user="root"))
        validate_target_config(TargetConfig(host="127.0.0.1", port=2222, user="root"))

    def test_all_11_modes_allowed(self) -> None:
        expected = {
            "baseline",
            "exec_slowdown",
            "ipc_delay",
            "mutex_contention",
            "cpu_contention",
            "transitive_pi",
            "tail_spike",
            "memory_pressure",
            "soak_drift",
            "deadlock_ab_ba",
            "combined_fault",
        }
        self.assertEqual(ALLOWED_WORKLOAD_MODES, expected)

    def test_cross_process_usrevent_does_not_corrupt_target_job(self) -> None:
        trace = "\n".join(
            [
                "TRACE_CYCLES_PER_SEC:: 1000000",
                "t:900 CPU:00 THREAD :THRUNNING pid:999 tid:1 priority:10 policy:1",
                "t:1000 CPU:01 THREAD :THRUNNING pid:500 tid:1 priority:30 policy:1",
                "t:1010 CPU:01 USREVENT :EVENT:100 , d0:0x0 d1:0x0",
                # Foreign process pid=999 emits USREVENT:100 on CPU 00 mid-job -> must be ignored!
                "t:1200 CPU:00 USREVENT :EVENT:100 , d0:0x9 d1:0x0",
                "t:1500 CPU:01 USREVENT :EVENT:101 , d0:0x0 d1:0x1ea",
            ]
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "cross_proc.txt"
            p.write_text(trace, encoding="utf-8")
            jobs, incomplete = reconstruct_jobs_from_trace(p, target_pid=500, main_tid=1)
            self.assertEqual(incomplete, 0)
            self.assertEqual(len(jobs), 1)
            self.assertEqual(jobs[0].job_id, 0)
            self.assertAlmostEqual(jobs[0].duration_us, 490.0, places=1)

    def test_sawtooth_bursty_runs_do_not_trigger_false_soak_degradation(self) -> None:
        base = [SampleRecord(i, total_us=500.0 + (i % 5) * 3.0, deadline_us=2500.0) for i in range(90)]
        # Two concatenated runs where run 2 has high non-monotonic mutex contention spikes,
        # but neither run has monotonic drift (early vs late inside each run is noisy, not monotonic)
        cand = []
        for r in range(2):
            for i in range(45):
                # Alternating spikes in run 2, clean in run 1 -> sawtooth inter-run shift, not monotonic soak drift
                val = 2600.0 if (r == 1 and i % 3 == 0) else 520.0
                cand.append(
                    SampleRecord(
                        job_id=r * 45 + i,
                        total_us=val,
                        mutex_wait_us=2000.0 if val > 1000.0 else 1.0,
                        deadline_us=2500.0,
                        deadline_missed=(val > 2500.0),
                    )
                )
        comp = compare_distributions(base, cand)
        verdict = evaluate_release_gate("t-sawtooth", TimingContract(), _env(), comp)
        cats = {f.category for f in verdict.findings}
        self.assertNotIn(FailureCategory.SOAK_DEGRADATION, cats)

    def test_genuine_monotonic_soak_drift_triggers_soak_degradation(self) -> None:
        base = [SampleRecord(i, total_us=500.0 + (i % 3), compute_us=300.0, deadline_us=2500.0) for i in range(60)]
        cand = [
            SampleRecord(
                job_id=i,
                total_us=500.0 + i * 32.0,
                compute_us=300.0 + i * 32.0,
                deadline_us=2500.0,
                deadline_missed=(500.0 + i * 32.0) > 2500.0,
            )
            for i in range(60)
        ]
        summ = summarize_samples(cand)
        self.assertGreaterEqual(summ.soak_rank_corr, 0.9)
        verdict = evaluate_release_gate("t-drift", TimingContract(), _env(), compare_distributions(base, cand))
        self.assertIn(FailureCategory.SOAK_DEGRADATION, {f.category for f in verdict.findings})

    def test_cli_analyze_offline_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            rdir = Path(td) / "sample-run"
            rdir.mkdir()
            base_lines = [
                json.dumps({"type": "meta", "pid": 100, "cycles_per_sec": 1000000}),
                *[
                    json.dumps(
                        {
                            "type": "sample",
                            "job_id": i,
                            "total_us": 500.0 + (i % 3),
                            "deadline_us": 2500.0,
                            "deadline_missed": 0,
                            "functional_ok": 1,
                        }
                    )
                    for i in range(40)
                ],
            ]
            cand_lines = [
                json.dumps({"type": "meta", "pid": 101, "cycles_per_sec": 1000000}),
                *[
                    json.dumps(
                        {
                            "type": "sample",
                            "job_id": i,
                            "total_us": 2800.0 + (i % 3),
                            "compute_us": 2500.0,
                            "deadline_us": 2500.0,
                            "deadline_missed": 1,
                            "functional_ok": 1,
                        }
                    )
                    for i in range(40)
                ],
            ]
            (rdir / "baseline_samples.jsonl").write_text("\n".join(base_lines), encoding="utf-8")
            (rdir / "candidate_samples.jsonl").write_text("\n".join(cand_lines), encoding="utf-8")
            rc = cli_main(["analyze", "--run-dir", str(rdir)])
            self.assertEqual(rc, 1)
            self.assertTrue((rdir / "report.json").exists())
            self.assertTrue((rdir / "junit.xml").exists())
            self.assertTrue((rdir / "report.md").exists())

    def test_http_server_negative_content_length_nan_and_security_headers(self) -> None:
        from chronoguard.server import make_http_server

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "runs" / "ok-run").mkdir(parents=True)
            (ws / "runs" / "ok-run" / "report.json").write_text(json.dumps({"run_id": "ok-run"}), encoding="utf-8")
            (ws / "runs" / "ok-run" / "report.md").write_text("# Report\n", encoding="utf-8")
            srv = make_http_server(ws, TargetConfig(), host="127.0.0.1", port=0)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                # 1. Negative Content-Length via raw socket -> 400
                with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
                    s.sendall(
                        b"POST /api/runs/execute HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: -5\r\nConnection: close\r\n\r\n"
                    )
                    raw = s.recv(2048).decode("utf-8", errors="replace")
                    self.assertIn("400", raw.splitlines()[0])
                    self.assertIn("X-Content-Type-Options: nosniff", raw)

                # 2. NaN deadline_us -> 400
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/runs/execute",
                    data=json.dumps({"baseline_mode": "baseline", "candidate_mode": "baseline", "deadline_us": "NaN"}).encode(),
                    method="POST",
                    headers={"Content-Type": "application/json"},
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req, timeout=5)
                self.assertEqual(ctx.exception.code, 400)

                # 3. Artifact download must not send wildcard CORS
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/runs/ok-run/artifact/report.md", timeout=5) as r:
                    self.assertEqual(r.status, 200)
                    self.assertNotEqual(r.headers.get("Access-Control-Allow-Origin"), "*")
                    self.assertEqual(r.headers.get("X-Content-Type-Options"), "nosniff")
                    self.assertEqual(r.headers.get("X-Frame-Options"), "DENY")
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
