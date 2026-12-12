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
            observed_deadlock_overlap_ms = round(min_dur_ms, 2)
            observed_deadlock_threads = [f"{tid_s} (simultaneously stuck {d:.1f}ms)" for tid_s, d in long_stuck]

    def ensure_node(pid: int, tid: int, prio: int) -> str:
        nid = f"{pid}:{tid}"
        if nid not in nodes:
            nodes[nid] = {"pid": pid, "tid": tid, "priority": prio}
        elif prio > 0:
            nodes[nid]["priority"] = prio
        if prio > 0:
            thread_prio[(pid, tid)] = prio
        return nid

    def add_edge(
        src: str,
        dst: str,
        etype: str,
        level: str,
        wait_us: float,
        t_cyc: int,
        cpu: int,
        detail: str,
    ) -> None:
        if src == dst:
            return
        k = (src, dst, etype)
        t_rel = round(cyc_to_us(t_cyc - (first_t or t_cyc)), 2)
        if k not in edge_map:
            edge_map[k] = CausalEdge(
                src=src,
                dst=dst,
                edge_type=etype,
                evidence_level=level,
                count=1,
                total_wait_us=round(wait_us, 2),
                max_wait_us=round(wait_us, 2),
                sample_timestamp_us=t_rel,
                sample_cpu=cpu,
                detail=detail,
            )
        else:
            e = edge_map[k]
            e.count += 1
            e.total_wait_us = round(e.total_wait_us + wait_us, 2)
            if wait_us > e.max_wait_us:
                e.max_wait_us = round(wait_us, 2)
                e.sample_timestamp_us = t_rel
                e.sample_cpu = cpu
                e.detail = detail
            # Upgrade evidence level if directly observed at least once
            if level == "DIRECTLY_OBSERVED":
                e.evidence_level = "DIRECTLY_OBSERVED"

    with path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if "TRACE_CYCLES_PER_SEC" in line:
                m_cps = _RE_HEADER_CPS.search(line)
                if m_cps and int(m_cps.group(1)) > 0:
                    cps = int(m_cps.group(1))
                continue

            m = _RE_EVENT.match(line)
            if not m:
                # Parse indented continuation lines of KER_CALL :SYNC_MUTEX_LOCK/80 (sync_p, owner)
                if active_ker_call_cpu is not None and active_ker_call_cpu in pending_sync_lock:
                    m_sp = _RE_SYNC_P.search(line)
                    if m_sp:
                        pending_sync_lock[active_ker_call_cpu]["sync_p"] = m_sp.group(1)
                    m_ow = _RE_OWNER.search(line)
                    if m_ow:
                        raw_ow = m_ow.group(1)
                        ow_val = int(raw_ow, 16) if raw_ow.startswith(("0x", "0X")) else int(raw_ow, 10)
                        if ow_val > 0:
                            # QNX Neutrino _NTO_SYNC_OWNER: low 16 bits encode owning TID within process
                            pending_sync_lock[active_ker_call_cpu]["owner_tid"] = ow_val & 0xFFFF
                continue

            active_ker_call_cpu = None
            t_cyc = _parse_int(m.group(1))
            cpu = int(m.group(2))
            ev_class = m.group(3).strip()
            ev_name = m.group(4).strip()
            rest = m.group(5).strip()

            if first_t is None:
                first_t = t_cyc
            if last_t is None or t_cyc > last_t:
                last_t = t_cyc

            # Track kernel calls by currently running thread on this CPU
            if ev_class == "KER_CALL":
                if "SYNC_MUTEX_LOCK" in ev_name:
                    pending_sync_lock[cpu] = {"t_cyc": t_cyc, "sync_p": "", "owner_tid": None}
                    active_ker_call_cpu = cpu
                cur = cpu_running.get(cpu)
                if cur and cur[0] == target_pid:
                    if "SYNC_MUTEX_UNLOCK" in ev_name:
                        last_mutex_unlocker[cpu] = (cur[0], cur[1], t_cyc)
                    elif any(k in ev_name for k in ("MEM_", "VMM", "MAP", "MMAP", "MUNMAP", "SIGNAL_FAULT")):
                        memory_ker_calls += 1
                continue

            if ev_class == "COMM":
                if "REPLY_MESSAGE" in ev_name:
                    m_pid = _RE_PID.search(rest)
                    m_tid = _RE_TID.search(rest)
                    cur = cpu_running.get(cpu)
                    if m_pid and m_tid and cur:
                        c_pid, c_tid = int(m_pid.group(1)), int(m_tid.group(1))
                        s_pid, s_tid, s_prio, _ = cur
                        if c_pid == target_pid and s_pid == 1:
                            # On QNX microkernel, mmap/munmap/memory-manager requests are IPC to procnto (pid=1)
                            memory_ker_calls += 1
                            blk_mem = ipc_blocked.get((c_pid, c_tid))
                            if blk_mem and t_cyc >= blk_mem[0]:
                                memory_ipc_wait_us += cyc_to_us(t_cyc - blk_mem[0])
                        if c_pid == target_pid or s_pid == target_pid:
                            c_node = ensure_node(c_pid, c_tid, thread_prio.get((c_pid, c_tid), -1))
                            s_node = ensure_node(s_pid, s_tid, s_prio)
                            blk = ipc_blocked.pop((c_pid, c_tid), None)
                            wait_us = cyc_to_us(t_cyc - blk[0]) if (blk and t_cyc >= blk[0]) else 0.0
                            add_edge(
                                c_node,
                                s_node,
                                "IPC_WAITS_ON",
                                "DIRECTLY_OBSERVED",
                                wait_us,
                                t_cyc,
                                cpu,
                                f"COMM:REPLY_MESSAGE from {s_node} (prio={s_prio}) to {c_node} after {wait_us:.1f} us",
                            )
                continue

            if ev_class != "THREAD":
                continue

            m_pid = _RE_PID.search(rest)
            m_tid = _RE_TID.search(rest)
            if not m_pid or not m_tid:
                continue
            pid = int(m_pid.group(1))
            tid = int(m_tid.group(1))
            m_prio = _RE_PRIO.search(rest)
            prio = int(m_prio.group(1)) if m_prio else thread_prio.get((pid, tid), -1)
            key = (pid, tid)

            # Interrupt service thread tracking:
            # On QNX Neutrino, THINTR means the IST finished handling an IRQ and returned to wait-for-interrupt.
            # Therefore (t_THINTR - t_THRUNNING_of_same_IST) is the exact IST execution duration!
            if ev_name == "THINTR":
                interrupt_events += 1
                is_dev_ist = (pid != 1)
                if is_dev_ist:
                    interrupt_ist_events += 1
                cur = cpu_running.get(cpu)
                if cur and cur[0] == pid and cur[1] == tid and t_cyc >= cur[3]:
                    dt_i = t_cyc - cur[3]
                    interrupt_cycles += dt_i
                    if is_dev_ist:
                        interrupt_ist_cycles += dt_i
                continue

            if pid == target_pid:
                ensure_node(pid, tid, prio)

            if ev_name in ("THSEND", "THREPLY") and pid == target_pid:
                ipc_blocked[key] = (t_cyc, cpu)

            elif ev_name == "THMUTEX" and pid == target_pid:
                mutex_blocked[key] = (t_cyc, cpu, prio)
                # Bind exact mutex pointer + owner TID from immediately preceding KER_CALL:SYNC_MUTEX_LOCK
                psl = pending_sync_lock.pop(cpu, None)
                if psl and psl.get("owner_tid") and psl["owner_tid"] != tid:
                    owner_key = (pid, int(psl["owner_tid"]))
                    active_wait_for[key] = {
                        "owner": owner_key,
                        "sync_p": psl.get("sync_p") or "unknown",
                        "t_cyc": t_cyc,
                        "cpu": cpu,
                    }
                    w_node = ensure_node(pid, tid, prio)
                    o_node = ensure_node(pid, owner_key[1], thread_prio.get(owner_key, -1))
                    add_edge(
                        w_node,
                        o_node,
                        "MUTEX_WAITS_ON",
                        "DIRECTLY_OBSERVED",
                        0.0,
                        t_cyc,
                        cpu,
                        f"SYNC_MUTEX_LOCK(sync_p={psl.get('sync_p')}, owner_tid={owner_key[1]}) -> THMUTEX",
                    )
                    detect_live_wait_for_cycle()

            elif ev_name == "THREADY":
                check_simultaneous_deadlock(t_cyc)
                if key in active_wait_for:
                    if key in mutex_blocked:
                        ent = mutex_blocked[key][0]
                        if t_cyc >= ent and (cyc_to_us(t_cyc - ent) / 1000.0) >= 80.0:
                            prolonged_contention_detected = True
                    active_wait_for.pop(key, None)
                cur = cpu_running.get(cpu)
                if cur and cur[0] == pid and cur[1] == tid and pid == target_pid:
                    pending_preempted[cpu] = (pid, tid, prio, t_cyc)
                # Check if this THREADY immediately followed SYNC_MUTEX_UNLOCK -> direct mutex owner edge!
                if key in mutex_blocked:
                    enter_cyc, _mcpu, mprio = mutex_blocked.pop(key)
                    wait_us = cyc_to_us(t_cyc - enter_cyc) if t_cyc >= enter_cyc else 0.0
                    unlocker = last_mutex_unlocker.get(cpu)
                    if unlocker and (t_cyc - unlocker[2]) < int(cps * 0.0005):
                        u_pid, u_tid, _ = unlocker
                        u_prio = thread_prio.get((u_pid, u_tid), -1)
                        w_node = ensure_node(pid, tid, mprio)
                        u_node = ensure_node(u_pid, u_tid, u_prio)
                        add_edge(
                            w_node,
                            u_node,
                            "MUTEX_WAITS_ON",
                            "DIRECTLY_OBSERVED",
                            wait_us,
                            t_cyc,
                            cpu,
                            f"SYNC_MUTEX_UNLOCK by {u_node} (prio={u_prio}) unblocked {w_node} (prio={mprio}) after {wait_us:.1f} us",
                        )

            elif ev_name in ("THDEAD", "THDESTROY") and (key in mutex_blocked or key in active_wait_for):
                check_simultaneous_deadlock(t_cyc)
                detect_live_wait_for_cycle()
                mutex_blocked.pop(key, None)
                active_wait_for.pop(key, None)

            elif ev_name == "THRUNNING":
                if len(mutex_blocked) >= 2:
                    check_simultaneous_deadlock(t_cyc)
                if pid == target_pid:
                    prev_cpu = last_cpu_of_thread.get(key)
                    if prev_cpu is not None and prev_cpu != cpu:
                        cpu_migrations += 1
                    last_cpu_of_thread[key] = cpu

                # Resolve pending preemption edge on this CPU
                pp = pending_preempted.pop(cpu, None)
                if pp and (pp[0], pp[1]) != key and prio > 0:
                    p_node = ensure_node(pp[0], pp[1], pp[2])
                    r_node = ensure_node(pid, tid, prio)
                    add_edge(
                        p_node,
                        r_node,
                        "PREEMPTED_BY",
                        "DIRECTLY_OBSERVED",
                        0.0,
                        t_cyc,
                        cpu,
                        f"{p_node} (prio={pp[2]}) preempted on CPU:{cpu:02d} by {r_node} (prio={prio})",
                    )

                # If any target thread is currently in THMUTEX and a lower-prio thread of same PID runs,
                # record an INFERRED priority-inversion mutex edge if not already directly observed
                if prio > 0 and mutex_blocked:
                    for b_key, (b_cyc, _bcpu, b_prio) in list(mutex_blocked.items()):
                        if b_key != key and b_key[0] == target_pid and prio < b_prio:
                            w_node = ensure_node(b_key[0], b_key[1], b_prio)
                            r_node = ensure_node(pid, tid, prio)
                            wait_so_far = cyc_to_us(t_cyc - b_cyc) if t_cyc >= b_cyc else 0.0
                            add_edge(
                                w_node,
                                r_node,
                                "MUTEX_WAITS_ON",
                                "INFERRED",
                                wait_so_far,
                                t_cyc,
                                cpu,
                                f"Inferred lock contention: {w_node} (prio={b_prio}) in THMUTEX while lower-prio {r_node} (prio={prio}) ran on CPU:{cpu:02d}",
                            )

                cpu_running[cpu] = (pid, tid, prio, t_cyc)

    edges = list(edge_map.values())

    # 1. Reconstruct Transitive Blocking Chains starting from (target_pid, main_tid)
    transitive_chains: List[TransitiveChain] = []
    root_node = f"{target_pid}:{main_tid}"
    adj: Dict[str, List[CausalEdge]] = {}
    for e in edges:
        adj.setdefault(e.src, []).append(e)

    def _prio_of(nid: str) -> int:
        return int(nodes.get(nid, {}).get("priority", -1))

    # Look for IPC_WAITS_ON -> MUTEX_WAITS_ON (-> PREEMPTED_BY) chains
    for e1 in adj.get(root_node, []):
        if e1.edge_type != "IPC_WAITS_ON" or e1.max_wait_us < 300.0:
            continue
        for e2 in adj.get(e1.dst, []):
            if e2.edge_type != "MUTEX_WAITS_ON" or e2.max_wait_us < 200.0:
                continue
            hops = [
                f"{e1.src} (prio={_prio_of(e1.src)}) --[IPC_WAITS_ON {e1.max_wait_us:.0f}us ({e1.evidence_level})]--> {e1.dst} (prio={_prio_of(e1.dst)})",
                f"{e2.src} (prio={_prio_of(e2.src)}) --[MUTEX_WAITS_ON {e2.max_wait_us:.0f}us ({e2.evidence_level})]--> {e2.dst} (prio={_prio_of(e2.dst)})",
            ]
            # Check if mutex owner was preempted by a medium-priority thread
            med_preempt = [
                e3
                for e3 in adj.get(e2.dst, [])
                if e3.edge_type == "PREEMPTED_BY"
                and _prio_of(e2.dst) < _prio_of(e3.dst) < _prio_of(e1.src)
            ]
            if med_preempt:
                e3 = med_preempt[0]
                hops.append(
                    f"{e3.src} (prio={_prio_of(e3.src)}) --[PREEMPTED_BY ({e3.evidence_level})]--> {e3.dst} (prio={_prio_of(e3.dst)})"
                )

            is_pi = (_prio_of(e2.dst) > 0) and (_prio_of(e2.dst) < _prio_of(e1.src))
            lvl = "DIRECTLY_OBSERVED" if (e1.evidence_level == "DIRECTLY_OBSERVED" and e2.evidence_level == "DIRECTLY_OBSERVED") else "INFERRED"
            transitive_chains.append(
                TransitiveChain(
                    chain_type="TRANSITIVE_PRIORITY_INVERSION" if is_pi else "MULTI_HOP_BLOCKING",
                    evidence_level=lvl,
                    hops=hops,
                    summary=(
                        f"Transitive {len(hops)}-hop blocking chain from {root_node} via IPC server {e1.dst} "
                        f"to mutex owner {e2.dst} (prio={_prio_of(e2.dst)} < main prio={_prio_of(root_node)})."
                    ),
                    sample_timestamp_us=e2.sample_timestamp_us,
                )
            )

    # 2. Deadlock Classification:
    #   - CONFIRMED_DEADLOCK_CYCLE : exact DFS cycle in active SYNC_MUTEX_LOCK (sync_p + owner) graph
    #   - SUSPECTED_DEADLOCK       : >=2 threads simultaneously stuck >=80ms without sync_p/owner metadata
    #   - PROLONGED_CONTENTION     : acyclic prolonged mutex blocking >=80ms (not a deadlock)
    #   - NONE
    if last_t is not None:
        check_simultaneous_deadlock(last_t)
        detect_live_wait_for_cycle()

    deadlock_detected = False
    deadlock_classification = "NONE"
    deadlock_threads: List[str] = []
    deadlock_detail = ""

    if confirmed_cycle_edges:
        deadlock_detected = True
        deadlock_classification = "CONFIRMED_DEADLOCK_CYCLE"
        deadlock_threads = confirmed_cycle_nodes
        edge_strs = [
            f"{e['waiter']} --(mutex {e['sync_p']} @ t={e['timestamp_us']}us CPU:{e['cpu']:02d})--> {e['owner']}"
            for e in confirmed_cycle_edges
        ]
        deadlock_detail = f"CONFIRMED circular wait-for deadlock cycle ({len(confirmed_cycle_edges)} edges): " + " ; ".join(edge_strs)
    elif len(observed_deadlock_threads) >= 2:
        deadlock_detected = True
        deadlock_classification = "SUSPECTED_DEADLOCK"
        deadlock_threads = observed_deadlock_threads
        deadlock_detail = (
            f"SUSPECTED deadlock (simultaneous THMUTEX cluster for {observed_deadlock_overlap_ms:.1f} ms, "
            f"no SYNC_MUTEX_LOCK owner cycle observed): {', '.join(observed_deadlock_threads)}"
        )
    elif prolonged_contention_detected:
        deadlock_classification = "PROLONGED_CONTENTION"
        deadlock_detail = "Prolonged acyclic mutex contention (>= 80 ms) observed; no circular wait-for deadlock."

    return CausalGraphSummary(
        target_pid=target_pid,
        nodes=nodes,
        edges=edges,
        transitive_chains=transitive_chains,
        deadlock_detected=deadlock_detected,
        deadlock_classification=deadlock_classification,
        deadlock_threads=deadlock_threads,
        deadlock_cycle_edges=confirmed_cycle_edges,
        deadlock_detail=deadlock_detail,
        interrupt_events=interrupt_events,
        interrupt_total_us=round(cyc_to_us(interrupt_cycles), 2),
        interrupt_ist_events=interrupt_ist_events,
        interrupt_ist_total_us=round(cyc_to_us(interrupt_ist_cycles), 2),
        memory_ker_calls=memory_ker_calls,
        memory_ipc_wait_us=round(memory_ipc_wait_us, 2),
        cpu_migrations=cpu_migrations,
    )
