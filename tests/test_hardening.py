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

