"""
ChronoGuard — Cross-Thread & Cross-Process Causal Dependency Graph Engine.

Reconstructs directed runtime dependency graphs from real QNX 8.0 `traceprinter`
decoded kernel streams:
  - IPC sender-receiver edges   (IPC_WAITS_ON)         [DIRECTLY_OBSERVED]
  - Mutex wait-on-owner edges   (MUTEX_WAITS_ON)       [DIRECTLY_OBSERVED / INFERRED]
  - CPU preemption edges        (PREEMPTED_BY)         [DIRECTLY_OBSERVED]
  - Interrupt interference      (INTERRUPT_PREEMPTED)  [DIRECTLY_OBSERVED]
  - Transitive blocking chains  (e.g. Control -> IPC Server -> Mutex -> LowLogger <- MedHog)
  - Wait-for deadlock cycles    (AB/BA stuck THMUTEX cluster or graph cycle)
  - Kernel memory syscall count (MEM_MAP / page-fault pressure indicator)
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

_RE_HEADER_CPS = re.compile(r"TRACE_CYCLES_PER_SEC\s*::\s*(\d+)")
_RE_EVENT = re.compile(
    r"^\s*t:(0x[0-9a-fA-F]+|\d+)\s+CPU:(\d+)\s+([A-Z0-9_]+)\s*:([A-Z0-9_:/]+)\s*(.*)$"
)
_RE_PID = re.compile(r"\bpid:(\d+)\b")
_RE_TID = re.compile(r"\btid:(\d+)\b")
_RE_PRIO = re.compile(r"\bpriority:(\d+)\b")
_RE_SYNC_P = re.compile(r"\bsync_p:(0x[0-9a-fA-F]+|\d+)\b")
_RE_OWNER = re.compile(r"\bowner:(-?\d+|0x[0-9a-fA-F]+)\b")


def _parse_int(raw: str) -> int:
    return int(raw, 16) if raw.startswith(("0x", "0X")) else int(raw, 10)


@dataclass
class CausalEdge:
    src: str               # "pid:tid"
    dst: str               # "pid:tid"
    edge_type: str         # IPC_WAITS_ON | MUTEX_WAITS_ON | PREEMPTED_BY | INTERRUPT_PREEMPTED
    evidence_level: str    # DIRECTLY_OBSERVED | INFERRED | UNKNOWN
    count: int = 1
    total_wait_us: float = 0.0
    max_wait_us: float = 0.0
    sample_timestamp_us: float = 0.0
    sample_cpu: int = 0
    detail: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TransitiveChain:
    chain_type: str        # TRANSITIVE_PRIORITY_INVERSION | MULTI_HOP_BLOCKING
    evidence_level: str    # DIRECTLY_OBSERVED | INFERRED
    hops: List[str]        # e.g. ["pid:1 (prio=30) --[IPC_WAITS_ON]--> pid:2 (prio=31)", ...]
    summary: str
    sample_timestamp_us: float

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CausalGraphSummary:
    target_pid: Optional[int]
    nodes: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    edges: List[CausalEdge] = field(default_factory=list)
    transitive_chains: List[TransitiveChain] = field(default_factory=list)
    deadlock_detected: bool = False
    deadlock_classification: str = "NONE"  # NONE | CONFIRMED_DEADLOCK_CYCLE | SUSPECTED_DEADLOCK | PROLONGED_CONTENTION
    deadlock_threads: List[str] = field(default_factory=list)
    deadlock_cycle_edges: List[Dict[str, Any]] = field(default_factory=list)
    deadlock_detail: str = ""
    interrupt_events: int = 0
    interrupt_total_us: float = 0.0
    interrupt_ist_events: int = 0
    interrupt_ist_total_us: float = 0.0
    memory_ker_calls: int = 0
    memory_ipc_wait_us: float = 0.0
    cpu_migrations: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def build_causal_graph(
    trace_txt_path: str | Path,
    target_pid: Optional[int],
    main_tid: int = 1,
    fallback_cps: int = 1_000_000_000,
) -> CausalGraphSummary:
    """Reconstruct cross-thread dependency graph from real QNX 8.0 traceprinter text."""
    path = Path(trace_txt_path)
    if not path.exists() or path.stat().st_size == 0 or target_pid is None:
        return CausalGraphSummary(target_pid=target_pid)

    cps = fallback_cps
    first_t: Optional[int] = None
    last_t: Optional[int] = None

    def cyc_to_us(delta: int) -> float:
        return (delta * 1_000_000.0) / float(max(1, cps))

    nodes: Dict[str, Dict[str, Any]] = {}
    edge_map: Dict[Tuple[str, str, str], CausalEdge] = {}

    # Live kernel state trackers
    cpu_running: Dict[int, Tuple[int, int, int, int]] = {}  # cpu -> (pid, tid, prio, start_cyc)
    last_cpu_of_thread: Dict[Tuple[int, int], int] = {}
    thread_prio: Dict[Tuple[int, int], int] = {}
    # Threads currently blocked in THREPLY / THSEND: key -> (enter_cyc, cpu)
    ipc_blocked: Dict[Tuple[int, int], Tuple[int, int]] = {}
    # Threads currently blocked in THMUTEX: key -> (enter_cyc, cpu, prio)
    mutex_blocked: Dict[Tuple[int, int], Tuple[int, int, int]] = {}
    # Most recent thread that executed SYNC_MUTEX_UNLOCK on a CPU
    last_mutex_unlocker: Dict[int, Tuple[int, int, int]] = {}  # cpu -> (pid, tid, t_cyc)
    # Threads transitioning THRUNNING -> THREADY on a CPU (candidate for PREEMPTED_BY)
    pending_preempted: Dict[int, Tuple[int, int, int, int]] = {}  # cpu -> (pid, tid, prio, t_cyc)
    # Interrupt active start cycle per CPU: cpu -> (start_cyc, is_device_ist)
    intr_start: Dict[int, Tuple[int, bool]] = {}
    # Track pending KER_CALL:SYNC_MUTEX_LOCK multi-line arguments per CPU
    pending_sync_lock: Dict[int, Dict[str, Any]] = {}
    active_ker_call_cpu: Optional[int] = None
    # Active live mutex wait-for graph: waiter (pid, tid) -> {owner, sync_p, t_cyc, cpu}
    active_wait_for: Dict[Tuple[int, int], Dict[str, Any]] = {}
    confirmed_cycle_nodes: List[str] = []
    confirmed_cycle_edges: List[Dict[str, Any]] = []

    interrupt_events = 0
    interrupt_cycles = 0
    interrupt_ist_events = 0
    interrupt_ist_cycles = 0
    memory_ker_calls = 0
    memory_ipc_wait_us = 0.0
    cpu_migrations = 0
    # Track peak simultaneous THMUTEX deadlock overlap (>= 2 threads continuously blocked >= 80ms)
    observed_deadlock_threads: List[str] = []
    observed_deadlock_overlap_ms = 0.0
    prolonged_contention_detected = False

    def detect_live_wait_for_cycle() -> None:
        nonlocal confirmed_cycle_nodes, confirmed_cycle_edges
        if confirmed_cycle_edges or len(active_wait_for) < 2:
            return
        for start in list(active_wait_for.keys()):
            path_nodes: List[Tuple[int, int]] = []
            seen: Dict[Tuple[int, int], int] = {}
            cur_node: Optional[Tuple[int, int]] = start
            while cur_node is not None and cur_node in active_wait_for:
                if cur_node in seen:
                    idx = seen[cur_node]
                    cyc = path_nodes[idx:]
                    if len(cyc) >= 2:
                        confirmed_cycle_nodes = [f"{p}:{t}" for p, t in cyc]
                        edges_out = []
                        for node in cyc:
                            info = active_wait_for[node]
                            ow = info["owner"]
                            edges_out.append(
                                {
                                    "waiter": f"{node[0]}:{node[1]}",
                                    "owner": f"{ow[0]}:{ow[1]}",
                                    "sync_p": info["sync_p"],
                                    "timestamp_us": round(cyc_to_us(info["t_cyc"] - (first_t or info["t_cyc"])), 2),
                                    "cpu": info["cpu"],
                                    "evidence_level": "DIRECTLY_OBSERVED",
                                }
                            )
                        confirmed_cycle_edges = edges_out
                    return
                seen[cur_node] = len(path_nodes)
                path_nodes.append(cur_node)
                cur_node = active_wait_for[cur_node]["owner"]

    def check_simultaneous_deadlock(now_cyc: int) -> None:
        nonlocal observed_deadlock_threads, observed_deadlock_overlap_ms
        if len(mutex_blocked) < 2:
            return
        long_stuck = []
        min_dur_ms = float("inf")
        for (mpid, mtid), (enter_cyc, _mcpu, _mprio) in mutex_blocked.items():
            if mpid == target_pid and now_cyc >= enter_cyc:
                dur_ms = cyc_to_us(now_cyc - enter_cyc) / 1000.0
                if dur_ms >= 80.0:
                    long_stuck.append((f"{mpid}:{mtid}", dur_ms))
                    if dur_ms < min_dur_ms:
                        min_dur_ms = dur_ms
        if len(long_stuck) >= 2 and min_dur_ms > observed_deadlock_overlap_ms:
