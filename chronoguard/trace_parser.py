"""
ChronoGuard — Native QNX 8.0 `traceprinter` Parser & Integrity Validator.

Parses real decoded text streams emitted by QNX SDP 8.0 `traceprinter` from
binary `.kev` files captured via `tracelogger -w`.

Reconstructs per-thread QNX state transitions:
  - THREADY -> THRUNNING (scheduling / ready-queue wait & preemption detection)
  - THSEND / THREPLY / THRECEIVE (synchronous QNX IPC message-passing delay)
  - THMUTEX / THCONDVAR (synchronization blocking & priority inversion detection)
  - USREVENT (ChronoGuard ClockCycles/TraceEvent job boundaries)
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .models import TraceEvidenceItem, TraceSummary

# Header lines emitted by traceprinter, e.g.:
#   TRACE_CYCLES_PER_SEC :: 2592000000
#   TRACE_CPU_NUM        :: 2
_RE_HEADER_CPS = re.compile(r"TRACE_CYCLES_PER_SEC\s*::\s*(\d+)")
_RE_HEADER_DROPS = re.compile(r"TRACE_.*DROP.*::\s*(\d+)", re.IGNORECASE)

# Standard traceprinter event line, e.g.:
#   t:0x463e5488 CPU:00 THREAD :THRUNNING pid:1663024 tid:1 priority:30 policy:2
#   t:0x25497f48 CPU:00 USREVENT:EVENT:100, d0:0x00000001 d1:0x00000000
_RE_EVENT = re.compile(
    r"^\s*t:(0x[0-9a-fA-F]+|\d+)\s+CPU:(\d+)\s+([A-Z0-9_]+)\s*:([A-Z0-9_:]+)\s*(.*)$"
)
_RE_PID = re.compile(r"\bpid:(\d+)\b")
_RE_TID = re.compile(r"\btid:(\d+)\b")
_RE_PRIO = re.compile(r"\bpriority:(\d+)\b")
_RE_NAME = re.compile(r'\bname:([^\s]+)|STR:"([^"]+)"')


def _parse_time_val(raw: str) -> int:
    return int(raw, 16) if raw.startswith(("0x", "0X")) else int(raw, 10)


def parse_traceprinter_file(
    trace_txt_path: str | Path,
    target_pid: Optional[int] = None,
    target_process_name: Optional[str] = None,
    fallback_cps: int = 1_000_000_000,
    max_evidence_items: int = 25,
) -> TraceSummary:
    """Parse a real QNX `traceprinter` text output file into a TraceSummary."""
    path = Path(trace_txt_path)
    if not path.exists() or path.stat().st_size == 0:
        return TraceSummary(
            trace_file=str(path),
            total_events=0,
            duration_us=0.0,
            cycles_per_sec=fallback_cps,
            target_pid=target_pid,
            integrity_ok=False,
            integrity_warnings=["Trace file is missing or empty."],
        )

    cps = fallback_cps
    dropped_buffers = 0
    total_events = 0
    first_t: Optional[int] = None
    last_t: Optional[int] = None

    thread_names: Dict[str, str] = {}
    proc_names: Dict[int, str] = {}
    resolved_pid = target_pid

    # Track per-(pid, tid) state entry timestamps (in cycles) and priorities
    state_entry: Dict[Tuple[int, int], Tuple[str, int, int]] = {}
    # Current running (pid, tid, prio) per CPU
    cpu_running: Dict[int, Tuple[int, int, int]] = {}
    # Currently THMUTEX-blocked target threads: (pid, tid) -> (prio, blocked_since_cyc)
    mutex_blocked_targets: Dict[Tuple[int, int], Tuple[int, int]] = {}
    # Avoid duplicate PI counts for the same block episode
    pi_counted_episode: Dict[Tuple[int, int], bool] = {}

    ready_wait_total_cycles = 0
    ready_wait_max_cycles = 0
    ready_wait_count = 0

    running_total_cycles = 0

    ipc_total_cycles = 0
    ipc_max_cycles = 0
    ipc_count = 0

    mutex_total_cycles = 0
    mutex_max_cycles = 0
    mutex_count = 0

    preemption_count = 0
    pi_events = 0
    usr_starts = 0
    usr_ends = 0

    evidence: List[TraceEvidenceItem] = []
    warnings: List[str] = []

    def cycles_to_us(delta_c: int) -> float:
        return (delta_c * 1_000_000.0) / float(max(1, cps))

    def record_evidence(
        t_cyc: int,
        cpu: int,
        cls: str,
        ev: str,
        pid: Optional[int],
        tid: Optional[int],
        detail: str,
    ) -> None:
        if len(evidence) < max_evidence_items:
            t_rel_us = cycles_to_us(t_cyc - (first_t or t_cyc))
            evidence.append(
                TraceEvidenceItem(
                    timestamp_us=round(t_rel_us, 2),
                    cpu=cpu,
                    event_class=cls,
                    event_name=ev,
                    pid=pid,
                    tid=tid,
                    detail=detail,
                )
            )

    with path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if "TRACE_CYCLES_PER_SEC" in line:
                m_cps = _RE_HEADER_CPS.search(line)
                if m_cps:
                    val = int(m_cps.group(1))
                    if val > 0:
                        cps = val
                continue

            if "DROP" in line and "::" in line:
                m_drop = _RE_HEADER_DROPS.search(line)
                if m_drop:
                    dropped_buffers += int(m_drop.group(1))
                continue

            m = _RE_EVENT.match(line)
            if not m:
                continue

            total_events += 1
            t_cyc = _parse_time_val(m.group(1))
            cpu = int(m.group(2))
            ev_class = m.group(3).strip()
            ev_name = m.group(4).strip()
            rest = m.group(5).strip()

            if first_t is None:
                first_t = t_cyc
            if last_t is not None and t_cyc < last_t:
                # 32-bit cycle counter wrap or slight cross-CPU skew; keep monotonic bound
                pass
            else:
                last_t = t_cyc

            m_pid = _RE_PID.search(rest)
            m_tid = _RE_TID.search(rest)
            m_prio = _RE_PRIO.search(rest)
            pid = int(m_pid.group(1)) if m_pid else None
            tid = int(m_tid.group(1)) if m_tid else None
            prio = int(m_prio.group(1)) if m_prio else -1

            # Capture process / thread naming events
            if ev_class == "PROCESS" and "PROCCREATE_NAME" in ev_name and pid is not None:
                m_nm = _RE_NAME.search(rest)
                if m_nm:
                    pname = m_nm.group(1) or m_nm.group(2) or ""
                    proc_names[pid] = pname
                    if resolved_pid is None and target_process_name and target_process_name in pname:
                        resolved_pid = pid
                continue

            if ev_class == "PROCESS" and "PROCTHREAD_NAME" in ev_name and pid is not None and tid is not None:
                m_nm = _RE_NAME.search(rest)
                if m_nm:
                    tname = m_nm.group(1) or m_nm.group(2) or ""
                    thread_names[f"{pid}:{tid}"] = tname
                continue

            if ev_class == "USREVENT":
                if "EVENT:100" in ev_name or "EVENT:100" in rest:
                    usr_starts += 1
                elif "EVENT:101" in ev_name or "EVENT:101" in rest:
                    usr_ends += 1
                continue

            if ev_class != "THREAD" or pid is None or tid is None:
                continue

            # If we are filtering to a specific target_pid, check match
            is_target = (resolved_pid is None) or (pid == resolved_pid)
            key = (pid, tid)

            prev = state_entry.get(key)
            if prev is not None and is_target:
                prev_state, prev_t, prev_prio = prev
                if t_cyc >= prev_t:
                    dt = t_cyc - prev_t
                    dt_us = cycles_to_us(dt)

                    if prev_state == "THREADY" and ev_name == "THRUNNING":
                        ready_wait_total_cycles += dt
                        ready_wait_count += 1
                        if dt > ready_wait_max_cycles:
                            ready_wait_max_cycles = dt
                        if dt_us >= 250.0:
                            record_evidence(
                                t_cyc,
                                cpu,
                                ev_class,
                                "THREADY->THRUNNING",
                                pid,
                                tid,
                                f"Scheduling ready-queue wait {dt_us:.1f} us (prio={prio})",
                            )

                    elif prev_state == "THRUNNING" and ev_name != "THRUNNING":
                        running_total_cycles += dt
                        if ev_name == "THREADY":
                            preemption_count += 1

                    elif prev_state in ("THSEND", "THREPLY") and ev_name in ("THREADY", "THRUNNING"):
                        ipc_total_cycles += dt
                        ipc_count += 1
                        if dt > ipc_max_cycles:
                            ipc_max_cycles = dt
                        if dt_us >= 400.0:
                            record_evidence(
                                t_cyc,
                                cpu,
                                ev_class,
                                f"{prev_state}->{ev_name}",
                                pid,
                                tid,
                                f"IPC send/reply block {dt_us:.1f} us",
                            )

                    elif prev_state in ("THMUTEX", "THCONDVAR", "THSEM") and ev_name in (
                        "THREADY",
                        "THRUNNING",
                    ):
                        mutex_total_cycles += dt
                        mutex_count += 1
                        if dt > mutex_max_cycles:
                            mutex_max_cycles = dt
                        if dt_us >= 300.0:
                            record_evidence(
                                t_cyc,
                                cpu,
                                ev_class,
                                f"{prev_state}->{ev_name}",
                                pid,
                                tid,
                                f"Synchronization block ({prev_state}) {dt_us:.1f} us (prio={prio})",
                            )

            # Track THMUTEX-blocked target threads for priority inversion detection
            if is_target and ev_name == "THMUTEX" and prio > 0:
                mutex_blocked_targets[key] = (prio, t_cyc)
                pi_counted_episode[key] = False
            elif key in mutex_blocked_targets and ev_name != "THMUTEX":
                mutex_blocked_targets.pop(key, None)
                pi_counted_episode.pop(key, None)

            # Detect priority inversion signature: while a high-prio target thread is blocked
            # on THMUTEX, a lower-priority non-idle thread (prio > 0) runs on a CPU
            if ev_name == "THRUNNING":
                cpu_running[cpu] = (pid, tid, prio)
                if prio > 0 and mutex_blocked_targets:
                    for b_key, (b_prio, _b_t) in list(mutex_blocked_targets.items()):
                        if b_key != key and prio < b_prio and not pi_counted_episode.get(b_key, False):
                            pi_events += 1
                            pi_counted_episode[b_key] = True
                            record_evidence(
                                t_cyc,
                                cpu,
                                ev_class,
                                "PRIORITY_INVERSION",
                                b_key[0],
                                b_key[1],
                                f"Target pid={b_key[0]} tid={b_key[1]} (prio={b_prio}) blocked on THMUTEX while lower-prio pid={pid} tid={tid} (prio={prio}) ran on CPU:{cpu:02d}",
                            )

            state_entry[key] = (ev_name, t_cyc, prio)

    duration_us = 0.0
    if first_t is not None and last_t is not None and last_t >= first_t:
        duration_us = round(cycles_to_us(last_t - first_t), 2)

    integrity_ok = True
    if total_events == 0:
        integrity_ok = False
        warnings.append("No valid QNX kernel trace events were decoded from traceprinter output.")
    if dropped_buffers > 0:
        integrity_ok = False
        warnings.append(f"Kernel trace reported {dropped_buffers} dropped buffer(s); trace is incomplete.")
    if resolved_pid is not None and (ready_wait_count + ipc_count + mutex_count) == 0 and running_total_cycles == 0:
        warnings.append(
            f"Target PID {resolved_pid} had no THREAD scheduling transitions in trace window; verify tracelogger timing."
        )

    return TraceSummary(
        trace_file=str(path),
        total_events=total_events,
        duration_us=duration_us,
        cycles_per_sec=cps,
        target_pid=resolved_pid,
        thread_names=thread_names,
        ready_wait_total_us=round(cycles_to_us(ready_wait_total_cycles), 2),
        ready_wait_max_us=round(cycles_to_us(ready_wait_max_cycles), 2),
        ready_wait_count=ready_wait_count,
        running_total_us=round(cycles_to_us(running_total_cycles), 2),
        ipc_send_reply_total_us=round(cycles_to_us(ipc_total_cycles), 2),
        ipc_send_reply_max_us=round(cycles_to_us(ipc_max_cycles), 2),
        ipc_send_reply_count=ipc_count,
        mutex_block_total_us=round(cycles_to_us(mutex_total_cycles), 2),
        mutex_block_max_us=round(cycles_to_us(mutex_max_cycles), 2),
        mutex_block_count=mutex_count,
        preemption_count=preemption_count,
        priority_inversion_events=pi_events,
        usr_job_starts=usr_starts,
        usr_job_ends=usr_ends,
        integrity_ok=integrity_ok,
        integrity_warnings=warnings,
        key_evidence=evidence,
    )
