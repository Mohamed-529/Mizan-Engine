"""
ChronoGuard — Release Quality Gate & Reproducible Report Exporters.

Produces deterministic PASS / FAIL / INCONCLUSIVE verdicts with CI exit codes
(0 = PASS, 1 = FAIL, 2 = INCONCLUSIVE), JUnit XML, JSON evidence bundles,
and Markdown engineering reports.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import List, Optional

from .causal_engine import diagnose_regression
from .models import (
    EnvironmentFingerprint,
    GateStatus,
    GateVerdict,
    RegressionComparison,
    TimingContract,
    TraceSummary,
)


def evaluate_release_gate(
    run_id: str,
    contract: TimingContract,
    environment: EnvironmentFingerprint,
    comparison: RegressionComparison,
    baseline_trace: Optional[TraceSummary] = None,
    candidate_trace: Optional[TraceSummary] = None,
    trace_overhead_pct: Optional[float] = None,
    critical_path_diff: Optional[dict] = None,
    baseline_graph: Optional[dict] = None,
    candidate_graph: Optional[dict] = None,
) -> GateVerdict:
    fail_reasons: List[str] = []
    inconclusive_reasons: List[str] = []

    # 1. Sample sufficiency & functional correctness checks
    if comparison.baseline.count < contract.min_samples_per_run:
        inconclusive_reasons.append(
            f"Baseline sample count ({comparison.baseline.count}) below minimum ({contract.min_samples_per_run})."
        )
    if comparison.candidate.count < contract.min_samples_per_run:
        inconclusive_reasons.append(
            f"Candidate sample count ({comparison.candidate.count}) below minimum ({contract.min_samples_per_run})."
        )
    if comparison.candidate.functional_failures > 0:
        fail_reasons.append(
            f"Candidate had {comparison.candidate.functional_failures} functional verification failure(s)."
        )

    # 2. Hard real-time contract violations (FAIL even if baseline was noisy)
    if comparison.candidate.deadline_miss_rate > contract.max_deadline_miss_rate:
        fail_reasons.append(
            f"Deadline miss rate {comparison.candidate.deadline_miss_rate * 100:.2f}% "
            f"exceeded contract max {contract.max_deadline_miss_rate * 100:.2f}% "
            f"({comparison.candidate.deadline_misses}/{comparison.candidate.count} misses > {contract.deadline_us:.0f} us)."
        )
    if comparison.candidate.p95_us > contract.max_p95_us:
        fail_reasons.append(
            f"Candidate P95 latency ({comparison.candidate.p95_us:.1f} us) exceeded contract max ({contract.max_p95_us:.1f} us)."
        )
    if comparison.candidate.p99_us > contract.max_p99_us:
        fail_reasons.append(
            f"Candidate P99 latency ({comparison.candidate.p99_us:.1f} us) exceeded contract max ({contract.max_p99_us:.1f} us)."
        )
    if comparison.candidate.jitter_us > contract.max_jitter_us:
        fail_reasons.append(
            f"Candidate tail jitter ({comparison.candidate.jitter_us:.1f} us) exceeded contract max ({contract.max_jitter_us:.1f} us)."
        )

    # 3. Relative A/B regression checks (require statistical significance + minimum practical effect)
    p95_regressed = (
        comparison.statistically_significant
        and comparison.p95_delta_pct > contract.max_p95_regression_pct
        and comparison.p95_delta_us >= contract.min_effect_us
        and comparison.p95_ci_low_us > 0.0
    )
    p99_regressed = (
        comparison.statistically_significant
        and comparison.p99_delta_pct > contract.max_p99_regression_pct
        and comparison.p99_delta_us >= contract.min_effect_us
        and comparison.p99_ci_low_us > 0.0
    )

    if p95_regressed:
        fail_reasons.append(
            f"Statistically significant P95 regression: +{comparison.p95_delta_us:.1f} us "
            f"(+{comparison.p95_delta_pct:.1f}%, 95% CI [{comparison.p95_ci_low_us:.1f}, {comparison.p95_ci_high_us:.1f}] us, "
            f"p={comparison.p_value:.2e})."
        )
    if p99_regressed:
        fail_reasons.append(
            f"Statistically significant P99 regression: +{comparison.p99_delta_us:.1f} us "
            f"(+{comparison.p99_delta_pct:.1f}%, 95% CI [{comparison.p99_ci_low_us:.1f}, {comparison.p99_ci_high_us:.1f}] us, "
            f"p={comparison.p_value:.2e})."
        )

    # 4. Measurement reliability / flakiness guards -> INCONCLUSIVE (never silently PASS noisy runs)
    if comparison.baseline.cv > contract.max_baseline_cv:
        inconclusive_reasons.append(
            f"Baseline measurement variance too high (CV={comparison.baseline.cv:.3f} > {contract.max_baseline_cv:.3f}); "
            "host/VM interference may invalidate comparison."
        )
    if (
        not fail_reasons
        and comparison.p95_delta_pct > contract.max_p95_regression_pct
        and not comparison.statistically_significant
    ):
        inconclusive_reasons.append(
            f"Observed P95 shift (+{comparison.p95_delta_pct:.1f}%) was not statistically significant "
            f"(p={comparison.p_value:.4f} >= alpha={contract.alpha}); increase runs or reduce host noise."
        )
    if trace_overhead_pct is not None and trace_overhead_pct > contract.max_trace_overhead_pct:
        inconclusive_reasons.append(
            f"Diagnostic tracing overhead ({trace_overhead_pct:.1f}%) exceeded allowed threshold "
            f"({contract.max_trace_overhead_pct:.1f}%)."
        )

    # Decide final 3-state status
    regression_detected = bool(fail_reasons)
    if fail_reasons:
        status = GateStatus.FAIL
        reasons = fail_reasons
    elif inconclusive_reasons:
        status = GateStatus.INCONCLUSIVE
        reasons = inconclusive_reasons
    else:
        status = GateStatus.PASS
        reasons = [
            f"All timing contracts satisfied (P95={comparison.candidate.p95_us:.1f} us, "
            f"P99={comparison.candidate.p99_us:.1f} us, deadline misses=0)."
        ]

    findings = diagnose_regression(
        comparison=comparison,
        contract=contract,
        baseline_trace=baseline_trace,
        candidate_trace=candidate_trace,
        regression_detected=regression_detected,
        baseline_graph=baseline_graph,
        candidate_graph=candidate_graph,
    )

    causal_graph_diff = None
    if baseline_graph or candidate_graph:
        causal_graph_diff = {
            "baseline": baseline_graph,
            "candidate": candidate_graph,
        }

    return GateVerdict(
        status=status,
        exit_code=status.exit_code,
        reasons=reasons,
        contract=contract,
        environment=environment,
        comparison=comparison,
        baseline_trace=baseline_trace,
        candidate_trace=candidate_trace,
        trace_overhead_pct=trace_overhead_pct,
        findings=findings,
        run_id=run_id,
        critical_path_diff=critical_path_diff,
        causal_graph_diff=causal_graph_diff,
    )


def write_json_report(verdict: GateVerdict, path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(verdict.to_dict(), indent=2), encoding="utf-8")
    return out


def write_junit_xml(verdict: GateVerdict, path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    suite = ET.Element(
        "testsuite",
        name=f"ChronoGuard.{verdict.contract.name}",
        tests="1",
        failures="1" if verdict.status is GateStatus.FAIL else "0",
        errors="1" if verdict.status is GateStatus.INCONCLUSIVE else "0",
    )
    tc = ET.SubElement(
        suite,
        "testcase",
        classname="chronoguard.release_gate",
        name=f"{verdict.contract.name} ({verdict.run_id})",
    )
    if verdict.status is GateStatus.FAIL:
        fail = ET.SubElement(tc, "failure", message="; ".join(verdict.reasons))
        fail.text = "\n".join(
            f"[{f.category.value}] ({f.severity}, conf={f.confidence}) {f.summary}"
            for f in verdict.findings
        )
    elif verdict.status is GateStatus.INCONCLUSIVE:
        err = ET.SubElement(tc, "error", message="; ".join(verdict.reasons))
        err.text = "\n".join(verdict.reasons)

    tree = ET.ElementTree(suite)
    tree.write(out, encoding="utf-8", xml_declaration=True)
    return out


def write_markdown_report(verdict: GateVerdict, path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    c = verdict.comparison
    b = c.baseline
    cand = c.candidate
    env = verdict.environment

    lines = [
        f"# ChronoGuard Engineering Report — `{verdict.run_id}`",
        "",
        f"## Release Gate Verdict: **{verdict.status.value}** (Exit Code `{verdict.exit_code}`)",
        "",
        "### Gate Reasons",
    ]
    for r in verdict.reasons:
        lines.append(f"- {r}")

    lines += [
        "",
        "### QNX 8.0 Target Environment Fingerprint",
        f"- **Target Host:** `{env.target_host}`",
        f"- **System (`uname -a`):** `{env.target_uname}`",
        f"- **Clock Frequency (`cycles_per_sec`):** `{env.cycles_per_sec:,} Hz`",
        f"- **CPUs:** `{env.cpu_count}` | **Virtualized:** `{env.is_virtualized}`",
        f"- **Timestamp (UTC):** `{env.timestamp_utc}`",
        "",
        "### Baseline vs Candidate Timing Distribution (Native `ClockCycles()`)",
        "",
        "| Metric | Baseline | Candidate | Delta |",
        "|---|---:|---:|---:|",
        f"| Samples | {b.count} | {cand.count} | — |",
        f"| Median (P50) | {b.median_us:.2f} us | {cand.median_us:.2f} us | {c.median_delta_us:+.2f} us ({c.median_delta_pct:+.1f}%) |",
        f"| P95 Latency | {b.p95_us:.2f} us | {cand.p95_us:.2f} us | {c.p95_delta_us:+.2f} us ({c.p95_delta_pct:+.1f}%) |",
        f"| P99 Latency | {b.p99_us:.2f} us | {cand.p99_us:.2f} us | {c.p99_delta_us:+.2f} us ({c.p99_delta_pct:+.1f}%) |",
        f"| Max Latency | {b.max_us:.2f} us | {cand.max_us:.2f} us | {cand.max_us - b.max_us:+.2f} us |",
        f"| Tail Jitter (P99-P50) | {b.jitter_us:.2f} us | {cand.jitter_us:.2f} us | {c.jitter_delta_us:+.2f} us |",
        f"| CV (Noise) | {b.cv:.4f} | {cand.cv:.4f} | — |",
        f"| Deadline Misses (>{verdict.contract.deadline_us:.0f} us) | {b.deadline_misses} | {cand.deadline_misses} | {cand.deadline_misses - b.deadline_misses:+d} |",
        f"| Functional Failures | {b.functional_failures} | {cand.functional_failures} | — |",
        "",
        f"- **Mann-Whitney U:** `{c.mann_whitney_u}` (`p = {c.p_value:.2e}`, significant=`{c.statistically_significant}`)",
        f"- **P95 Delta 95% Bootstrap CI:** `[{c.p95_ci_low_us:+.2f}, {c.p95_ci_high_us:+.2f}] us`",
        f"- **P99 Delta 95% Bootstrap CI:** `[{c.p99_ci_low_us:+.2f}, {c.p99_ci_high_us:+.2f}] us`",
    ]
    if verdict.trace_overhead_pct is not None:
        lines.append(f"- **Measured Diagnostic Trace Overhead:** `{verdict.trace_overhead_pct:.2f}%`")

    lines += ["", "### Causal Attribution Findings (Deterministic, Trace-Backed)"]
    if not verdict.findings:
        lines.append("- No timing regressions or contract violations detected.")
    else:
        for idx, f in enumerate(verdict.findings, 1):
            lines += [
                f"#### {idx}. `{f.category.value}` — {f.severity} (Confidence: {f.confidence:.2f})",
                f"- **Summary:** {f.summary}",
                f"- **Delta:** {f.delta_description}",
                f"- **Recommendation:** {f.recommendation}",
            ]
            if f.trace_evidence:
                lines.append("- **Supporting Kernel Trace Evidence:**")
                for ev in f.trace_evidence[:4]:
                    lines.append(
                        f"  - `t={ev.timestamp_us:.1f} us` `CPU:{ev.cpu:02d}` `{ev.event_name}` "
                        f"(pid={ev.pid}, tid={ev.tid}): {ev.detail}"
                    )

    if verdict.critical_path_diff and verdict.critical_path_diff.get("status") == "RECONSTRUCTED":
        cpd = verdict.critical_path_diff
        lines += [
            "",
            "### Critical-Path Causal Segment Diff (Zero Double-Counting Partition)",
            f"- **Summary:** {cpd.get('reason')}",
            f"- **Zero Double-Counting Check Passed:** `{cpd.get('double_count_check_passed')}`",
            "",
            "| Kernel State | Baseline P95 Job (us) | Candidate P95 Job (us) | Delta (us) | Share of Regression |",
            "|---|---:|---:|---:|---:|",
        ]
        for attr in cpd.get("state_attributions", []):
            lines.append(
                f"| `{attr['state']}` | {attr['baseline_us']:.2f} | {attr['candidate_us']:.2f} | "
                f"{attr['delta_us']:+.2f} | {attr['contribution_pct']:+.1f}% |"
            )

    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out
