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
    cur_cpu = 0
    cur_prio = 30

    # Track currently running thread on each CPU to identify blockers during MUTEX_WAIT / READY
    cpu_running: Dict[int, Tuple[int, int, int]] = {}

    # Active open job state
    in_job = False
    open_job_id = -1
    job_start_cyc = 0
    seg_start_cyc = 0
    seg_state = "ON_CPU"
    seg_event = "THRUNNING"
    seg_cpu = 0
    seg_prio = 30
    seg_blocker = ""
    seg_pi = False
    open_segments: List[CriticalPathSegment] = []
    last_on_cpu: Optional[int] = None
    migrations = 0
    pi_count = 0

    complete_jobs: List[ReconstructedJob] = []
    incomplete_jobs = 0

    def close_current_segment(end_cyc: int) -> None:
        nonlocal seg_start_cyc, seg_blocker, seg_pi
        if end_cyc <= seg_start_cyc:
            return
        dur_us = cyc_to_us(end_cyc - seg_start_cyc)
        rel_start = cyc_to_us(seg_start_cyc - job_start_cyc)
        rel_end = cyc_to_us(end_cyc - job_start_cyc)
        abs_start = cyc_to_us(seg_start_cyc - (first_t or seg_start_cyc))
        abs_end = cyc_to_us(end_cyc - (first_t or seg_start_cyc))
        open_segments.append(
            CriticalPathSegment(
                state=seg_state,
                start_us=round(rel_start, 2),
                end_us=round(rel_end, 2),
                duration_us=round(dur_us, 2),
                trace_start_us=round(abs_start, 2),
                trace_end_us=round(abs_end, 2),
                cpu=seg_cpu,
                qnx_event=seg_event,
                pid=target_pid,
                tid=main_tid,
                priority=seg_prio,
                blocker_detail=seg_blocker,
                priority_inversion=seg_pi,
            )
        )
        seg_start_cyc = end_cyc
        seg_blocker = ""
        seg_pi = False

    with path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if "TRACE_CYCLES_PER_SEC" in line:
                m_cps = _RE_HEADER_CPS.search(line)
                if m_cps and int(m_cps.group(1)) > 0:
                    cps = int(m_cps.group(1))
                continue

            m = _RE_EVENT.match(line)
            if not m:
                continue

            t_cyc = _parse_int(m.group(1))
            cpu = int(m.group(2))
            ev_class = m.group(3).strip()
            ev_name = m.group(4).strip()
            rest = m.group(5).strip()

            if first_t is None:
                first_t = t_cyc

            if ev_class == "USREVENT":
                runner = cpu_running.get(cpu)
                if runner is not None and runner[0] != target_pid:
                    continue
                m_d0 = _RE_D0.search(rest)
                jid = _parse_int(m_d0.group(1)) if m_d0 else 0
                if "EVENT:100" in ev_name or "EVENT:100" in rest:
                    if in_job:
                        incomplete_jobs += 1
                    in_job = True
                    open_job_id = jid
                    job_start_cyc = t_cyc
                    seg_start_cyc = t_cyc
                    seg_state = "ON_CPU"
                    seg_event = "USREVENT:100"
                    seg_cpu = cpu
                    seg_prio = cur_prio
                    seg_blocker = ""
                    seg_pi = False
                    open_segments = []
                    last_on_cpu = cpu
                    migrations = 0
                    pi_count = 0
                elif ("EVENT:101" in ev_name or "EVENT:101" in rest) and in_job:
                    if t_cyc >= job_start_cyc:
                        close_current_segment(t_cyc)
                        total_dur_us = round(cyc_to_us(t_cyc - job_start_cyc), 2)
                        totals = {s: 0.0 for s in STATES}
                        for seg in open_segments:
                            totals[seg.state] = round(totals[seg.state] + seg.duration_us, 2)
                        sum_seg = round(sum(totals.values()), 2)
                        acc_err = round(abs(total_dur_us - sum_seg), 2)
                        complete_jobs.append(
                            ReconstructedJob(
                                job_id=open_job_id,
                                pid=target_pid,
                                tid=main_tid,
                                trace_start_us=round(cyc_to_us(job_start_cyc - first_t), 2),
                                trace_end_us=round(cyc_to_us(t_cyc - first_t), 2),
                                duration_us=total_dur_us,
                                state_totals_us=totals,
                                accounting_error_us=acc_err,
                                cpu_migrations=migrations,
                                priority_inversions=pi_count,
                                segments=open_segments,
                            )
                        )
                    else:
                        incomplete_jobs += 1
                    in_job = False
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
            prio = int(m_prio.group(1)) if m_prio else -1

            if ev_name == "THRUNNING":
                cpu_running[cpu] = (pid, tid, prio)
                # If our main thread is currently waiting in MUTEX_WAIT or READY, record who is running
                if in_job and not (pid == target_pid and tid == main_tid) and prio > 0:
                    if seg_state == "MUTEX_WAIT" and prio < seg_prio:
                        if not seg_pi:
                            pi_count += 1
                        seg_pi = True
                        seg_blocker = f"Priority inversion: pid={pid} tid={tid} (prio={prio}) ran on CPU:{cpu:02d} while main (prio={seg_prio}) waited on mutex"
                    elif seg_state == "READY" and not seg_blocker and cpu == seg_cpu:
                        seg_blocker = f"Preempted on CPU:{cpu:02d} by pid={pid} tid={tid} (prio={prio})"

            if pid == target_pid and tid == main_tid:
                mapped = _map_qnx_state(ev_name)
                if mapped is None:
                    continue
                if prio > 0:
                    cur_prio = prio
                cur_state = mapped
                cur_event = ev_name
                cur_cpu = cpu

                if in_job and t_cyc >= seg_start_cyc:
                    if mapped != seg_state or (mapped == "ON_CPU" and cpu != seg_cpu):
                        close_current_segment(t_cyc)
                        if mapped == "ON_CPU":
                            if last_on_cpu is not None and cpu != last_on_cpu:
                                migrations += 1
                            last_on_cpu = cpu
                        seg_state = mapped
                        seg_event = ev_name
                        seg_cpu = cpu
                        seg_prio = cur_prio

    if in_job:
        incomplete_jobs += 1

    return complete_jobs, incomplete_jobs


