"""
ChronoGuard — Deterministic, Evidence-Backed Causal Attribution Engine.

Zero LLM dependency. Evaluates the 6 supported QNX real-time failure categories
using BOTH:
  1. Native ClockCycles() phase-level deltas (Baseline vs Candidate)
  2. Native QNX kernel `.kev` -> `traceprinter` event deltas (THREADY, THRUNNING,
     THSEND, THREPLY, THMUTEX, preemptions, priority inversion signatures)

If a regression occurred but required kernel trace evidence is missing or corrupt,
explicitly emits FailureCategory.INCONCLUSIVE rather than guessing.
"""

from __future__ import annotations

from typing import List, Optional

from .models import (
    CausalFinding,
    FailureCategory,
    RegressionComparison,
    TimingContract,
    TraceEvidenceItem,
    TraceSummary,
)


def _select_evidence(
    trace: Optional[TraceSummary], keywords: tuple[str, ...], limit: int = 5
) -> List[TraceEvidenceItem]:
    if not trace:
        return []
    matched = [
        ev
        for ev in trace.key_evidence
        if any(k in ev.event_name or k in ev.detail for k in keywords)
    ]
    return matched[:limit]


def diagnose_regression(
    comparison: RegressionComparison,
    contract: TimingContract,
    baseline_trace: Optional[TraceSummary],
    candidate_trace: Optional[TraceSummary],
    regression_detected: bool,
    baseline_graph: Optional[dict] = None,
    candidate_graph: Optional[dict] = None,
) -> List[CausalFinding]:
    """Produce deterministic, evidence-backed causal findings for supported failure categories."""
    findings: List[CausalFinding] = []

    # 1. Deadline Violation (directly measurable from ClockCycles() vs contract deadline)
    if comparison.candidate.deadline_misses > 0 and (
        comparison.candidate.deadline_miss_rate > contract.max_deadline_miss_rate
    ):
        findings.append(
            CausalFinding(
                category=FailureCategory.DEADLINE_VIOLATION,
                severity="CRITICAL",
                confidence=1.0,
                summary=(
                    f"Candidate missed {comparison.candidate.deadline_misses}/{comparison.candidate.count} "
                    f"deadlines ({comparison.candidate.deadline_miss_rate * 100:.2f}% vs "
                    f"baseline {comparison.baseline.deadline_miss_rate * 100:.2f}%) "
                    f"against {contract.deadline_us:.0f} us contract."
                ),
                delta_description=(
                    f"Max latency {comparison.baseline.max_us:.1f} us -> {comparison.candidate.max_us:.1f} us; "
                    f"P99 {comparison.baseline.p99_us:.1f} us -> {comparison.candidate.p99_us:.1f} us."
                ),
                evidence_metrics={
                    "baseline_misses": comparison.baseline.deadline_misses,
                    "candidate_misses": comparison.candidate.deadline_misses,
                    "deadline_us": contract.deadline_us,
                    "candidate_max_us": comparison.candidate.max_us,
                },
                trace_evidence=(candidate_trace.key_evidence[:3] if candidate_trace else []),
                recommendation=(
                    "Block release. Inspect primary causal mechanism below before deploying candidate build."
                ),
            )
        )

    if not regression_detected and not findings:
        return []

    # Verify whether we have valid kernel trace evidence for root-cause attribution
    has_valid_traces = (
        baseline_trace is not None
        and candidate_trace is not None
        and baseline_trace.integrity_ok
        and candidate_trace.integrity_ok
        and candidate_trace.total_events > 0
    )

    attributed = False
    total_p95_delta = max(1.0, comparison.p95_delta_us)

    # 2. Mutex Contention / Priority Inversion
    mutex_phase_delta = comparison.mutex_wait_p95_delta_us
    trace_mutex_delta = (
        (candidate_trace.mutex_block_max_us - baseline_trace.mutex_block_max_us)
        if has_valid_traces
        else 0.0
    )
    trace_mutex_total_delta = (
        (candidate_trace.mutex_block_total_us - baseline_trace.mutex_block_total_us)
        if has_valid_traces
        else 0.0
    )
    if (
        mutex_phase_delta >= max(contract.min_effect_us, 0.25 * total_p95_delta)
        or (
            has_valid_traces
            and mutex_phase_delta >= contract.min_effect_us
            and (
                trace_mutex_delta >= 250.0
                or candidate_trace.priority_inversion_events > baseline_trace.priority_inversion_events + 2
            )
        )
    ):
        attributed = True
        share_pct = min(100.0, max(0.0, (mutex_phase_delta / total_p95_delta) * 100.0))
        conf = 0.95 if (has_valid_traces and (trace_mutex_total_delta > 0 or candidate_trace.priority_inversion_events > 0)) else 0.78
        findings.append(
            CausalFinding(
                category=FailureCategory.MUTEX_CONTENTION,
                severity="CRITICAL",
                confidence=round(conf, 2),
                summary=(
                    f"Mutex contention / priority inversion detected: mutex-acquisition P95 increased by "
                    f"+{mutex_phase_delta:.1f} us (~{share_pct:.0f}% of P95 regression)."
                ),
                delta_description=(
                    f"Kernel THMUTEX max block: "
                    f"{baseline_trace.mutex_block_max_us if baseline_trace else 0.0:.1f} us -> "
                    f"{candidate_trace.mutex_block_max_us if candidate_trace else 0.0:.1f} us; "
                    f"PI events: {baseline_trace.priority_inversion_events if baseline_trace else 0} -> "
                    f"{candidate_trace.priority_inversion_events if candidate_trace else 0}."
                ),
                evidence_metrics={
                    "mutex_wait_p95_delta_us": mutex_phase_delta,
                    "trace_mutex_max_delta_us": round(trace_mutex_delta, 2),
                    "trace_mutex_total_delta_us": round(trace_mutex_total_delta, 2),
                    "candidate_pi_events": candidate_trace.priority_inversion_events if candidate_trace else 0,
                },
                trace_evidence=_select_evidence(
                    candidate_trace, ("THMUTEX", "PRIORITY_INVERSION", "Synchronization")
                ),
                recommendation=(
                    "Enable PTHREAD_PRIO_INHERIT on shared mutexes and shorten critical sections held by lower-priority threads."
                ),
            )
        )

    # 3. IPC Service Delay (MsgSend / MsgReply)
    ipc_phase_delta = comparison.ipc_p95_delta_us
    trace_ipc_delta = (
        (candidate_trace.ipc_send_reply_max_us - baseline_trace.ipc_send_reply_max_us)
        if has_valid_traces
        else 0.0
    )
    if (
        ipc_phase_delta >= max(contract.min_effect_us, 0.25 * total_p95_delta)
        or (has_valid_traces and ipc_phase_delta >= contract.min_effect_us and trace_ipc_delta >= 300.0)
    ):
        attributed = True
        share_pct = min(100.0, max(0.0, (ipc_phase_delta / total_p95_delta) * 100.0))
        conf = 0.94 if (has_valid_traces and trace_ipc_delta > 0) else 0.80
        findings.append(
            CausalFinding(
                category=FailureCategory.IPC_SERVICE_DELAY,
                severity="HIGH",
                confidence=round(conf, 2),
                summary=(
                    f"QNX IPC service delay detected: MsgSend/MsgReply P95 increased by "
                    f"+{ipc_phase_delta:.1f} us (~{share_pct:.0f}% of P95 regression)."
                ),
                delta_description=(
                    f"Kernel THSEND/THREPLY max block: "
                    f"{baseline_trace.ipc_send_reply_max_us if baseline_trace else 0.0:.1f} us -> "
                    f"{candidate_trace.ipc_send_reply_max_us if candidate_trace else 0.0:.1f} us."
                ),
                evidence_metrics={
                    "ipc_p95_delta_us": ipc_phase_delta,
                    "trace_ipc_max_delta_us": round(trace_ipc_delta, 2),
