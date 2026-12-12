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
