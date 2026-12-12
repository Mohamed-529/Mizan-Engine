"""
ChronoGuard — Adversarial & Hardening Test Suite.

Covers critical execution paths:
  - Per-job Critical-Path Reconstruction (zero double-counting partition invariant)
  - Multicore CPU migration tracking & priority-inversion blocker attribution
  - Incomplete / truncated job windows & missing USREVENT markers -> INCONCLUSIVE
  - Corrupt / dropped-buffer / missing traces -> integrity_ok=False
  - High-variance & excessive trace-overhead INCONCLUSIVE guards
  - Unreachable QNX target health check (graceful failure, no crash)
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from chronoguard.critical_path import compute_critical_path_diff, reconstruct_jobs_from_trace
from chronoguard.gate import evaluate_release_gate
from chronoguard.models import (
    EnvironmentFingerprint,
    FailureCategory,
    GateStatus,
    SampleRecord,
    TimingContract,
    TraceSummary,
)
from chronoguard.orchestrator import QNXOrchestrator, TargetConfig
from chronoguard.stats_engine import compare_distributions
from chronoguard.trace_parser import parse_traceprinter_file


def _env() -> EnvironmentFingerprint:
    return EnvironmentFingerprint(
        target_host="127.0.0.1:2222",
        target_uname="QNX noname 8.0.0 x86pc x86_64",
        qnx_version="8.0.0",
        cycles_per_sec=1_000_000,
        cpu_count=2,
        is_virtualized=True,
        timestamp_utc="2026-12-13T06:00:00Z",
    )


class TestCriticalPathAndHardening(unittest.TestCase):
    def test_critical_path_zero_double_counting_and_migration(self) -> None:
        # 1 MHz clock -> 1 cycle == 1 us for exact readable assertions
        trace = "\n".join(
            [
                "TRACE_CYCLES_PER_SEC:: 1000000",
                "t:1000 CPU:00 USREVENT        :EVENT:100          , d0:0x0 d1:0x0",
                "t:1100 CPU:00 THREAD          :THMUTEX            pid:500 tid:1 priority:30 policy:1",
                "t:1110 CPU:00 THREAD          :THRUNNING          pid:500 tid:3 priority:15 policy:1",
                "t:2100 CPU:00 THREAD          :THREADY            pid:500 tid:1 priority:30 policy:1",
                "t:2200 CPU:01 THREAD          :THRUNNING          pid:500 tid:1 priority:30 policy:1",
                "t:2400 CPU:01 THREAD          :THREPLY            pid:500 tid:1 priority:30 policy:1",
                "t:2700 CPU:01 THREAD          :THRUNNING          pid:500 tid:1 priority:30 policy:1",
                "t:3000 CPU:01 USREVENT        :EVENT:101          , d0:0x0 d1:0x7d0",
            ]
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "trace.txt"
            p.write_text(trace, encoding="utf-8")
            jobs, incomplete = reconstruct_jobs_from_trace(p, target_pid=500, main_tid=1)
            self.assertEqual(incomplete, 0)
            self.assertEqual(len(jobs), 1)
            job = jobs[0]
            self.assertAlmostEqual(job.duration_us, 2000.0, places=1)
            self.assertAlmostEqual(job.state_totals_us["ON_CPU"], 600.0, places=1)
            self.assertAlmostEqual(job.state_totals_us["MUTEX_WAIT"], 1000.0, places=1)
            self.assertAlmostEqual(job.state_totals_us["READY"], 100.0, places=1)
            self.assertAlmostEqual(job.state_totals_us["IPC_WAIT"], 300.0, places=1)
            self.assertLessEqual(job.accounting_error_us, 0.1)
            self.assertEqual(job.cpu_migrations, 1)
            self.assertEqual(job.priority_inversions, 1)

    def test_incomplete_job_window_is_tracked_not_corrupted(self) -> None:
        trace = "\n".join(
            [
                "TRACE_CYCLES_PER_SEC:: 1000000",
                "t:1000 CPU:00 USREVENT        :EVENT:100          , d0:0x0 d1:0x0",
                "t:1200 CPU:00 THREAD          :THMUTEX            pid:500 tid:1 priority:30 policy:1",
                # Trace ends without EVENT:101
            ]
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "trunc.txt"
            p.write_text(trace, encoding="utf-8")
            jobs, incomplete = reconstruct_jobs_from_trace(p, target_pid=500)
            self.assertEqual(len(jobs), 0)
            self.assertEqual(incomplete, 1)

    def test_missing_markers_returns_inconclusive_critical_path(self) -> None:
        trace = "TRACE_CYCLES_PER_SEC:: 1000000\nt:1000 CPU:00 THREAD :THRUNNING pid:500 tid:1 priority:30 policy:1\n"
        with tempfile.TemporaryDirectory() as td:
            p1 = Path(td) / "b.txt"
            p2 = Path(td) / "c.txt"
            p1.write_text(trace, encoding="utf-8")
            p2.write_text(trace, encoding="utf-8")
            diff = compute_critical_path_diff(p1, p2, 500, 500)
            self.assertEqual(diff.status, "INCONCLUSIVE")

    def test_dropped_trace_buffers_marks_integrity_false(self) -> None:
        trace = (
            "TRACE_CYCLES_PER_SEC:: 1000000\n"
            "TRACE_DROPPED_BUFFERS:: 4\n"
            "t:1000 CPU:00 THREAD :THRUNNING pid:500 tid:1 priority:30 policy:1\n"
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "drop.txt"
            p.write_text(trace, encoding="utf-8")
            summary = parse_traceprinter_file(p, target_pid=500)
            self.assertFalse(summary.integrity_ok)
            self.assertTrue(any("dropped" in w.lower() for w in summary.integrity_warnings))

    def test_excessive_trace_overhead_returns_inconclusive(self) -> None:
        base = [SampleRecord(i, total_us=500.0 + (i % 3), deadline_us=2500.0) for i in range(40)]
        cand = [SampleRecord(i, total_us=510.0 + (i % 3), deadline_us=2500.0) for i in range(40)]
        verdict = evaluate_release_gate(
            "t-overhead",
            TimingContract(max_trace_overhead_pct=20.0),
            _env(),
            compare_distributions(base, cand),
            trace_overhead_pct=38.5,
        )
        self.assertEqual(verdict.status, GateStatus.INCONCLUSIVE)
        self.assertEqual(verdict.exit_code, 2)

    def test_regression_without_valid_trace_emits_inconclusive_causal_finding(self) -> None:
        base = [SampleRecord(i, total_us=500.0 + (i % 3), deadline_us=2500.0) for i in range(40)]
        # Total regresses, but sub-phase breakdown is zeroed (uninstrumented app) & traces are invalid
        cand = [SampleRecord(i, total_us=1900.0 + (i % 3), deadline_us=2500.0) for i in range(40)]
        bad_trace = TraceSummary("missing.txt", 0, 0.0, 1_000_000, None, integrity_ok=False)
        verdict = evaluate_release_gate(
            "t-no-trace",
            TimingContract(),
            _env(),
            compare_distributions(base, cand),
            baseline_trace=bad_trace,
            candidate_trace=bad_trace,
        )
        self.assertEqual(verdict.status, GateStatus.FAIL)
        cats = {f.category for f in verdict.findings}
        self.assertIn(FailureCategory.INCONCLUSIVE, cats)

    def test_unreachable_qnx_target_returns_disconnected_cleanly(self) -> None:
        orch = QNXOrchestrator(TargetConfig(host="127.0.0.1", port=19999), Path.cwd())
        health = orch.check_health()
        self.assertFalse(health["connected"])
        self.assertIn("error", health)


if __name__ == "__main__":
    unittest.main()
