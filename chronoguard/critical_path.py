"""
ChronoGuard — Per-Job Critical-Path Reconstruction & Baseline-vs-Candidate Causal Segment Diff.

Reconstructs exact, non-overlapping, contiguous kernel execution intervals for each
real-time job bracketed by QNX `TraceEvent(_NTO_TRACE_INSERTSUSEREVENT, 100/101)`
markers inside a real `traceprinter` decoded `.kev` stream.

Mathematical Invariant (Zero Double-Counting):
  For every reconstructed job window [t_start, t_end], the emitted segments form an
  exact partition of [t_start, t_end]:
      sum(seg.duration_us for seg in job.segments) == job.duration_us  (within 0.1 us)
  States are mutually exclusive:
      ON_CPU | READY | MUTEX_WAIT | IPC_WAIT | SLEEP_WAIT | OTHER_BLOCKED
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_RE_HEADER_CPS = re.compile(r"TRACE_CYCLES_PER_SEC\s*::\s*(\d+)")
_RE_EVENT = re.compile(
    r"^\s*t:(0x[0-9a-fA-F]+|\d+)\s+CPU:(\d+)\s+([A-Z0-9_]+)\s*:([A-Z0-9_:]+)\s*(.*)$"
)
_RE_PID = re.compile(r"\bpid:(\d+)\b")
_RE_TID = re.compile(r"\btid:(\d+)\b")
_RE_PRIO = re.compile(r"\bpriority:(\d+)\b")
_RE_D0 = re.compile(r"\bd0:(0x[0-9a-fA-F]+|\d+)\b")

STATES = ("ON_CPU", "READY", "MUTEX_WAIT", "IPC_WAIT", "SLEEP_WAIT", "OTHER_BLOCKED")


def _parse_int(raw: str) -> int:
    return int(raw, 16) if raw.startswith(("0x", "0X")) else int(raw, 10)


def _map_qnx_state(ev_name: str) -> Optional[str]:
    if ev_name == "THRUNNING":
        return "ON_CPU"
    if ev_name == "THREADY":
        return "READY"
    if ev_name in ("THMUTEX", "THCONDVAR", "THSEM"):
        return "MUTEX_WAIT"
    if ev_name in ("THSEND", "THREPLY", "THRECEIVE"):
        return "IPC_WAIT"
    if ev_name in ("THNANOSLEEP", "THSIGWAITINFO", "THWAITTHREAD", "THWAITPAGE"):
        return "SLEEP_WAIT"
    if ev_name.startswith("TH") and ev_name not in ("THCREATE", "THDESTROY", "THDEAD"):
        return "OTHER_BLOCKED"
    return None


@dataclass
class CriticalPathSegment:
    state: str
    start_us: float        # Relative to job start (0.0 .. job.duration_us)
    end_us: float
    duration_us: float
    trace_start_us: float  # Absolute trace offset (us from trace beginning)
    trace_end_us: float
    cpu: int
    qnx_event: str
    pid: int
    tid: int
    priority: int
    blocker_detail: str = ""
    priority_inversion: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ReconstructedJob:
    job_id: int
    pid: int
    tid: int
    trace_start_us: float
    trace_end_us: float
    duration_us: float
    state_totals_us: Dict[str, float]
    accounting_error_us: float
    cpu_migrations: int
    priority_inversions: int
    segments: List[CriticalPathSegment] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        return d


@dataclass
class StateDeltaAttribution:
    state: str
    baseline_us: float
    candidate_us: float
    delta_us: float
    contribution_pct: float
    top_evidence: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CriticalPathDiff:
    status: str  # "RECONSTRUCTED" | "INCONCLUSIVE"
    reason: str
    baseline_jobs_reconstructed: int
    candidate_jobs_reconstructed: int
    baseline_incomplete_jobs: int
    candidate_incomplete_jobs: int
    baseline_representative_job: Optional[ReconstructedJob]
    candidate_representative_job: Optional[ReconstructedJob]
    total_delta_us: float
    state_attributions: List[StateDeltaAttribution] = field(default_factory=list)
    primary_bottleneck_state: Optional[str] = None
    double_count_check_passed: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def reconstruct_jobs_from_trace(
    trace_txt_path: str | Path,
    target_pid: Optional[int],
    main_tid: int = 1,
    fallback_cps: int = 1_000_000_000,
) -> Tuple[List[ReconstructedJob], int]:
    """
    Reconstruct per-job contiguous critical-path timelines from a QNX 8.0 traceprinter file.
    Returns (complete_jobs, incomplete_job_count).
    """
    path = Path(trace_txt_path)
    if not path.exists() or path.stat().st_size == 0 or target_pid is None:
        return [], 0

    cps = fallback_cps
    first_t: Optional[int] = None

    def cyc_to_us(delta: int) -> float:
        return (delta * 1_000_000.0) / float(max(1, cps))

    # Track current state of main thread (target_pid, main_tid)
    cur_state = "ON_CPU"
    cur_event = "THRUNNING"