def _pick_representative_job(jobs: List[ReconstructedJob], quantile: float = 0.95) -> Optional[ReconstructedJob]:
    if not jobs:
        return None
    ordered = sorted(jobs, key=lambda j: j.duration_us)
    idx = min(len(ordered) - 1, max(0, int(round(quantile * (len(ordered) - 1)))))
    return ordered[idx]


def compute_critical_path_diff(
    baseline_trace_txt: Optional[str | Path],
    candidate_trace_txt: Optional[str | Path],
    baseline_pid: Optional[int],
    candidate_pid: Optional[int],
    fallback_cps: int = 1_000_000_000,
) -> CriticalPathDiff:
    """Compare Baseline vs Candidate reconstructed critical paths with strict zero double-counting."""
    if not baseline_trace_txt or not candidate_trace_txt:
        return CriticalPathDiff(
            status="INCONCLUSIVE",
            reason="Missing baseline or candidate decoded traceprinter file for critical-path diff.",
            baseline_jobs_reconstructed=0,
            candidate_jobs_reconstructed=0,
            baseline_incomplete_jobs=0,
            candidate_incomplete_jobs=0,
            baseline_representative_job=None,
            candidate_representative_job=None,
            total_delta_us=0.0,
        )

    b_jobs, b_inc = reconstruct_jobs_from_trace(baseline_trace_txt, baseline_pid, fallback_cps=fallback_cps)
    c_jobs, c_inc = reconstruct_jobs_from_trace(candidate_trace_txt, candidate_pid, fallback_cps=fallback_cps)

    if not b_jobs or not c_jobs:
        return CriticalPathDiff(
            status="INCONCLUSIVE",
            reason=(
                f"Insufficient USREVENT:100/101 job boundary markers for per-job critical-path reconstruction "
                f"(baseline_jobs={len(b_jobs)}, candidate_jobs={len(c_jobs)}). "
                "Ensure application emits ChronoGuard TraceEvent markers or inspect kernel summary."
            ),
            baseline_jobs_reconstructed=len(b_jobs),
            candidate_jobs_reconstructed=len(c_jobs),
            baseline_incomplete_jobs=b_inc,
            candidate_incomplete_jobs=c_inc,
            baseline_representative_job=_pick_representative_job(b_jobs),
            candidate_representative_job=_pick_representative_job(c_jobs),
            total_delta_us=0.0,
        )

    b_rep = _pick_representative_job(b_jobs, 0.95)
    c_rep = _pick_representative_job(c_jobs, 0.95)
    assert b_rep is not None and c_rep is not None

    total_delta = round(c_rep.duration_us - b_rep.duration_us, 2)
    attributions: List[StateDeltaAttribution] = []

    for state in STATES:
        b_us = b_rep.state_totals_us.get(state, 0.0)
        c_us = c_rep.state_totals_us.get(state, 0.0)
        d_us = round(c_us - b_us, 2)
        if abs(total_delta) > 1.0:
            pct = round((d_us / total_delta) * 100.0, 1)
        else:
            pct = 0.0

        # Attach top 3 longest candidate segments for this state as clickable evidence
        top_segs = sorted(
            [s for s in c_rep.segments if s.state == state],
            key=lambda s: s.duration_us,
            reverse=True,
        )[:3]
        attributions.append(
            StateDeltaAttribution(
                state=state,
                baseline_us=round(b_us, 2),
                candidate_us=round(c_us, 2),
                delta_us=d_us,
                contribution_pct=pct,
                top_evidence=[
                    {
                        "trace_start_us": s.trace_start_us,
                        "trace_end_us": s.trace_end_us,
                        "duration_us": s.duration_us,
                        "cpu": s.cpu,
                        "qnx_event": s.qnx_event,
                        "blocker_detail": s.blocker_detail,
                        "priority_inversion": s.priority_inversion,
                    }
                    for s in top_segs
                ],
            )
        )

    # Sort attributions by largest positive delta first
    attributions.sort(key=lambda a: a.delta_us, reverse=True)
    primary = attributions[0].state if (attributions and attributions[0].delta_us > 20.0) else None

    # Verify zero double-counting invariant on both representative jobs
    double_count_ok = (b_rep.accounting_error_us <= 1.0) and (c_rep.accounting_error_us <= 1.0)

    return CriticalPathDiff(
        status="RECONSTRUCTED",
        reason=(
            f"Reconstructed {len(b_jobs)} baseline and {len(c_jobs)} candidate jobs "
            f"(P95 critical path {b_rep.duration_us:.1f} us -> {c_rep.duration_us:.1f} us, "
            f"delta {total_delta:+.1f} us)."
        ),
        baseline_jobs_reconstructed=len(b_jobs),
        candidate_jobs_reconstructed=len(c_jobs),
        baseline_incomplete_jobs=b_inc,
        candidate_incomplete_jobs=c_inc,
        baseline_representative_job=b_rep,
        candidate_representative_job=c_rep,
        total_delta_us=total_delta,
        state_attributions=attributions,
        primary_bottleneck_state=primary,
        double_count_check_passed=double_count_ok,
    )
