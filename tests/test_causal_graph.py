"""
ChronoGuard — Unit Tests for Cross-Thread Causal Dependency Graph & 14-Category Detection.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from chronoguard.causal_graph import build_causal_graph
from chronoguard.gate import evaluate_release_gate
from chronoguard.models import (
    EnvironmentFingerprint,
    FailureCategory,
    GateStatus,
    SampleRecord,
    TimingContract,
    TraceSummary,
)
from chronoguard.stats_engine import compare_distributions


def _env() -> EnvironmentFingerprint:
    return EnvironmentFingerprint(
        target_host="127.0.0.1:2222",
        target_uname="QNX noname 8.0.0 x86pc x86_64",
        qnx_version="8.0.0",
        cycles_per_sec=1_000_000,
        cpu_count=2,
        is_virtualized=True,
        timestamp_utc="2026-12-13T06:40:00Z",
    )


class TestCausalGraphAndExpandedDetection(unittest.TestCase):
    def test_transitive_priority_inversion_4_hop_chain(self) -> None:
        # 1 MHz clock -> 1 cycle == 1 us
        # tid:1 (prio 30) sends IPC -> tid:2 (prio 31) blocks on THMUTEX ->
        # tid:3 (prio 15) owns mutex, gets preempted by tid:4 (prio 22), then unlocks mutex -> tid:2 replies
        trace = "\n".join(
            [
                "TRACE_CYCLES_PER_SEC:: 1000000",
                "t:1000 CPU:00 THREAD :THRUNNING pid:900 tid:1 priority:30 policy:1",
                "t:1050 CPU:00 THREAD :THREPLY pid:900 tid:1 priority:30 policy:1",
                "t:1060 CPU:00 THREAD :THRUNNING pid:900 tid:2 priority:31 policy:1",
                "t:1100 CPU:00 THREAD :THMUTEX pid:900 tid:2 priority:31 policy:1",
                "t:1110 CPU:00 THREAD :THRUNNING pid:900 tid:3 priority:15 policy:1",
                "t:1500 CPU:00 THREAD :THREADY pid:900 tid:3 priority:15 policy:1",
                "t:1510 CPU:00 THREAD :THRUNNING pid:900 tid:4 priority:22 policy:1",
                "t:2500 CPU:00 THREAD :THRUNNING pid:900 tid:3 priority:15 policy:1",
                "t:3200 CPU:00 KER_CALL :SYNC_MUTEX_UNLOCK/81",
                "t:3210 CPU:00 THREAD :THREADY pid:900 tid:2 priority:31 policy:1",
                "t:3220 CPU:00 THREAD :THRUNNING pid:900 tid:2 priority:31 policy:1",
                "t:3300 CPU:00 COMM :REPLY_MESSAGE tid:1 pid:900",
            ]
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "tpi.txt"
            p.write_text(trace, encoding="utf-8")
            graph = build_causal_graph(p, target_pid=900, main_tid=1)
            self.assertGreaterEqual(len(graph.transitive_chains), 1)
            chain = graph.transitive_chains[0]
            self.assertEqual(chain.chain_type, "TRANSITIVE_PRIORITY_INVERSION")
            self.assertEqual(chain.evidence_level, "DIRECTLY_OBSERVED")
            self.assertEqual(len(chain.hops), 3)

    def test_confirmed_circular_wait_for_deadlock_via_sync_mutex_lock(self) -> None:
        trace = "\n".join(
            [
                "TRACE_CYCLES_PER_SEC:: 1000000",
                "t:1000 CPU:01 KER_CALL :SYNC_MUTEX_LOCK/80",
                "                    sync_p:0x0000002591637010",
                "                     owner:806748165",
                "t:1010 CPU:01 THREAD :THMUTEX pid:901 tid:4 priority:28 policy:1",
                "t:1500 CPU:00 KER_CALL :SYNC_MUTEX_LOCK/80",
                "                    sync_p:0x0000002591637018",
                "                     owner:806748164",
                "t:1510 CPU:00 THREAD :THMUTEX pid:901 tid:5 priority:28 policy:1",
            ]
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "confirmed_dl.txt"
            p.write_text(trace, encoding="utf-8")
            graph = build_causal_graph(p, target_pid=901, main_tid=1)
            self.assertTrue(graph.deadlock_detected)
            self.assertEqual(graph.deadlock_classification, "CONFIRMED_DEADLOCK_CYCLE")
            self.assertEqual(len(graph.deadlock_cycle_edges), 2)
            self.assertEqual(graph.deadlock_cycle_edges[0]["sync_p"], "0x0000002591637010")
            self.assertEqual(graph.deadlock_cycle_edges[1]["sync_p"], "0x0000002591637018")

    def test_prolonged_acyclic_contention_is_not_deadlock(self) -> None:
        # Thread 4 waits 120ms on Thread 5, then unblocks; Thread 5 never waits on Thread 4
        trace = "\n".join(
            [
                "TRACE_CYCLES_PER_SEC:: 1000000",
                "t:1000 CPU:01 KER_CALL :SYNC_MUTEX_LOCK/80",
                "                    sync_p:0x0000002591637010",
                "                     owner:806748165",
                "t:1010 CPU:01 THREAD :THMUTEX pid:901 tid:4 priority:28 policy:1",
                "t:125000 CPU:01 THREAD :THREADY pid:901 tid:4 priority:28 policy:1",
            ]
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "prolonged.txt"
            p.write_text(trace, encoding="utf-8")
            graph = build_causal_graph(p, target_pid=901, main_tid=1)
            self.assertFalse(graph.deadlock_detected)
            self.assertEqual(graph.deadlock_classification, "PROLONGED_CONTENTION")

    def test_suspected_deadlock_without_sync_owner_metadata(self) -> None:
        trace = "\n".join(
            [
                "TRACE_CYCLES_PER_SEC:: 1000000",
                "t:1000 CPU:00 THREAD :THMUTEX pid:901 tid:5 priority:28 policy:1",
                "t:1100 CPU:01 THREAD :THMUTEX pid:901 tid:6 priority:28 policy:1",
                "t:150000 CPU:00 THREAD :THRUNNING pid:1 tid:1 priority:0 policy:1",
            ]
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "dl.txt"
            p.write_text(trace, encoding="utf-8")
            graph = build_causal_graph(p, target_pid=901, main_tid=1)
            self.assertTrue(graph.deadlock_detected)
            self.assertEqual(graph.deadlock_classification, "SUSPECTED_DEADLOCK")
            self.assertEqual(len(graph.deadlock_threads), 2)

    def test_interrupt_interference_positive_and_negative(self) -> None:
        base = [SampleRecord(i, total_us=500.0, deadline_us=2500.0) for i in range(45)]
        cand = [SampleRecord(i, total_us=700.0, deadline_us=2500.0) for i in range(45)]
        pos = evaluate_release_gate(
            "t-intr-pos",
            TimingContract(),
            _env(),
            compare_distributions(base, cand),
            baseline_graph={"interrupt_total_us": 500.0, "interrupt_ist_events": 7, "interrupt_ist_total_us": 100.0},
            candidate_graph={"interrupt_total_us": 2600.0, "interrupt_ist_events": 258, "interrupt_ist_total_us": 1800.0},
        )
        self.assertIn(FailureCategory.INTERRUPT_INTERFERENCE, {f.category for f in pos.findings})
        neg = evaluate_release_gate(
            "t-intr-neg",
            TimingContract(),
            _env(),
            compare_distributions(base, base),
            baseline_graph={"interrupt_total_us": 500.0, "interrupt_ist_events": 7, "interrupt_ist_total_us": 100.0},
            candidate_graph={"interrupt_total_us": 520.0, "interrupt_ist_events": 8, "interrupt_ist_total_us": 110.0},
        )
        self.assertNotIn(FailureCategory.INTERRUPT_INTERFERENCE, {f.category for f in neg.findings})

    def test_tail_spike_outlier_detection(self) -> None:
        base = [SampleRecord(i, total_us=510.0 + (i % 4) * 2.0, deadline_us=2500.0) for i in range(60)]
        cand = [
            SampleRecord(
                i,
                total_us=3400.0 if i in (17, 37, 57) else (515.0 + (i % 4) * 2.0),
                deadline_us=2500.0,
                deadline_missed=(i in (17, 37, 57)),
            )
            for i in range(60)
        ]
        verdict = evaluate_release_gate("t-tail", TimingContract(), _env(), compare_distributions(base, cand))
        self.assertEqual(verdict.status, GateStatus.FAIL)
        cats = {f.category for f in verdict.findings}
        self.assertIn(FailureCategory.TAIL_SPIKE_OUTLIER, cats)
        self.assertIn(FailureCategory.DEADLINE_VIOLATION, cats)

    def test_soak_degradation_trend_detection(self) -> None:
        base = [SampleRecord(i, total_us=500.0 + (i % 3) * 2.0, compute_us=300.0, deadline_us=2500.0) for i in range(60)]
        cand = [
            SampleRecord(
                i,
                total_us=500.0 + i * 35.0,
                compute_us=300.0 + i * 35.0,
                deadline_us=2500.0,
                deadline_missed=(500.0 + i * 35.0) > 2500.0,
            )
            for i in range(60)
        ]
        verdict = evaluate_release_gate("t-soak", TimingContract(), _env(), compare_distributions(base, cand))
        self.assertEqual(verdict.status, GateStatus.FAIL)
        cats = {f.category for f in verdict.findings}
        self.assertIn(FailureCategory.SOAK_DEGRADATION, cats)

    def test_memory_pressure_detection(self) -> None:
        base = [SampleRecord(i, total_us=500.0, compute_us=300.0, deadline_us=2500.0) for i in range(45)]
        cand = [SampleRecord(i, total_us=2200.0, compute_us=2000.0, deadline_us=2500.0) for i in range(45)]
        verdict = evaluate_release_gate(
            "t-mem",
            TimingContract(),
            _env(),
            compare_distributions(base, cand),
            baseline_graph={"memory_ker_calls": 2},
            candidate_graph={"memory_ker_calls": 92},
        )
        self.assertEqual(verdict.status, GateStatus.FAIL)
        cats = {f.category for f in verdict.findings}
        self.assertIn(FailureCategory.MEMORY_PRESSURE, cats)


if __name__ == "__main__":
    unittest.main()
