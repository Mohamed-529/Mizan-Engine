import React, { useEffect, useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Download,
  Play,
  RefreshCw,
  ShieldAlert,
  History, Layers, ScanLine, FileDown,
  Terminal,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { HealthInfo, RunDetailPayload, RunListItem } from "./types";
import { CriticalPathTimeline } from "./components/CriticalPathTimeline";

const SCENARIOS = [
  { value: "baseline", label: "Baseline (Clean Control)" },
  { value: "mutex_contention", label: "Mutex Contention / Priority Inversion" },
  { value: "ipc_delay", label: "QNX IPC Service Delay (MsgSend/Reply)" },
  { value: "exec_slowdown", label: "On-CPU Execution Slowdown" },
  { value: "cpu_contention", label: "High-Priority CPU Contention" },
];

export default function App() {
  const [query, setQuery] = useState("");
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [runs, setRuns] = useState<RunListItem[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [detail, setDetail] = useState<RunDetailPayload | null>(null);
  const [loading, setLoading] = useState(false);

  // Live QNX 8.0 runner controls
  const [execType, setExecType] = useState<"reference" | "custom_binary">("reference");
  const [candidateMode, setCandidateMode] = useState("mutex_contention");
  const [baselineBinary, setBaselineBinary] = useState("examples/external_app/build/ext_sensor_baseline");
  const [candidateBinary, setCandidateBinary] = useState("examples/external_app/build/ext_sensor_candidate");
  const [customArgs, setCustomArgs] = useState("--iterations 45 --warmup 10 --deadline-us 2500");
  const [injectInterferer, setInjectInterferer] = useState(false);
  const [deadlineUs, setDeadlineUs] = useState(2500);
  const [runningLive, setRunningLive] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);

  const fetchIndex = async () => {
    const [hRes, rRes] = await Promise.all([
      fetch("/api/health").then((r) => r.json()),
      fetch("/api/runs").then((r) => r.json()),
    ]);
    setHealth(hRes);
    const list: RunListItem[] = rRes.runs || [];
    setRuns(list);
    if (!selectedId && list.length > 0) {
      setSelectedId(list[0].run_id);
    }
  };

  useEffect(() => {
    fetchIndex().catch(() => {});
  }, []);

  useEffect(() => {
    if (!selectedId) return;
    setLoading(true);
    fetch(`/api/runs/${encodeURIComponent(selectedId)}`)
      .then((r) => r.json())
      .then((data) => {
        if (data.report) setDetail(data);
      })
      .finally(() => setLoading(false));
  }, [selectedId]);

  const executeLiveRun = async () => {
    setRunningLive(true);
    setRunError(null);
    try {
      const body =
        execType === "custom_binary"
          ? {
              execution_type: "custom_binary",
              name: "custom-qnx-binary",
              baseline_binary: baselineBinary,
              candidate_binary: candidateBinary,
              baseline_args: customArgs,
              candidate_args: customArgs,
              inject_interferer: injectInterferer,
              deadline_us: deadlineUs,
              runs: 2,
              iterations: 45,
              warmup: 10,
            }
          : {
              execution_type: "reference",
              baseline_mode: "baseline",
              candidate_mode: candidateMode,
              inject_interferer: injectInterferer,
              deadline_us: deadlineUs,
              runs: 2,
              iterations: 45,
              warmup: 10,
            };
      const res = await fetch("/api/runs/execute", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await res.json();
      if (!res.ok) {
        setRunError(data.error || "Live QNX execution failed");
      } else {
        setDetail(data);
        setSelectedId(data.report.run_id);
        await fetchIndex();
      }
    } catch (err) {
      setRunError(String(err));
    } finally {
      setRunningLive(false);
    }
  };

  const timelineData = useMemo(() => {
    if (!detail) return [];
    const base = detail.samples.baseline || [];
    const cand = detail.samples.candidate || [];
    const len = Math.max(base.length, cand.length);
    const out = [];
    for (let i = 0; i < len; i++) {
      out.push({
        job: i,
        baseline: base[i] ? Number(base[i].total_us.toFixed(1)) : null,
        candidate: cand[i] ? Number(cand[i].total_us.toFixed(1)) : null,
      });
    }
    return out;
  }, [detail]);

  const phaseData = useMemo(() => {
    if (!detail) return [];
    const avg = (arr: number[]) =>
      arr.length ? Number((arr.reduce((a, b) => a + b, 0) / arr.length).toFixed(1)) : 0;
    const base = detail.samples.baseline || [];
    const cand = detail.samples.candidate || [];
    return [
      {
        phase: "Mutex Wait",
        baseline: avg(base.map((s) => s.mutex_wait_us)),
        candidate: avg(cand.map((s) => s.mutex_wait_us)),
      },
      {
        phase: "IPC MsgSend/Reply",
        baseline: avg(base.map((s) => s.ipc_us)),
        candidate: avg(cand.map((s) => s.ipc_us)),
      },
      {
        phase: "On-CPU Compute",
        baseline: avg(base.map((s) => s.compute_us)),
        candidate: avg(cand.map((s) => s.compute_us)),
      },
    ];
  }, [detail]);

  const report = detail?.report;

  const visibleRuns = runs.filter(r => [r.run_id, r.status].some(value =>
    value.toLowerCase().includes(query.trim().toLowerCase())
  ));

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="mark"><Activity size={26} /></span>
          <div>
            <div className="brand-title">Mizan Engine</div>
            <div className="brand-sub">ChronoGuard · QNX 8.0</div>
          </div>
        </div>

        <div className="health-pill" role="status">
          <span className={`dot ${health?.connected ? "ok" : "err"}`} />
          <div style={{ overflow: "hidden" }}>
            <div className="mono" style={{ fontWeight: 600 }}>
              {health?.connected ? "QNX 8.0 Target Online" : "QNX Target Offline"}
            </div>
            <div className="mono" style={{ fontSize: 10, color: "var(--muted)" }}>
              {health?.host || "Host unavailable"}
            </div>
          </div>
        </div>

        <div className="runner-card" id="experiment">
          <div className="section-label" style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <Terminal size={12} /> Live QNX 8.0 Experiment
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 4 }}>
            <button
              type="button"
              className={`btn ${execType === "reference" ? "" : "btn-ghost"}`}
              style={{ padding: "5px 6px", fontSize: 11 }}
              aria-pressed={execType === "reference"} onClick={() => setExecType("reference")}
            >
              Reference
            </button>
            <button
              type="button"
              className={`btn ${execType === "custom_binary" ? "" : "btn-ghost"}`}
              style={{ padding: "5px 6px", fontSize: 11 }}
              aria-pressed={execType === "custom_binary"} onClick={() => setExecType("custom_binary")}
            >
              Custom Binary
            </button>
          </div>

          {execType === "reference" ? (
            <label style={{ fontSize: 11, color: "var(--muted)" }}>
              Candidate Build Mode
              <select
                value={candidateMode}
                onChange={(e) => setCandidateMode(e.target.value)}
                style={{ marginTop: 4 }}
              >
                {SCENARIOS.map((s) => (
                  <option key={s.value} value={s.value}>
                    {s.label}
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <>
              <label style={{ fontSize: 11, color: "var(--muted)" }}>
                Baseline QNX Binary Path
                <input
                  type="text"
                  value={baselineBinary}
                  onChange={(e) => setBaselineBinary(e.target.value)}
                  style={{ marginTop: 4 }}
                />
              </label>
              <label style={{ fontSize: 11, color: "var(--muted)" }}>
                Candidate QNX Binary Path
                <input
                  type="text"
                  value={candidateBinary}
                  onChange={(e) => setCandidateBinary(e.target.value)}
                  style={{ marginTop: 4 }}
                />
              </label>
              <label style={{ fontSize: 11, color: "var(--muted)" }}>
                CLI Arguments
                <input
                  type="text"
                  value={customArgs}
                  onChange={(e) => setCustomArgs(e.target.value)}
                  style={{ marginTop: 4 }}
                />
              </label>
            </>
          )}

          <label style={{ fontSize: 11, color: "var(--muted)" }}>
            Hard Deadline Contract (us)
            <input
              type="number"
              value={deadlineUs}
              onChange={(e) => setDeadlineUs(Number(e.target.value))}
              style={{ marginTop: 4 }}
            />
          </label>
          <label
            style={{
              display: "flex",
              alignItems: "center",
              gap: 6,
              fontSize: 11,
              color: "var(--muted)",
              cursor: "pointer",
            }}
          >
            <input
              type="checkbox"
              checked={injectInterferer}
              onChange={(e) => setInjectInterferer(e.target.checked)}
              style={{ width: "auto" }}
            />
            Inject Controlled CPU Interferer
          </label>
          <button className="btn" disabled={runningLive || !health?.connected} onClick={executeLiveRun}>
            {runningLive ? <RefreshCw size={14} /> : <Play size={14} />}
            {runningLive ? "Running on QNX 8.0..." : "Execute Live A/B Gate"}
          </button>
          {runError && <div style={{ fontSize: 11, color: "#f87171" }}>{runError}</div>}
        </div>

        <div className="section-label history"><History size={15}/> Forensic runs <span>{runs.length}</span></div>
        {runs.length > 0 && <input className="search" type="search" aria-label="Filter runs by ID or status" placeholder="Filter by run ID or status" value={query} onChange={e => setQuery(e.target.value)} />}
        {!runs.length && <div className="hint">No runs listed</div>}
        {runs.length > 0 && !visibleRuns.length && <div className="hint">No matching runs</div>}
        <div className="run-list">
          {visibleRuns.map((r) => (
            <button
              key={r.run_id} title={r.run_id} aria-current={selectedId === r.run_id}
              className={`run-item ${selectedId === r.run_id ? "active" : ""}`}
              onClick={() => setSelectedId(r.run_id)}
            >
              <div className="run-item-top">
                <span className="run-name mono">{r.run_id}</span>
                <span className={`badge ${r.status}`}>{r.status}</span>
              </div>
              <div className="run-meta mono">
                <span>P95: {r.p95_cand_us.toFixed(0)} us</span>
                <span className={r.p95_delta_pct > 15 ? "delta-bad" : ""}>
                  {r.p95_delta_pct >= 0 ? "+" : ""}
                  {r.p95_delta_pct.toFixed(1)}%
                </span>
              </div>
            </button>
          ))}
        </div>
      </aside>

      <main className="main">
        <header className="workspace">
          <div>
            <div className="eyebrow">Real-time regression</div>
            <h1>{report ? "Run analysis" : "Experiment workspace"}</h1>
            {report && <div className="mono run-id">{report.run_id}</div>}
          </div>
          {report && <nav aria-label="Report sections">
            <a href="#metrics">Metrics</a><a href="#latency">Latency</a>
            {report.critical_path_diff && <a href="#trace">Critical path</a>}<a href="#evidence">Evidence</a>
          </nav>}
        </header>
        {!report ? (
          <>
          <section className="welcome" aria-live="polite">
            <svg viewBox="0 0 800 180" aria-hidden="true">
              {Array.from({length: 26}, (_, i) => (
                <path key={i} fill="none" stroke="currentColor" strokeWidth="1.25"
                  opacity={0.25 + i / 36}
                  d={`M0 96 Q150 ${95-i} 224 94 T${305+i*3} ${87-i*2} Q${365+i*2} ${-76+i*7} 414 90 S${475+i*2} ${200-i*6} 540 95 S690 93 800 91`}/>
              ))}
            </svg>
            <h2>{loading ? "Loading forensic bundle…" : "Select a run or start an experiment"}</h2>
            <p>Compare baseline and candidate timing against your QNX 8.0 deadline contract.</p>
            {!loading && <a className="btn" href="#experiment"><Terminal size={16}/> Configure experiment</a>}
          </section>
          <div className="guide">
            <article><Layers/><h3>Compare timing</h3>Review latency percentiles, jitter and deadline misses.</article>
            <article><ScanLine/><h3>Inspect traces</h3>Follow the critical path and check kernel evidence.</article>
            <article><FileDown/><h3>Export results</h3>Download Markdown, JUnit XML or the JSON bundle.</article>
          </div>
          </>
        ) : (
          <>
            <div className={`verdict-banner ${report.status}`}>
              <div>
                <div className="verdict-title">
                  {report.status === "PASS" && <CheckCircle2 color="#22c55e" size={22} />}
                  {report.status === "FAIL" && <ShieldAlert color="#ef4444" size={22} />}
                  {report.status === "INCONCLUSIVE" && <AlertTriangle color="#f59e0b" size={22} />}
                  <span>Release Gate: {report.status}</span>
                  <span className={`badge ${report.status}`}>EXIT {report.exit_code}</span>
                </div>
                <ul className="verdict-reasons">
                  {report.reasons.map((r, i) => (
                    <li key={i}>{r}</li>
                  ))}
                </ul>
              </div>
              <div className="actions-row">
                <a
                  className="btn btn-ghost"
                  href={`/api/runs/${encodeURIComponent(report.run_id)}/artifact/report.md`}
                >
                  <Download size={13} /> Markdown
                </a>
                <a
                  className="btn btn-ghost"
                  href={`/api/runs/${encodeURIComponent(report.run_id)}/artifact/junit.xml`}
                >
                  <Download size={13} /> JUnit XML
                </a>
                <a
                  className="btn btn-ghost"
                  href={`/api/runs/${encodeURIComponent(report.run_id)}/artifact/report.json`}
                >
                  <Download size={13} /> JSON Bundle
                </a>
              </div>
            </div>

            <div className="env-strip mono">
              <span>
                <Cpu size={12} style={{ verticalAlign: "middle", marginRight: 4 }} />
                <strong>{report.environment.target_uname}</strong>
              </span>
              <span>
                Clock: <strong>{(report.environment.cycles_per_sec / 1e9).toFixed(3)} GHz</strong>
              </span>
              <span>
                Trace Events:{" "}
                <strong>{report.candidate_trace?.total_events.toLocaleString() ?? 0}</strong>
              </span>
              <span>
                Trace Overhead:{" "}
                <strong>
                  {report.trace_overhead_pct !== null ? `${report.trace_overhead_pct.toFixed(2)}%` : "N/A"}
                </strong>
              </span>
              <span>
                Functional Failures:{" "}
                <strong>{report.comparison.candidate.functional_failures}</strong>
              </span>
            </div>

            <div className="kpi-grid" id="metrics">
              <div className="kpi-card">
                <div className="kpi-label">P95 Latency (Cand vs Base)</div>
                <div className="kpi-val mono">{report.comparison.candidate.p95_us.toFixed(1)} us</div>
                <div
                  className={`kpi-sub mono ${
                    report.comparison.p95_delta_pct > 15 ? "delta-bad" : "delta-good"
                  }`}
                >
                  Base {report.comparison.baseline.p95_us.toFixed(1)} us (
                  {report.comparison.p95_delta_us >= 0 ? "+" : ""}
                  {report.comparison.p95_delta_us.toFixed(1)} us /{" "}
                  {report.comparison.p95_delta_pct >= 0 ? "+" : ""}
                  {report.comparison.p95_delta_pct.toFixed(1)}%)
                </div>
              </div>

              <div className="kpi-card">
                <div className="kpi-label">P99 Latency & 95% CI</div>
                <div className="kpi-val mono">{report.comparison.candidate.p99_us.toFixed(1)} us</div>
                <div className="kpi-sub mono">
                  CI [{report.comparison.p99_ci_low_us.toFixed(0)},{" "}
                  {report.comparison.p99_ci_high_us.toFixed(0)}] us | p=
                  {report.comparison.p_value.toExponential(2)}
                </div>
              </div>

              <div className="kpi-card">
                <div className="kpi-label">Deadline Misses (&gt;{report.contract.deadline_us} us)</div>
                <div
                  className={`kpi-val mono ${
                    report.comparison.candidate.deadline_misses > 0 ? "delta-bad" : "delta-good"
                  }`}
                >
                  {report.comparison.candidate.deadline_misses} / {report.comparison.candidate.count}
                </div>
                <div className="kpi-sub mono">
                  Baseline: {report.comparison.baseline.deadline_misses} | Max:{" "}
                  {report.comparison.candidate.max_us.toFixed(1)} us
                </div>
              </div>

              <div className="kpi-card">
                <div className="kpi-label">Tail Jitter (P99 - P50)</div>
                <div className="kpi-val mono">{report.comparison.candidate.jitter_us.toFixed(1)} us</div>
                <div className="kpi-sub mono">
                  Base: {report.comparison.baseline.jitter_us.toFixed(1)} us | Base CV:{" "}
                  {report.comparison.baseline.cv.toFixed(3)}
                </div>
              </div>
            </div>

            <div className="charts-grid" id="latency">
              <div className="panel">
                <div className="panel-header">
                  <div className="panel-title">
                    <Activity size={14} style={{ verticalAlign: "middle", marginRight: 6 }} />
                    Per-Job Execution Latency — Native QNX ClockCycles()
                  </div>
                  <span className="mono" style={{ fontSize: 11, color: "var(--muted)" }}>
                    Deadline: {report.contract.deadline_us} us
                  </span>
                </div>
                {timelineData.length === 0 ? (
                  <div className="hint">No per-job samples in this bundle.</div>
                ) : (
                <ResponsiveContainer width="100%" height={270}>
                  <LineChart data={timelineData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1f2b3e" />
                    <XAxis dataKey="job" stroke="#8a9bb5" fontSize={11} />
                    <YAxis stroke="#8a9bb5" fontSize={11} unit=" us" />
                    <Tooltip
                      contentStyle={{ background: "#0f1520", border: "1px solid #1f2b3e", fontSize: 12 }}
                    />
                    <Legend />
                    <ReferenceLine
                      y={report.contract.deadline_us}
                      stroke="#ef4444"
                      strokeDasharray="5 5"
                      label={{ value: "Deadline", fill: "#ef4444", fontSize: 11 }}
                    />
                    <Line
                      type="monotone"
                      dataKey="baseline"
                      name="Baseline"
                      stroke="#58dec8"
                      dot={false}
                      strokeWidth={2}
                    />
                    <Line
                      type="monotone"
                      dataKey="candidate"
                      name="Candidate"
                      stroke="#ffad66"
                      dot={false}
                      strokeWidth={2}
                    />
                  </LineChart>
                </ResponsiveContainer>
                )}
              </div>

              <div className="panel">
                <div className="panel-header">
                  <div className="panel-title">Execution Phase Breakdown (Mean us)</div>
                </div>
                {timelineData.length === 0 ? (
                  <div className="hint">No per-job samples in this bundle.</div>
                ) : (
                <ResponsiveContainer width="100%" height={270}>
                  <BarChart data={phaseData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1f2b3e" />
                    <XAxis dataKey="phase" stroke="#8a9bb5" fontSize={11} />
                    <YAxis stroke="#8a9bb5" fontSize={11} unit=" us" />
                    <Tooltip
                      contentStyle={{ background: "#0f1520", border: "1px solid #1f2b3e", fontSize: 12 }}
                    />
                    <Legend />
                    <Bar dataKey="baseline" name="Baseline" fill="#58dec8" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="candidate" name="Candidate" fill="#ffad66" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
                )}
              </div>
            </div>

            <div id="trace"><CriticalPathTimeline
              diff={report.critical_path_diff}
              deadlineUs={report.contract.deadline_us}
            /></div>

            <div className="panel" id="evidence">
              <div className="panel-header">
                <div className="panel-title">
                  Deterministic Causal Attribution & QNX 8.0 Kernel Trace Evidence
                </div>
                <span className="mono" style={{ fontSize: 11, color: "var(--muted)" }}>
                  Zero-LLM Rule Engine | tracelogger -w + traceprinter
                </span>
              </div>

              {report.findings.length === 0 ? (
                <div style={{ color: "#4ade80", fontSize: 13 }}>
                  No real-time timing regressions or contract violations detected across all 6 failure categories.
                </div>
              ) : (
                report.findings.map((f, idx) => (
                  <div className="finding-card" key={idx}>
                    <div className="finding-head">
                      <span className="finding-cat">
                        [{f.category}] — {f.severity}
                      </span>
                      <span className="mono" style={{ fontSize: 12, color: "var(--muted)" }}>
                        Confidence: {(f.confidence * 100).toFixed(0)}%
                      </span>
                    </div>
                    <div style={{ fontSize: 13, marginBottom: 4 }}>{f.summary}</div>
                    <div className="mono" style={{ fontSize: 12, color: "var(--muted)", marginBottom: 6 }}>
                      {f.delta_description}
                    </div>
                    <div style={{ fontSize: 12, color: "#93c5fd" }}>
                      <strong>Action:</strong> {f.recommendation}
                    </div>

                    {f.trace_evidence.length > 0 && (
                      <table className="evidence-table mono">
                        <thead>
                          <tr>
                            <th>t (us)</th>
                            <th>CPU</th>
                            <th>Event</th>
                            <th>PID:TID</th>
                            <th>Kernel Trace Evidence</th>
                          </tr>
                        </thead>
                        <tbody>
                          {f.trace_evidence.map((ev, eIdx) => (
                            <tr key={eIdx}>
                              <td>{ev.timestamp_us.toFixed(1)}</td>
                              <td>CPU:{String(ev.cpu).padStart(2, "0")}</td>
                              <td>{ev.event_name}</td>
                              <td>
                                {ev.pid ?? "-"}:{ev.tid ?? "-"}
                              </td>
                              <td>{ev.detail}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </div>
                ))
              )}
            </div>
          </>
        )}
      </main>
    </div>
  );
}
