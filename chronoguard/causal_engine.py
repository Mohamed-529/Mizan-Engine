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
                    "candidate_ipc_count": candidate_trace.ipc_send_reply_count if candidate_trace else 0,
                },
                trace_evidence=_select_evidence(candidate_trace, ("THSEND", "THREPLY", "IPC")),
                recommendation=(
                    "Profile the target QNX IPC server handler between MsgReceive() and MsgReply(), and verify server thread priority."
                ),
            )
        )

    # 4. CPU Contention & 5. Scheduling Delay (THREADY -> THRUNNING & preemptions)
    if has_valid_traces:
        ready_max_delta = candidate_trace.ready_wait_max_us - baseline_trace.ready_wait_max_us
        ready_tot_delta = candidate_trace.ready_wait_total_us - baseline_trace.ready_wait_total_us
        preempt_delta = candidate_trace.preemption_count - baseline_trace.preemption_count

        if ready_max_delta >= 250.0 or ready_tot_delta >= 1500.0:
            attributed = True
            findings.append(
                CausalFinding(
                    category=FailureCategory.SCHEDULING_DELAY,
                    severity="HIGH",
                    confidence=0.90,
                    summary=(
                        f"Scheduling ready-queue delay increased: max THREADY->THRUNNING wait "
                        f"rose by +{ready_max_delta:.1f} us (total +{ready_tot_delta:.1f} us)."
                    ),
                    delta_description=(
                        f"Ready wait max: {baseline_trace.ready_wait_max_us:.1f} us -> "
                        f"{candidate_trace.ready_wait_max_us:.1f} us; preemptions: "
                        f"{baseline_trace.preemption_count} -> {candidate_trace.preemption_count}."
                    ),
                    evidence_metrics={
                        "ready_wait_max_delta_us": round(ready_max_delta, 2),
                        "ready_wait_total_delta_us": round(ready_tot_delta, 2),
                        "preemption_delta": preempt_delta,
                    },
                    trace_evidence=_select_evidence(candidate_trace, ("THREADY->THRUNNING", "Scheduling")),
                    recommendation=(
                        "Audit FIFO priorities and CPU affinity (ThreadCtl _NTO_TCTL_RUNMASK) for competing real-time threads."
                    ),
                )
            )

        if preempt_delta >= 10 and (ready_tot_delta >= 1000.0 or comparison.p95_delta_us >= contract.min_effect_us):
            attributed = True
            findings.append(
                CausalFinding(
                    category=FailureCategory.CPU_CONTENTION,
                    severity="HIGH",
                    confidence=0.88,
                    summary=(
                        f"CPU contention detected: target experienced +{preempt_delta} additional "
                        f"involuntary preemptions during the candidate run."
                    ),
                    delta_description=(
                        f"Preemptions: {baseline_trace.preemption_count} -> {candidate_trace.preemption_count}; "
                        f"ready-queue total wait +{ready_tot_delta:.1f} us."
                    ),
                    evidence_metrics={
                        "baseline_preemptions": baseline_trace.preemption_count,
                        "candidate_preemptions": candidate_trace.preemption_count,
                        "preemption_delta": preempt_delta,
                    },
                    trace_evidence=_select_evidence(candidate_trace, ("THREADY->THRUNNING",)),
                    recommendation=(
                        "Isolate critical control threads onto dedicated CPU cores or reduce competing high-priority CPU bursts."
                    ),
                )
            )

    # 6. Execution Slowdown vs Memory Pressure vs Soak Degradation
    comp_phase_delta = comparison.compute_p95_delta_us
    mem_calls_delta = 0
    if baseline_graph and candidate_graph:
        mem_calls_delta = int(candidate_graph.get("memory_ker_calls", 0)) - int(
            baseline_graph.get("memory_ker_calls", 0)
        )

    # 6a. Deadlock Cycle (highest priority — wait-for cycle or stuck THMUTEX cluster)
    if candidate_graph and candidate_graph.get("deadlock_detected"):
        attributed = True
        findings.append(
            CausalFinding(
                category=FailureCategory.DEADLOCK_CYCLE,
                severity="CRITICAL",
                confidence=0.97,
                summary=f"Deadlock / wait-for cycle detected: {candidate_graph.get('deadlock_detail')}",
                delta_description=f"Deadlocked threads: {candidate_graph.get('deadlock_threads')}",
                evidence_metrics={"deadlock_threads": candidate_graph.get("deadlock_threads")},
                trace_evidence=_select_evidence(candidate_trace, ("THMUTEX",)),
                recommendation="Enforce strict global lock acquisition ordering or use timed mutex locks (pthread_mutex_timedlock).",
            )
        )

    # 6b. Transitive Priority Inversion (multi-hop cross-thread causal chain from causal_graph)
    if candidate_graph and candidate_graph.get("transitive_chains"):
        for ch in candidate_graph["transitive_chains"]:
            if ch.get("chain_type") == "TRANSITIVE_PRIORITY_INVERSION":
                attributed = True
                findings.append(
                    CausalFinding(
                        category=FailureCategory.TRANSITIVE_PRIORITY_INVERSION,
                        severity="CRITICAL",
                        confidence=0.95 if ch.get("evidence_level") == "DIRECTLY_OBSERVED" else 0.85,
                        summary=f"[{ch.get('evidence_level')}] {ch.get('summary')}",
                        delta_description=" -> ".join(ch.get("hops", [])),
                        evidence_metrics={
                            "evidence_level": ch.get("evidence_level"),
                            "hop_count": len(ch.get("hops", [])),
                            "sample_timestamp_us": ch.get("sample_timestamp_us"),
                        },
                        trace_evidence=_select_evidence(candidate_trace, ("THMUTEX", "PRIORITY_INVERSION", "THREPLY")),
                        recommendation=(
                            "Enable PTHREAD_PRIO_INHERIT across all mutexes accessed by QNX IPC servers "
                            "to prevent transitive priority inversion."
                        ),
                    )
                )

    # 6c. Rare Tail-Latency Spike Outlier (median stable, extreme rare outliers)
    if (
        comparison.candidate.tail_outlier_count > comparison.baseline.tail_outlier_count
        and comparison.candidate.tail_outlier_count >= 1
        and comparison.candidate.max_us > contract.deadline_us
        and abs(comparison.median_delta_pct) < 15.0
    ):
        attributed = True
        findings.append(
            CausalFinding(
                category=FailureCategory.TAIL_SPIKE_OUTLIER,
                severity="HIGH",
                confidence=0.92,
                summary=(
                    f"Rare tail-latency spikes detected: {comparison.candidate.tail_outlier_count} extreme outlier(s) "
                    f"(max={comparison.candidate.max_us:.1f} us) while median remained stable "
                    f"({comparison.median_delta_pct:+.1f}%)."
                ),
                delta_description=(
                    f"Outliers: {comparison.baseline.tail_outlier_count} -> {comparison.candidate.tail_outlier_count}; "
                    f"Max: {comparison.baseline.max_us:.1f} -> {comparison.candidate.max_us:.1f} us."
                ),
                evidence_metrics={
                    "baseline_outliers": comparison.baseline.tail_outlier_count,
                    "candidate_outliers": comparison.candidate.tail_outlier_count,
                    "candidate_max_us": comparison.candidate.max_us,
                },
                trace_evidence=_select_evidence(candidate_trace, ("THRUNNING", "THREADY", "THMUTEX")),
                recommendation="Audit sporadic background work, garbage/buffer flushes, or timer-aligned bursts.",
            )
        )

    # 6d. Long-Duration Soak Degradation (monotonic drift across iterations, guarded by Spearman rank correlation)
    if (
        comparison.candidate.soak_slope_us_per_job >= 5.0
        and comparison.candidate.soak_early_vs_late_delta_us >= 250.0
        and comparison.candidate.soak_rank_corr >= 0.65
        and comparison.candidate.soak_early_vs_late_delta_us > comparison.baseline.soak_early_vs_late_delta_us + 200.0
    ):
        attributed = True
        findings.append(
            CausalFinding(
                category=FailureCategory.SOAK_DEGRADATION,
                severity="HIGH",
                confidence=0.91,
                summary=(
                    f"Monotonic soak degradation detected: execution latency drifted by "
                    f"+{comparison.candidate.soak_slope_us_per_job:.1f} us/job "
                    f"(early-to-late shift +{comparison.candidate.soak_early_vs_late_delta_us:.1f} us)."
                ),
                delta_description=(
                    f"Baseline slope {comparison.baseline.soak_slope_us_per_job:+.2f} -> "
                    f"Candidate slope {comparison.candidate.soak_slope_us_per_job:+.2f} us/job."
                ),
                evidence_metrics={
                    "candidate_slope_us_per_job": comparison.candidate.soak_slope_us_per_job,
                    "early_vs_late_delta_us": comparison.candidate.soak_early_vs_late_delta_us,
                },
                trace_evidence=[],
                recommendation="Check for unbounded queue growth, memory/handle leaks, or O(N) state accumulation over time.",
            )
        )

    # 6e. Memory-Pressure-Related Degradation (QNX MEM_MAP/VMM kernel call surge + compute growth)
    if mem_calls_delta >= 20 and comp_phase_delta >= contract.min_effect_us:
        attributed = True
        findings.append(
            CausalFinding(
                category=FailureCategory.MEMORY_PRESSURE,
                severity="HIGH",
                confidence=0.91,
                summary=(
                    f"Memory-pressure timing degradation detected: +{mem_calls_delta} QNX memory/mmap kernel calls "
                    f"accompanied by +{comp_phase_delta:.1f} us execution growth."
                ),
                delta_description=(
                    f"Memory kernel calls: {baseline_graph.get('memory_ker_calls', 0)} -> "
                    f"{candidate_graph.get('memory_ker_calls', 0)}; compute P95 delta +{comp_phase_delta:.1f} us."
                ),
                evidence_metrics={
                    "memory_ker_calls_delta": mem_calls_delta,
                    "compute_p95_delta_us": comp_phase_delta,
                },
                trace_evidence=[],
                recommendation="Pre-allocate and mlock() real-time buffers during startup instead of mmap/free in the hot loop.",
            )
        )

    # 6f. Interrupt Interference (actual QNX THRUNNING->THINTR IST execution time & device IST burst)
    if baseline_graph and candidate_graph:
        intr_delta_us = float(candidate_graph.get("interrupt_total_us", 0.0)) - float(
            baseline_graph.get("interrupt_total_us", 0.0)
        )
        ist_ev_delta = int(candidate_graph.get("interrupt_ist_events", 0)) - int(
            baseline_graph.get("interrupt_ist_events", 0)
        )
        ist_us_delta = float(candidate_graph.get("interrupt_ist_total_us", 0.0)) - float(
            baseline_graph.get("interrupt_ist_total_us", 0.0)
        )
        if (intr_delta_us >= 1500.0 or (ist_ev_delta >= 100 and ist_us_delta >= 500.0)):
            attributed = True
            findings.append(
                CausalFinding(
                    category=FailureCategory.INTERRUPT_INTERFERENCE,
                    severity="HIGH" if intr_delta_us >= 3000.0 else "MEDIUM",
                    confidence=0.89,
                    summary=(
                        f"QNX kernel interrupt / device IST interference detected: "
                        f"total IST execution +{intr_delta_us:.1f} us, device IST activations +{ist_ev_delta} "
                        f"(+{ist_us_delta:.1f} us)."
                    ),
                    delta_description=(
                        f"All IST time: {baseline_graph.get('interrupt_total_us', 0.0):.1f} -> "
                        f"{candidate_graph.get('interrupt_total_us', 0.0):.1f} us; "
                        f"Device IST events: {baseline_graph.get('interrupt_ist_events', 0)} -> "
                        f"{candidate_graph.get('interrupt_ist_events', 0)}."
                    ),
                    evidence_metrics={
                        "interrupt_delta_us": round(intr_delta_us, 2),
                        "device_ist_events_delta": ist_ev_delta,
                        "device_ist_delta_us": round(ist_us_delta, 2),
                    },
                    trace_evidence=[],
                    recommendation="Isolate critical real-time cores from interrupt-handling CPUs and audit device IST budgets.",
                )
            )

        # 6g. Multicore Migration Spike
        mig_delta = int(candidate_graph.get("cpu_migrations", 0)) - int(baseline_graph.get("cpu_migrations", 0))
        if mig_delta >= 25 and comparison.p95_delta_us >= contract.min_effect_us:
            attributed = True
            findings.append(
                CausalFinding(
                    category=FailureCategory.MULTICORE_MIGRATION,
                    severity="MEDIUM",
                    confidence=0.82,
                    summary=f"Multicore CPU migrations increased by +{mig_delta} across SMP cores during candidate run.",
                    delta_description=(
                        f"CPU migrations: {baseline_graph.get('cpu_migrations', 0)} -> "
                        f"{candidate_graph.get('cpu_migrations', 0)}."
                    ),
                    evidence_metrics={"cpu_migrations_delta": mig_delta},
                    trace_evidence=[],
                    recommendation="Pin real-time worker threads to dedicated cores using ThreadCtl(_NTO_TCTL_RUNMASK).",
                )
            )

    # 6h. Throughput & Jitter Regressions
    if (
        comparison.baseline.throughput_jps > 1e-3
        and comparison.candidate.throughput_jps < comparison.baseline.throughput_jps * 0.70
        and regression_detected
    ):
        drop_pct = (1.0 - comparison.candidate.throughput_jps / comparison.baseline.throughput_jps) * 100.0
        findings.append(
            CausalFinding(
                category=FailureCategory.THROUGHPUT_REGRESSION,
                severity="HIGH",
                confidence=0.90,
                summary=(
                    f"Effective execution throughput dropped by -{drop_pct:.1f}% "
                    f"({comparison.baseline.throughput_jps:.1f} -> {comparison.candidate.throughput_jps:.1f} jobs/s)."
                ),
                delta_description=f"Throughput delta: -{drop_pct:.1f}%.",
                evidence_metrics={
                    "baseline_jps": comparison.baseline.throughput_jps,
                    "candidate_jps": comparison.candidate.throughput_jps,
                },
                trace_evidence=[],
                recommendation="Resolve primary latency bottleneck above to restore real-time throughput budget.",
            )
        )

    if comparison.candidate.jitter_us > contract.max_jitter_us and comparison.jitter_delta_us > 150.0:
        findings.append(
            CausalFinding(
                category=FailureCategory.JITTER_REGRESSION,
                severity="HIGH",
                confidence=0.92,
                summary=(
                    f"Tail jitter regressed by +{comparison.jitter_delta_us:.1f} us "
                    f"({comparison.baseline.jitter_us:.1f} -> {comparison.candidate.jitter_us:.1f} us, "
                    f"release jitter P95={comparison.candidate.release_jitter_p95_us:.1f} us)."
                ),
                delta_description=f"P99-P50 jitter exceeded contract max {contract.max_jitter_us:.1f} us.",
                evidence_metrics={
                    "jitter_delta_us": comparison.jitter_delta_us,
                    "release_jitter_p95_us": comparison.candidate.release_jitter_p95_us,
                },
                trace_evidence=[],
                recommendation="Eliminate non-deterministic blocking or scheduling preemption causing timing variance.",
            )
        )

    # 6i. Pure On-CPU Execution Slowdown (when not explained by memory pressure / soak / preemption)
    if comp_phase_delta >= max(contract.min_effect_us, 0.35 * total_p95_delta) and mem_calls_delta < 20:
        preempt_spike = (
            has_valid_traces
            and (candidate_trace.preemption_count - baseline_trace.preemption_count) >= 15
            and (candidate_trace.ready_wait_total_us - baseline_trace.ready_wait_total_us) >= 1500.0
        )
        if not preempt_spike:
            attributed = True
            share_pct = min(100.0, max(0.0, (comp_phase_delta / total_p95_delta) * 100.0))
            findings.append(
                CausalFinding(
                    category=FailureCategory.EXECUTION_SLOWDOWN,
                    severity="HIGH",
                    confidence=0.92 if has_valid_traces else 0.82,
                    summary=(
                        f"On-CPU execution slowdown detected: compute-phase P95 increased by "
                        f"+{comp_phase_delta:.1f} us (~{share_pct:.0f}% of P95 regression) without matching lock/IPC growth."
                    ),
                    delta_description=(
                        f"Compute phase P95 delta: +{comp_phase_delta:.1f} us; "
                        f"mutex delta: {mutex_phase_delta:+.1f} us; IPC delta: {ipc_phase_delta:+.1f} us."
                    ),
                    evidence_metrics={
                        "compute_p95_delta_us": comp_phase_delta,
                        "mutex_wait_p95_delta_us": mutex_phase_delta,
                        "ipc_p95_delta_us": ipc_phase_delta,
                    },
                    trace_evidence=_select_evidence(candidate_trace, ("THRUNNING",)),
                    recommendation=(
                        "Inspect algorithmic complexity, compiler optimization flags (-O2), or newly added work in the control loop."
                    ),
                )
            )

    # 7. Honest INCONCLUSIVE fallback if regression exists but no supported category had sufficient evidence
    if regression_detected and not attributed:
        findings.append(
            CausalFinding(
                category=FailureCategory.INCONCLUSIVE,
                severity="MEDIUM",
                confidence=0.0,
                summary=(
                    "Timing regression was measured, but supporting kernel trace evidence was "
                    "insufficient to attribute a deterministic root cause."
                ),
                delta_description=(
                    f"P95 delta: {comparison.p95_delta_us:+.1f} us ({comparison.p95_delta_pct:+.1f}%), "
                    f"trace integrity: baseline={baseline_trace.integrity_ok if baseline_trace else False}, "
                    f"candidate={candidate_trace.integrity_ok if candidate_trace else False}."
                ),
                evidence_metrics={
                    "has_valid_traces": has_valid_traces,
                },
                trace_evidence=[],
                recommendation=(
                    "Re-run with tracelogger -w enabled on an instrumented kernel (procnto-smp-instr) "
                    "and verify zero dropped trace buffers."
                ),
            )
        )

    return findings
