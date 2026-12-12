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
