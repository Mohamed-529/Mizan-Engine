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
