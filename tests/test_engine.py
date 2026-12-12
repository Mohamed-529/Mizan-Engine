"""Unit tests for ChronoGuard statistical engine, trace parser, causal engine, and release gate."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from chronoguard.gate import evaluate_release_gate, write_junit_xml, write_markdown_report
from chronoguard.models import (
    EnvironmentFingerprint,
    FailureCategory,
    GateStatus,
    SampleRecord,
    TimingContract,
    TraceSummary,
)
from chronoguard.stats_engine import compare_distributions, mann_whitney_u
from chronoguard.trace_parser import parse_traceprinter_file


def _env() -> EnvironmentFingerprint:
    return EnvironmentFingerprint(
        target_host="127.0.0.1:2222",
        target_uname="QNX noname 8.0.0 x86pc x86_64",
        qnx_version="8.0.0",
        cycles_per_sec=2408837315,
        cpu_count=2,
        is_virtualized=True,
        timestamp_utc="2026-12-13T06:00:00Z",
    )


def _make_samples(base_us: float, count: int = 50, mutex_us: float = 1.0, ipc_us: float = 150.0, comp_us: float = 300.0, deadline_us: float = 2500.0):
    return [
        SampleRecord(
            job_id=i,
            total_us=base_us + (i % 5) * 4.0,
            mutex_wait_us=mutex_us,
            ipc_us=ipc_us,
            compute_us=comp_us,
            deadline_us=deadline_us,
            deadline_missed=(base_us + (i % 5) * 4.0) > deadline_us,
            functional_ok=True,
        )
        for i in range(count)
    ]


class TestChronoGuardEngine(unittest.TestCase):
    def test_clean_pass_verdict(self) -> None:
        base = _make_samples(520.0)
        cand = _make_samples(525.0)
        comp = compare_distributions(base, cand)
        verdict = evaluate_release_gate("t-pass", TimingContract(), _env(), comp)
        self.assertEqual(verdict.status, GateStatus.PASS)
        self.assertEqual(verdict.exit_code, 0)
        self.assertEqual(verdict.findings, [])

    def test_mutex_contention_fail_and_diagnosis(self) -> None:
        base = _make_samples(520.0, mutex_us=0.5)
        cand = _make_samples(2650.0, mutex_us=2100.0)
        comp = compare_distributions(base, cand)
        b_trace = TraceSummary("b.txt", 5000, 1e6, 2400000000, 100, mutex_block_max_us=5.0, integrity_ok=True)
        c_trace = TraceSummary(
            "c.txt", 6000, 1e6, 2400000000, 101, mutex_block_max_us=2150.0, priority_inversion_events=12, integrity_ok=True
        )
        verdict = evaluate_release_gate("t-mutex", TimingContract(), _env(), comp, b_trace, c_trace)
        self.assertEqual(verdict.status, GateStatus.FAIL)
        self.assertEqual(verdict.exit_code, 1)
        cats = {f.category for f in verdict.findings}
        self.assertIn(FailureCategory.DEADLINE_VIOLATION, cats)
        self.assertIn(FailureCategory.MUTEX_CONTENTION, cats)

    def test_ipc_delay_diagnosis(self) -> None:
        base = _make_samples(520.0, ipc_us=150.0)
        cand = _make_samples(2900.0, ipc_us=2550.0)
        comp = compare_distributions(base, cand)
        b_trace = TraceSummary("b.txt", 5000, 1e6, 2400000000, 100, ipc_send_reply_max_us=180.0, integrity_ok=True)
        c_trace = TraceSummary("c.txt", 6000, 1e6, 2400000000, 101, ipc_send_reply_max_us=2700.0, integrity_ok=True)
        verdict = evaluate_release_gate("t-ipc", TimingContract(), _env(), comp, b_trace, c_trace)
        self.assertEqual(verdict.status, GateStatus.FAIL)
        cats = {f.category for f in verdict.findings}
        self.assertIn(FailureCategory.IPC_SERVICE_DELAY, cats)

    def test_inconclusive_on_high_baseline_variance(self) -> None:
        base = [
            SampleRecord(i, total_us=200.0 if i % 2 == 0 else 1400.0, deadline_us=2500.0)
            for i in range(50)
        ]
        cand = _make_samples(600.0)
        comp = compare_distributions(base, cand)
        verdict = evaluate_release_gate("t-noisy", TimingContract(max_baseline_cv=0.30), _env(), comp)
        self.assertEqual(verdict.status, GateStatus.INCONCLUSIVE)
        self.assertEqual(verdict.exit_code, 2)

    def test_trace_parser_decodes_real_qnx8_format(self) -> None:
        sample_trace = "\n".join(
            [
                "TRACE_CYCLES_PER_SEC:: 1000000",
                "t:0x00000100 CPU:01 USREVENT        :EVENT:100          STR:\"\", d0:0x00000000 d1:0x00000003",
                "t:0x00000110 CPU:01 THREAD          :THMUTEX            pid:500 tid:1 priority:30 policy:1",
                "t:0x00000120 CPU:01 THREAD          :THRUNNING          pid:500 tid:3 priority:15 policy:1",
                "t:0x00000900 CPU:01 THREAD          :THREADY            pid:500 tid:1 priority:30 policy:1",
                "t:0x00000910 CPU:01 THREAD          :THRUNNING          pid:500 tid:1 priority:30 policy:1",
                "t:0x00000950 CPU:01 USREVENT        :EVENT:101          STR:\"\", d0:0x00000000 d1:0x00000850",
            ]
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "trace.txt"
            p.write_text(sample_trace, encoding="utf-8")
            summary = parse_traceprinter_file(p, target_pid=500)
            self.assertTrue(summary.integrity_ok)
            self.assertEqual(summary.usr_job_starts, 1)
            self.assertEqual(summary.usr_job_ends, 1)
            self.assertGreater(summary.mutex_block_max_us, 1900.0)
            self.assertEqual(summary.priority_inversion_events, 1)

    def test_empty_trace_marks_integrity_false(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "empty.txt"
            p.write_text("", encoding="utf-8")
            summary = parse_traceprinter_file(p)
            self.assertFalse(summary.integrity_ok)

    def test_report_exporters(self) -> None:
        base = _make_samples(520.0)
        cand = _make_samples(2650.0, mutex_us=2100.0)
        verdict = evaluate_release_gate("t-exp", TimingContract(), _env(), compare_distributions(base, cand))
        with tempfile.TemporaryDirectory() as td:
            j = write_junit_xml(verdict, Path(td) / "junit.xml")
            m = write_markdown_report(verdict, Path(td) / "report.md")
            self.assertIn("failure", j.read_text(encoding="utf-8"))
            self.assertIn("ChronoGuard Engineering Report", m.read_text(encoding="utf-8"))

    def test_mann_whitney_detects_shift(self) -> None:
        u, p = mann_whitney_u([10, 11, 12, 13, 14, 15], [50, 51, 52, 53, 54, 55])
        self.assertEqual(u, 0.0)
        self.assertLess(p, 0.01)


if __name__ == "__main__":
    unittest.main()
