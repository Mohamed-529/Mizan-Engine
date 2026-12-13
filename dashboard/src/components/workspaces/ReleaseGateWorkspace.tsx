import React, { useMemo, useState } from "react";
import {
  Activity,
  CheckSquare,
  ChevronDown,
  ChevronRight,
  GitBranch,
  Layers,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import {
  COMPETITOR_BENCHMARK_SUMMARY,
  DETECTION_COVERAGE_14,
  FAILURE_CATEGORY_TAXONOMY,
  RTOS_SCOPE_AND_ROADMAP,
  VALIDATION_EVIDENCE_SUMMARY,
} from "../../data/showcaseCatalog";
import { formatCount, formatPct, formatUs } from "../../lib/workstationLogic";
import type { GateReport, RunListItem, WorkspaceId } from "../../types";

interface Props {
  runs: RunListItem[];
  selectedId: string;
  report: GateReport | null;
  reportCache: Record<string, GateReport>;
  onSelectRun: (runId: string) => void;
  onNavigateWorkspace: (ws: WorkspaceId) => void;
}

type ValidationTab = "coverage" | "reliability" | "competitors" | "ci_roadmap";

export function ReleaseGateWorkspace({
  runs,
  selectedId,
  report,
  reportCache,
  onSelectRun,
  onNavigateWorkspace,
}: Props) {
  const [checksOpen, setChecksOpen] = useState(false);
  const [matrixSearch, setMatrixSearch] = useState("");
  const [matrixFilter, setMatrixFilter] = useState<"ALL" | "PASS" | "FAIL" | "INCONCLUSIVE">("ALL");
  const [showcaseOpen, setShowcaseOpen] = useState(false);
  const [validationTab, setValidationTab] = useState<ValidationTab>("coverage");

  const filteredRuns = useMemo(() => {
    const q = matrixSearch.trim().toLowerCase();
    return runs.filter((r) => {
      if (matrixFilter !== "ALL" && r.status !== matrixFilter) return false;
      if (!q) return true;
      return (
        r.run_id.toLowerCase().includes(q) ||
        r.status.toLowerCase().includes(q) ||
        r.findings.some((f) => f.toLowerCase().includes(q))
      );
    });
  }, [runs, matrixSearch, matrixFilter]);

  const recordedRunIds = useMemo(() => new Set(runs.map((r) => r.run_id)), [runs]);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      {/* Page Header */}
      <div className="page-head">
        <div>
          <h1 className="page-title">Release Gate &amp; Experiment Overview</h1>
          <p className="page-subtitle">
            Measure · Explain · Verify — Deterministic QNX 8.0 release gate evaluation across recorded experiment runs.
          </p>
        </div>
        <div className="panel-tight mono" style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 11 }}>
          <span className="kicker">Gate Matrix:</span>
          <span className={`text-pass ${report?.status === "PASS" ? "font-bold" : ""}`}>PASS [0]</span>
          <span className="text-muted">·</span>
          <span className={`text-fail ${report?.status === "FAIL" ? "font-bold" : ""}`}>FAIL [1]</span>
          <span className="text-muted">·</span>
          <span className={`text-inconclusive ${report?.status === "INCONCLUSIVE" ? "font-bold" : ""}`}>
            INCONCLUSIVE [2]
          </span>
        </div>
      </div>

      {/* Primary Verdict Banner */}
      {!report ? (
        <section className="panel" aria-label="Empty workspace state">
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 12 }}>
            <div>
              <h2 className="section-title">No experiment run selected</h2>
              <p className="page-subtitle">
                Select a recorded forensic run from History or configure a live A/B experiment in Experiment Studio.
              </p>
            </div>
            <button type="button" className="btn-solid" onClick={() => onNavigateWorkspace("studio")}>
              Open Experiment Studio
            </button>
          </div>
        </section>
      ) : (
        <>
          <section id="primary-verdict-section" className={`verdict-box ${report.status}`} aria-label="Release gate verdict">
            <div className="verdict-top">
              <div className="verdict-main">
                <span className={`gate-pill ${report.status} mono`} style={{ fontSize: 12, padding: "5px 10px" }}>
                  {report.status === "PASS" ? <ShieldCheck size={14} /> : <ShieldAlert size={14} />}
                  <span>RELEASE GATE: {report.status} [{report.exit_code}]</span>
                </span>
                <div style={{ display: "flex", flexDirection: "column", gap: 3 }}>
                  <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
                    <strong style={{ fontSize: 13 }}>{report.run_id}</strong>
                    <span className="mono text-muted" style={{ fontSize: 11 }}>
                      contract={report.contract.name} · deadline={formatUs(report.contract.deadline_us)} · max_p95={formatUs(report.contract.max_p95_us)} · max_p99={formatUs(report.contract.max_p99_us)}
                    </span>
                  </div>
                  <p style={{ margin: 0, fontSize: 12, color: "var(--on-surface-muted)" }}>
                    {report.status === "PASS"
                      ? `All ${report.comparison.candidate.count} candidate jobs met the ${formatUs(report.contract.deadline_us)} deadline with ${report.comparison.candidate.functional_failures} functional failures.`
                      : report.reasons[0] || "Timing or integrity condition triggered non-pass gate verdict."}
                  </p>
                </div>
              </div>

              <div className="verdict-actions">
                <button
                  type="button"
                  className="btn-outline"
                  aria-expanded={checksOpen}
                  aria-controls="verdict-checks-panel"
                  onClick={() => setChecksOpen((v) => !v)}
                >
                  <CheckSquare size={13} />
                  <span>Contract Checks ({report.reasons.length})</span>
                </button>
                <button type="button" className="btn-outline" onClick={() => onNavigateWorkspace("regression")}>
                  <Activity size={13} className="text-ready" />
                  <span>Regression</span>
                </button>
                <button type="button" className="btn-outline" onClick={() => onNavigateWorkspace("causal")}>
                  <GitBranch size={13} className="text-fail" />
                  <span>Causal Chain</span>
                </button>
                <button type="button" className="btn-outline" onClick={() => onNavigateWorkspace("trace")}>
                  <Layers size={13} className="text-pass" />
                  <span>Trace Evidence</span>
                </button>
              </div>
            </div>

            {checksOpen && (
              <div id="verdict-checks-panel" className="checks-grid">
                {report.reasons.length === 0 ? (
                  <div className="panel-tight mono text-pass" style={{ fontSize: 11 }}>
                    All timing contract bounds, Mann-Whitney U significance, and Phase B trace integrity checks passed.
                  </div>
                ) : (
                  report.reasons.map((reason, idx) => (
                    <div key={idx} className="panel-tight" style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11 }}>
                        <span className="kicker">Check #{idx + 1}</span>
                        <span className={`mono ${report.status === "FAIL" ? "text-fail" : "text-inconclusive"}`}>
                          {report.status}
                        </span>
                      </div>
                      <span className="mono text-muted" style={{ fontSize: 11 }}>
                        {reason}
                      </span>
                    </div>
                  ))
                )}
              </div>
            )}
          </section>

          {/* 4 KPI Telemetry Cards */}
          <section className="kpi-grid-4" aria-label="Primary telemetry summary">
            <article className="panel-tight">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span className="kicker">P99 / P95 Latency</span>
                <span className={`mono ${report.comparison.p95_delta_pct > 15 ? "text-fail" : "text-pass"}`} style={{ fontSize: 11 }}>
                  {formatPct(report.comparison.p95_delta_pct)} P95
                </span>
              </div>
              <div className="kpi-val-lg mono" style={{ margin: "6px 0 3px" }}>
                {formatUs(report.comparison.candidate.p99_us)}
              </div>
              <div className="mono text-muted" style={{ fontSize: 11 }}>
                P95: {formatUs(report.comparison.candidate.p95_us)} vs {formatUs(report.comparison.baseline.p95_us)} base
              </div>
            </article>

            <article className="panel-tight">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span className="kicker">Jitter (IQR) &amp; 95% CI</span>
                <span className="mono text-muted" style={{ fontSize: 11 }}>
                  p={report.comparison.p_value.toExponential(1)}
                </span>
              </div>
              <div className="kpi-val-lg mono" style={{ margin: "6px 0 3px" }}>
                {formatUs(report.comparison.candidate.iqr_us)}
              </div>
              <div className="mono text-muted" style={{ fontSize: 11 }}>
                Tail Jitter {formatUs(report.comparison.candidate.jitter_us)} · CI [{report.comparison.p95_ci_low_us.toFixed(0)}, {report.comparison.p95_ci_high_us.toFixed(0)}]
              </div>
            </article>

            <article className="panel-tight">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span className="kicker">Misses &amp; Functional</span>
                <span className={`mono ${report.comparison.candidate.deadline_misses > 0 ? "text-fail" : "text-pass"}`} style={{ fontSize: 11 }}>
                  {(report.comparison.candidate.deadline_miss_rate * 100).toFixed(1)}% MISS
                </span>
              </div>
              <div
                className={`kpi-val-lg mono ${report.comparison.candidate.deadline_misses > 0 ? "text-fail" : "text-pass"}`}
                style={{ margin: "6px 0 3px" }}
              >
                {report.comparison.candidate.deadline_misses} / {report.comparison.candidate.count}
              </div>
              <div className="mono text-pass" style={{ fontSize: 11 }}>
                Functional failures: {report.comparison.candidate.functional_failures} / {report.comparison.candidate.count}
              </div>
            </article>

            <article className="panel-tight">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span className="kicker">Phase B Overhead</span>
                <span className="mono text-ready" style={{ fontSize: 11 }}>
                  {report.candidate_trace?.integrity_ok ? "INTEGRITY OK" : "CHECK TRACE"}
                </span>
              </div>
              <div className="kpi-val-lg mono" style={{ margin: "6px 0 3px" }}>
                {report.trace_overhead_pct !== null ? `${report.trace_overhead_pct.toFixed(2)}%` : "Unavailable"}
              </div>
              <div className="mono text-muted" style={{ fontSize: 11 }}>
                {formatCount(report.candidate_trace?.total_events)} kernel events · {report.findings.length} findings
              </div>
            </article>
          </section>
        </>
      )}

      {/* Searchable & Filterable Experiment Verification Matrix */}
      <section className="panel" aria-label="Experiment run verification matrix">
        <div className="panel-head">
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <h2 className="section-title">Experiment Verification Matrix</h2>
            <span className="gate-pill NEUTRAL mono">{filteredRuns.length} RUNS</span>
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
            <input
              type="search"
              className="input-field-sm mono"
              style={{ width: 200 }}
              placeholder="Filter runs or findings..."
              aria-label="Filter experiment matrix"
              value={matrixSearch}
              onChange={(e) => setMatrixSearch(e.target.value)}
            />
            <div className="tab-group" role="group" aria-label="Filter matrix by release gate">
              {(["ALL", "PASS", "FAIL", "INCONCLUSIVE"] as const).map((st) => (
                <button
                  key={st}
                  type="button"
                  className={`tab-btn mono ${matrixFilter === st ? "active" : ""}`}
                  onClick={() => setMatrixFilter(st)}
                >
                  {st}
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="table-wrap">
          <table className="ws-table">
            <thead>
              <tr>
                <th>Run / Causal Findings</th>
                <th className="num">P95 (Base / Cand)</th>
                <th className="num">P99 (Cand)</th>
                <th className="num">Misses / Func</th>
                <th>Delta / Integrity</th>
                <th className="num">Release Gate</th>
                <th className="num">Inspect</th>
              </tr>
            </thead>
            <tbody>
              {filteredRuns.map((r) => {
                const cached = reportCache[r.run_id] ?? (report?.run_id === r.run_id ? report : null);
                const isSelected = r.run_id === selectedId;
                return (
                  <tr
                    key={r.run_id}
                    className={isSelected ? "row-selected" : ""}
                    onClick={() => onSelectRun(r.run_id)}
                    style={{ cursor: "pointer" }}
                  >
                    <td>
                      <div style={{ fontWeight: 600 }} className="mono">
                        {r.run_id}
                      </div>
                      <div className="mono text-muted" style={{ fontSize: 11 }}>
                        {r.findings.length > 0 ? r.findings.slice(0, 3).join(", ") : "Clean control — 0 findings"}
                        {r.findings.length > 3 ? ` +${r.findings.length - 3}` : ""}
                      </div>
                    </td>
                    <td className="num mono">
                      <span className="text-muted">{r.p95_base_us.toFixed(1)}</span> /{" "}
                      <span className={r.p95_delta_pct > 15 ? "text-fail" : "text-pass"}>
                        {r.p95_cand_us.toFixed(1)} µs
                      </span>
                    </td>
                    <td className="num mono">
                      {cached ? formatUs(cached.comparison.candidate.p99_us) : "—"}
                    </td>
                    <td className="num mono">
                      <span className={r.deadline_misses > 0 ? "text-fail" : "text-pass"}>
                        {r.deadline_misses} misses
                      </span>
                      {cached ? ` · ${cached.comparison.candidate.functional_failures} func err` : ""}
                    </td>
                    <td className="mono" style={{ fontSize: 11 }}>
                      <span className={r.p95_delta_pct > 15 ? "text-fail" : "text-pass"}>
                        {formatPct(r.p95_delta_pct)}
                      </span>
                      {cached?.critical_path_diff ? ` · CP:${cached.critical_path_diff.status}` : ""}
                    </td>
                    <td className="num">
                      <span className={`gate-pill ${r.status} mono`}>
                        {r.status} [{r.exit_code}]
                      </span>
                    </td>
                    <td className="num mono" onClick={(e) => e.stopPropagation()}>
                      <button
                        type="button"
                        className="btn-outline btn-sm"
                        onClick={() => {
                          onSelectRun(r.run_id);
                          onNavigateWorkspace("regression");
                        }}
                      >
                        Reg
                      </button>{" "}
                      <button
                        type="button"
                        className="btn-outline btn-sm"
                        onClick={() => {
                          onSelectRun(r.run_id);
                          onNavigateWorkspace("causal");
                        }}
                      >
                        Causal
                      </button>{" "}
                      <button
                        type="button"
                        className="btn-outline btn-sm"
                        onClick={() => {
                          onSelectRun(r.run_id);
                          onNavigateWorkspace("trace");
                        }}
                      >
                        Trace
                      </button>
                    </td>
                  </tr>
                );
              })}
              {filteredRuns.length === 0 && (
                <tr>
                  <td colSpan={7} className="text-muted" style={{ textAlign: "center", padding: 16 }}>
                    No runs match the current search or verdict filter.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Level 3: Engineering Validation & Evidence Showcase (Progressive Disclosure) */}
      <section className="panel" aria-label="Engineering validation and showcase">
        <div className="panel-head" style={{ marginBottom: showcaseOpen ? 12 : 0, borderBottom: showcaseOpen ? undefined : "none", paddingBottom: showcaseOpen ? 10 : 0 }}>
          <div>
            <h2 className="section-title">Engineering Validation &amp; Evidence Showcase</h2>
            <p className="page-subtitle">
              14 verified detection areas ({FAILURE_CATEGORY_TAXONOMY.length} backend FailureCategory enums), 10x repeatability, 5m43s live soak, competitive validation &amp; RTOS scope.
            </p>
          </div>
          <button
            type="button"
            className="btn-outline"
            aria-expanded={showcaseOpen}
            onClick={() => setShowcaseOpen((v) => !v)}
          >
            {showcaseOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
            <span>{showcaseOpen ? "Hide Validation Evidence" : "Explore Verification Matrix"}</span>
          </button>
        </div>

        {showcaseOpen && (
          <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <div className="tab-group" role="tablist" aria-label="Validation evidence categories">
              {(
                [
                  { id: "coverage", label: "14-Area Detection Matrix" },
                  { id: "reliability", label: "Repeatability, Soak & Hardware" },
                  { id: "competitors", label: "Competitive Validation" },
                  { id: "ci_roadmap", label: "CI Gate, Security & RTOS Roadmap" },
                ] as const
              ).map((t) => (
                <button
                  key={t.id}
                  type="button"
                  role="tab"
                  aria-selected={validationTab === t.id}
                  className={`tab-btn ${validationTab === t.id ? "active" : ""}`}
                  onClick={() => setValidationTab(t.id)}
                >
                  {t.label}
                </button>
              ))}
            </div>

            {validationTab === "coverage" && (
              <div className="table-wrap">
                <table className="ws-table">
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Detection Area</th>
                      <th>Backend Categories</th>
                      <th>Mechanism</th>
                      <th>Verified Experiment / Control</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {DETECTION_COVERAGE_14.map((row) => (
                      <tr key={row.id}>
                        <td className="mono">{row.id}</td>
                        <td><strong>{row.area}</strong></td>
                        <td className="mono" style={{ fontSize: 11 }}>{row.categories.join(", ")}</td>
                        <td style={{ fontSize: 12 }}>{row.mechanism}</td>
                        <td className="mono" style={{ fontSize: 11 }}>
                          <div>{row.experimentLabel}</div>
                          <div className="text-muted">Neg: {row.negativeControl} · {row.automatedTest}</div>
                        </td>
                        <td>
                          {row.experimentRunId && recordedRunIds.has(row.experimentRunId) ? (
                            <button
                              type="button"
                              className="btn-outline btn-sm mono"
                              onClick={() => onSelectRun(row.experimentRunId!)}
                            >
                              Load Run
                            </button>
                          ) : (
                            <span className="gate-pill READY mono">{row.status}</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {validationTab === "reliability" && (
              <div className="grid-3">
                <div className="panel-recessed">
                  <div className="kicker">10-Trial Identical-Build Repeatability</div>
                  <div className="kpi-val-lg mono text-pass" style={{ margin: "6px 0" }}>
                    {VALIDATION_EVIDENCE_SUMMARY.repeatability.falseFailCount} / {VALIDATION_EVIDENCE_SUMMARY.repeatability.trials} False FAIL
                  </div>
                  <p className="page-subtitle">
                    {VALIDATION_EVIDENCE_SUMMARY.repeatability.totalSamples} Phase A samples · Wilson 95% CI {VALIDATION_EVIDENCE_SUMMARY.repeatability.wilson95CiPct}.{" "}
                    {VALIDATION_EVIDENCE_SUMMARY.repeatability.note}
                  </p>
                </div>

                <div className="panel-recessed">
                  <div className="kicker">Live QNX 8.0 Endurance Soak</div>
                  <div className="kpi-val-lg mono text-pass" style={{ margin: "6px 0" }}>
                    {VALIDATION_EVIDENCE_SUMMARY.soakEndurance.completedJobs}
                  </div>
                  <p className="page-subtitle">
                    {VALIDATION_EVIDENCE_SUMMARY.soakEndurance.wallClock} · {VALIDATION_EVIDENCE_SUMMARY.soakEndurance.deadlineMisses} misses ·{" "}
                    {VALIDATION_EVIDENCE_SUMMARY.soakEndurance.slopeUsPerJob} · {VALIDATION_EVIDENCE_SUMMARY.soakEndurance.memoryStability}.{" "}
                    <strong>Limitation:</strong> {VALIDATION_EVIDENCE_SUMMARY.soakEndurance.limitation}
                  </p>
                </div>

                <div className="panel-recessed">
                  <div className="kicker">VM Execution vs Physical Hardware</div>
                  <div className="kpi-val-lg mono text-ready" style={{ margin: "6px 0" }}>
                    x86_64 KVM + ARM64 Build
                  </div>
                  <p className="page-subtitle">
                    {VALIDATION_EVIDENCE_SUMMARY.hardwareAndCi.verifiedVmTarget}. {VALIDATION_EVIDENCE_SUMMARY.hardwareAndCi.arm64Build}.{" "}
                    <strong>Blocker:</strong> {VALIDATION_EVIDENCE_SUMMARY.hardwareAndCi.hardwareBlocker}
                  </p>
                </div>
              </div>
            )}

            {validationTab === "competitors" && (
              <div className="table-wrap">
                <table className="ws-table">
                  <thead>
                    <tr>
                      <th>Tool</th>
                      <th>Role</th>
                      <th>Verified Strengths</th>
                      <th>Observed Boundary vs Mizan Engine</th>
                    </tr>
                  </thead>
                  <tbody>
                    {COMPETITOR_BENCHMARK_SUMMARY.map((c) => (
                      <tr key={c.tool}>
                        <td><strong>{c.tool}</strong></td>
                        <td className="mono" style={{ fontSize: 11 }}>{c.role}</td>
                        <td style={{ fontSize: 12 }}>{c.strengths}</td>
                        <td style={{ fontSize: 12 }}>{c.observedLimitationVsMizan}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {validationTab === "ci_roadmap" && (
              <div className="split-1-1">
                <div className="panel-recessed">
                  <div className="kicker">Hosted CI, Security &amp; Release Artifacts</div>
                  <ul style={{ margin: "8px 0 0", paddingLeft: 18, fontSize: 12 }}>
                    <li>37/37 Python unit, causal graph, hardening &amp; security tests passing.</li>
                    <li>{VALIDATION_EVIDENCE_SUMMARY.hardwareAndCi.hostedCiNote}</li>
                    <li>Loopback-only HTTP API by default, ELF64 validation, CLI arg sanitization, workload allowlist, and non-blocking execution lock.</li>
                    <li>Offline CLI analysis supported via <code>python3 -m chronoguard analyze --run-dir ...</code>.</li>
                  </ul>
                </div>

                <div className="panel-recessed">
                  <div className="kicker">Engineering Scope &amp; Future RTOS Adapters</div>
                  <p className="page-subtitle" style={{ marginTop: 6 }}>
                    <strong>Relevant Domains:</strong> {RTOS_SCOPE_AND_ROADMAP.domains.join(", ")} (engineering applicability, not certification or customer claims).
                  </p>
                  <p className="page-subtitle" style={{ marginTop: 6 }}>
                    <strong>Supported Today:</strong> {RTOS_SCOPE_AND_ROADMAP.supportedToday.platform} ({RTOS_SCOPE_AND_ROADMAP.supportedToday.mechanisms}).
                  </p>
                  <p className="page-subtitle" style={{ marginTop: 6 }}>
                    <strong>Future Platform Adapters (Roadmap):</strong>{" "}
                    {RTOS_SCOPE_AND_ROADMAP.futureAdapters.map((a) => `${a.platform} (${a.adapter})`).join("; ")}.
                  </p>
                </div>
              </div>
            )}
          </div>
        )}
      </section>

      {/* Bottom Provenance & Export Strip */}
      {report && (
        <section className="panel-recessed" aria-label="Run metadata and exports" style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: 10 }}>
          <div className="mono text-muted" style={{ display: "flex", flexWrap: "wrap", gap: 12, fontSize: 11 }}>
            <span>TARGET: {report.environment.target_uname} ({report.environment.is_virtualized ? "QEMU/KVM VM" : "Physical"})</span>
            <span>PHASE A: ClockCycles() · {report.comparison.baseline.count}/{report.comparison.candidate.count} samples</span>
            <span>BASE SHA: {report.environment.baseline_binary_sha256 ? report.environment.baseline_binary_sha256.slice(0, 12) : "Unavailable"}</span>
            <span>CAND SHA: {report.environment.candidate_binary_sha256 ? report.environment.candidate_binary_sha256.slice(0, 12) : "Unavailable"}</span>
          </div>
          <div style={{ display: "flex", gap: 6 }}>
            <a className="btn-outline btn-sm mono" href={`/api/runs/${encodeURIComponent(report.run_id)}/artifact/report.json`}>
              report.json
            </a>
            <a className="btn-outline btn-sm mono" href={`/api/runs/${encodeURIComponent(report.run_id)}/artifact/report.md`}>
              report.md
            </a>
            <a className="btn-outline btn-sm mono" href={`/api/runs/${encodeURIComponent(report.run_id)}/artifact/junit.xml`}>
              junit.xml
            </a>
          </div>
        </section>
      )}
    </div>
  );
}
