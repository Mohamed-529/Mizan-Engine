import React, { useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, Play, RefreshCw, ShieldAlert } from "lucide-react";
import { WORKLOAD_MODES } from "../../data/showcaseCatalog";
import { validateExperimentConfig } from "../../lib/workstationLogic";
import type { HealthInfo, RunListItem, WorkspaceId } from "../../types";

export interface ExecuteExperimentPayload {
  execution_type: "reference" | "custom_binary";
  name?: string;
  baseline_mode?: string;
  candidate_mode?: string;
  baseline_binary?: string;
  candidate_binary?: string;
  baseline_args?: string;
  candidate_args?: string;
  inject_interferer: boolean;
  deadline_us: number;
  max_p95_us: number;
  max_p99_us: number;
  runs: number;
  iterations: number;
  warmup: number;
}

interface Props {
  health: HealthInfo | null;
  runs: RunListItem[];
  runningLive: boolean;
  runError: string | null;
  lastCompletedRunId: string | null;
  onExecute: (payload: ExecuteExperimentPayload) => Promise<void>;
  onSelectRun: (runId: string) => void;
  onNavigateWorkspace: (ws: WorkspaceId) => void;
}

export function ExperimentStudioWorkspace({
  health,
  runs,
  runningLive,
  runError,
  lastCompletedRunId,
  onExecute,
  onSelectRun,
  onNavigateWorkspace,
}: Props) {
  const [execType, setExecType] = useState<"reference" | "custom_binary">("reference");
  const [contractName, setContractName] = useState("qnx-control-loop-100hz");
  const [baselineMode, setBaselineMode] = useState("baseline");
  const [candidateMode, setCandidateMode] = useState("mutex_contention");
  const [baselineBinary, setBaselineBinary] = useState("examples/external_app/build/ext_sensor_baseline");
  const [candidateBinary, setCandidateBinary] = useState("examples/external_app/build/ext_sensor_candidate");
  const [baselineArgs, setBaselineArgs] = useState("--iterations 45 --warmup 10 --deadline-us 2500");
  const [candidateArgs, setCandidateArgs] = useState("--iterations 45 --warmup 10 --deadline-us 2500");
  const [injectInterferer, setInjectInterferer] = useState(false);

  const [deadlineUs, setDeadlineUs] = useState(2500);
  const [maxP95Us, setMaxP95Us] = useState(2000);
  const [maxP99Us, setMaxP99Us] = useState(2400);
  const [numRuns, setNumRuns] = useState(2);
  const [iterations, setIterations] = useState(45);
  const [warmup, setWarmup] = useState(10);

  const validation = useMemo(
    () =>
      validateExperimentConfig({
        executionType: execType,
        baselineMode,
        candidateMode,
        baselineBinary,
        candidateBinary,
        baselineArgs,
        candidateArgs,
        deadlineUs,
        maxP95Us,
        maxP99Us,
        runs: numRuns,
        iterations,
        warmup,
      }),
    [
      execType,
      baselineMode,
      candidateMode,
      baselineBinary,
      candidateBinary,
      baselineArgs,
      candidateArgs,
      deadlineUs,
      maxP95Us,
      maxP99Us,
      numRuns,
      iterations,
      warmup,
    ]
  );

  const basicModes = WORKLOAD_MODES.filter((m) => m.group === "basic");
  const advancedModes = WORKLOAD_MODES.filter((m) => m.group === "advanced");
  const selectedCandSpec = WORKLOAD_MODES.find((m) => m.id === candidateMode);
  const hasExternalRun = runs.some((r) => r.run_id === "external-sensor-app-regression");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!validation.valid || runningLive || !health?.connected) return;
    if (execType === "custom_binary") {
      await onExecute({
        execution_type: "custom_binary",
        name: contractName.trim() || "custom-qnx-binary",
        baseline_binary: baselineBinary.trim(),
        candidate_binary: candidateBinary.trim(),
        baseline_args: baselineArgs,
        candidate_args: candidateArgs,
        inject_interferer: injectInterferer,
        deadline_us: deadlineUs,
        max_p95_us: maxP95Us,
        max_p99_us: maxP99Us,
        runs: numRuns,
        iterations,
        warmup,
      });
    } else {
      await onExecute({
        execution_type: "reference",
        name: contractName.trim() || `${baselineMode}-vs-${candidateMode}`,
        baseline_mode: baselineMode,
        candidate_mode: candidateMode,
        inject_interferer: injectInterferer,
        deadline_us: deadlineUs,
        max_p95_us: maxP95Us,
        max_p99_us: maxP99Us,
        runs: numRuns,
        iterations,
        warmup,
      });
    }
  };

  return (
    <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <div className="page-head">
        <div>
          <h1 className="page-title">Experiment Studio (A/B Configuration)</h1>
          <p className="page-subtitle">
            Orchestrate real Baseline vs. Candidate execution on QNX 8.0 (<code>ClockCycles()</code> Phase A + <code>tracelogger -w</code> Phase B).
          </p>
        </div>

        <span className={`gate-pill ${validation.valid ? "PASS" : "FAIL"} mono`}>
          {validation.valid ? "CONFIG VALID" : "INVALID CONFIG"}
        </span>
      </div>

      {/* Studio Lifecycle & Error Banner */}
      {runError && (
        <div className="state-banner FAIL" role="alert">
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <ShieldAlert size={15} />
            <span className="mono" style={{ fontSize: 12 }}>{runError}</span>
          </div>
        </div>
      )}

      {lastCompletedRunId && !runningLive && !runError && (
        <div className="state-banner PASS" role="status">
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <CheckCircle2 size={15} />
            <span className="mono" style={{ fontSize: 12 }}>
              Live QNX 8.0 experiment completed: <strong>{lastCompletedRunId}</strong>
            </span>
          </div>
          <div style={{ display: "flex", gap: 6 }}>
            <button type="button" className="btn-outline btn-sm" onClick={() => onNavigateWorkspace("release_gate")}>
              01 Release Gate
            </button>
            <button type="button" className="btn-outline btn-sm" onClick={() => onNavigateWorkspace("causal")}>
              03 Causal Graph
            </button>
            <button type="button" className="btn-outline btn-sm" onClick={() => onNavigateWorkspace("trace")}>
              04 Trace Timeline
            </button>
          </div>
        </div>
      )}

      <div className="split-1-1">
        {/* Left Pane: Execution Mode */}
        <section className="panel" aria-label="Execution mode configuration" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div className="panel-head" style={{ marginBottom: 0 }}>
            <h2 className="section-title">Execution Mode</h2>
            <div className="tab-group" role="tablist" aria-label="Execution mode">
              <button
                type="button"
                role="tab"
                aria-selected={execType === "reference"}
                className={`tab-btn ${execType === "reference" ? "active" : ""}`}
                onClick={() => setExecType("reference")}
              >
                Reference Workload (11 Modes)
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={execType === "custom_binary"}
                className={`tab-btn ${execType === "custom_binary" ? "active" : ""}`}
                onClick={() => setExecType("custom_binary")}
              >
                Custom QNX Binary
              </button>
            </div>
          </div>

          {execType === "reference" ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <span className="kicker">Baseline Workload (A)</span>
                <select
                  className="select-field mono"
                  value={baselineMode}
                  onChange={(e) => setBaselineMode(e.target.value)}
                >
                  <optgroup label="Basic (5)">
                    {basicModes.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.label}
                      </option>
                    ))}
                  </optgroup>
                  <optgroup label="Advanced (6)">
                    {advancedModes.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.label}
                      </option>
                    ))}
                  </optgroup>
                </select>
              </label>

              <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <span className="kicker">Candidate Workload (B)</span>
                <select
                  className="select-field mono"
                  value={candidateMode}
                  onChange={(e) => setCandidateMode(e.target.value)}
                >
                  <optgroup label="Basic (5)">
                    {basicModes.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.label}
                      </option>
                    ))}
                  </optgroup>
                  <optgroup label="Advanced (6)">
                    {advancedModes.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.label}
                      </option>
                    ))}
                  </optgroup>
                </select>
              </label>

              {selectedCandSpec && (
                <div className="panel-recessed" style={{ fontSize: 12 }}>
                  <div className="kicker">Candidate Mode Profile ({selectedCandSpec.id})</div>
                  <p style={{ margin: "4px 0" }}>{selectedCandSpec.summary}</p>
                  <div className="mono text-muted" style={{ fontSize: 11 }}>
                    Expected failure taxonomy:{" "}
                    {selectedCandSpec.expectedCategories.length > 0
                      ? selectedCandSpec.expectedCategories.join(", ")
                      : "None (Clean Control)"}
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <span className="kicker">Baseline QNX Binary Path</span>
                <input
                  type="text"
                  className="input-field mono"
                  value={baselineBinary}
                  onChange={(e) => setBaselineBinary(e.target.value)}
                />
              </label>
              <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <span className="kicker">Candidate QNX Binary Path</span>
                <input
                  type="text"
                  className="input-field mono"
                  value={candidateBinary}
                  onChange={(e) => setCandidateBinary(e.target.value)}
                />
              </label>
              <div className="split-1-1">
                <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                  <span className="kicker">Baseline CLI Args</span>
                  <input
                    type="text"
                    className="input-field mono"
                    value={baselineArgs}
                    onChange={(e) => setBaselineArgs(e.target.value)}
                  />
                </label>
                <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                  <span className="kicker">Candidate CLI Args</span>
                  <input
                    type="text"
                    className="input-field mono"
                    value={candidateArgs}
                    onChange={(e) => setCandidateArgs(e.target.value)}
                  />
                </label>
              </div>

              <div className="panel-recessed" style={{ fontSize: 11 }}>
                <div className="kicker">External Application Security &amp; Instrumentation Contract</div>
                <p style={{ margin: "4px 0" }}>
                  HTTP custom binary execution is disabled by default (`403` unless server started with <code>--enable-custom-binaries</code>). Binaries must reside inside <code>examples/</code> or <code>target/build/</code>, pass ELF64 validation, and emit JSONL timing + <code>TraceEvent(100/101)</code> markers.
                </p>
                {hasExternalRun && (
                  <button
                    type="button"
                    className="btn-outline btn-sm mono"
                    onClick={() => {
                      onSelectRun("external-sensor-app-regression");
                      onNavigateWorkspace("release_gate");
                    }}
                  >
                    Inspect Recorded External App Run (external-sensor-app-regression)
                  </button>
                )}
              </div>
            </div>
          )}

          <label
            className="panel-recessed"
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              cursor: "pointer",
            }}
          >
            <span>Inject Controlled CPU Interferer (<code>cg_interferer</code>)</span>
            <input
              type="checkbox"
              checked={injectInterferer}
              onChange={(e) => setInjectInterferer(e.target.checked)}
            />
          </label>
        </section>

        {/* Right Pane: Timing Contract */}
        <section className="panel" aria-label="Timing contract configuration" style={{ display: "flex", flexDirection: "column", justifyContent: "space-between", gap: 12 }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <div className="panel-head" style={{ marginBottom: 0 }}>
              <h2 className="section-title">Timing Contract</h2>
              <span className={`mono ${validation.valid ? "text-pass" : "text-fail"}`} style={{ fontSize: 11 }}>
                {validation.valid ? "VALIDATED" : "CHECK INPUTS"}
              </span>
            </div>

            <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              <span className="kicker">Contract Name</span>
              <input
                type="text"
                className="input-field mono"
                value={contractName}
                onChange={(e) => setContractName(e.target.value)}
              />
            </label>

            <div className="split-1-1">
              <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <span className="kicker">Deadline (<span style={{ textTransform: "none" }}>µs</span>)</span>
                <input
                  type="number"
                  step="0.1"
                  className="input-field mono"
                  value={deadlineUs}
                  onChange={(e) => setDeadlineUs(Number(e.target.value))}
                />
              </label>

              <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <span className="kicker">Max P95 Latency (<span style={{ textTransform: "none" }}>µs</span>)</span>
                <input
                  type="number"
                  step="0.1"
                  className="input-field mono"
                  value={maxP95Us}
                  onChange={(e) => setMaxP95Us(Number(e.target.value))}
                />
              </label>

              <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <span className="kicker">Max P99 Latency (<span style={{ textTransform: "none" }}>µs</span>)</span>
                <input
                  type="number"
                  step="0.1"
                  className="input-field mono"
                  value={maxP99Us}
                  onChange={(e) => setMaxP99Us(Number(e.target.value))}
                />
              </label>

              <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <span className="kicker">Number of Runs (1–10)</span>
                <input
                  type="number"
                  min={1}
                  max={10}
                  className="input-field mono"
                  value={numRuns}
                  onChange={(e) => setNumRuns(Number(e.target.value))}
                />
              </label>

              <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <span className="kicker">Iterations (10–500)</span>
                <input
                  type="number"
                  min={10}
                  max={500}
                  className="input-field mono"
                  value={iterations}
                  onChange={(e) => setIterations(Number(e.target.value))}
                />
              </label>

              <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <span className="kicker">Warmup (&gt;=0)</span>
                <input
                  type="number"
                  min={0}
                  className="input-field mono"
                  value={warmup}
                  onChange={(e) => setWarmup(Number(e.target.value))}
                />
              </label>
            </div>

            {!validation.valid ? (
              <div className="state-banner FAIL mono" style={{ fontSize: 11 }}>
                {validation.errors.join(" ")}
              </div>
            ) : validation.warnings.length > 0 ? (
              <div className="state-banner INCONCLUSIVE mono" style={{ fontSize: 11 }}>
                <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                  <AlertTriangle size={14} />
                  {validation.warnings.join(" ")}
                </span>
              </div>
            ) : (
              <div className="state-banner PASS mono" style={{ fontSize: 11 }}>
                Contract parameters valid: P95 ({maxP95Us} µs) ≤ P99 ({maxP99Us} µs) ≤ Deadline ({deadlineUs} µs).
              </div>
            )}
          </div>

          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, paddingTop: 10, borderTop: "1px solid var(--border-hairline)" }}>
            <span className="mono text-muted" style={{ fontSize: 11 }}>
              {health?.connected
                ? `Target ready: ${health.host}`
                : "Target offline — connect QNX 8.0 target to execute"}
            </span>
            <button
              type="submit"
              className="btn-solid"
              disabled={!validation.valid || runningLive || !health?.connected}
            >
              {runningLive ? <RefreshCw size={14} /> : <Play size={14} />}
              <span>{runningLive ? "Running on QNX 8.0..." : "Run Live A/B Experiment"}</span>
            </button>
          </div>
        </section>
      </div>
    </form>
  );
}
