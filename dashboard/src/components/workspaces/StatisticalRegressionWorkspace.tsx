import React, { useMemo, useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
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
import {
  STITCH_PALETTE,
  computeLatencyHistogram,
  computeTailSpikeWindows,
  formatPct,
  formatUs,
} from "../../lib/workstationLogic";
import type { GateReport, SamplePoint } from "../../types";

interface Props {
  report: GateReport | null;
  samples: {
    baseline: SamplePoint[];
    candidate: SamplePoint[];
  };
}

export function StatisticalRegressionWorkspace({ report, samples }: Props) {
  const [vizMode, setVizMode] = useState<"histogram" | "sequence" | "phases">("histogram");
  const [fullStatsOpen, setFullStatsOpen] = useState(false);

  const histogramData = useMemo(
    () => computeLatencyHistogram(samples.baseline, samples.candidate, 14),
    [samples]
  );

  const sequenceData = useMemo(() => {
    const base = samples.baseline || [];
    const cand = samples.candidate || [];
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
  }, [samples]);

  const phaseData = useMemo(() => {
    const avg = (arr: number[]) =>
      arr.length ? Number((arr.reduce((a, b) => a + b, 0) / arr.length).toFixed(1)) : 0;
    const base = samples.baseline || [];
    const cand = samples.candidate || [];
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
  }, [samples]);

  const tailRows = useMemo(() => {
    if (!report) return [];
    return computeTailSpikeWindows(
      samples.baseline,
      samples.candidate,
      report.contract.deadline_us,
      report.findings,
      6
    );
  }, [report, samples]);

  if (!report) {
    return (
      <div className="panel">
        <h1 className="page-title">Statistical Regression &amp; Latency Distribution</h1>
        <p className="page-subtitle">Select a forensic run to inspect Phase A ClockCycles() distributions.</p>
      </div>
    );
  }

  const base = report.comparison.baseline;
  const cand = report.comparison.candidate;
  const hasSamples = samples.baseline.length > 0 || samples.candidate.length > 0;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <div className="page-head">
        <div>
          <h1 className="page-title">Statistical Regression &amp; Latency Distribution</h1>
          <p className="page-subtitle">
            Phase A ClockCycles() non-parametric comparison · {report.run_id} (N={base.count} vs N={cand.count}).
          </p>
        </div>
        <span className={`gate-pill ${report.status} mono`}>
          {report.status} [{report.exit_code}] · {report.comparison.statistically_significant ? "STATISTICALLY SIGNIFICANT" : "NON-SIGNIFICANT"}
        </span>
      </div>

      {!hasSamples && (
        <div className="state-banner INCONCLUSIVE" role="status">
          <span className="mono" style={{ fontSize: 11 }}>
            MISSING SAMPLES: samples.json is empty or unavailable for {report.run_id}. Summary statistics below come from report.json; per-job sequence charts are unavailable.
          </span>
        </div>
      )}

      {/* 6-Card Percentile & Non-Parametric Stats Strip */}
      <section className="kpi-grid-6" aria-label="Statistical percentiles">
        <article className="panel-tight">
          <div className="kicker">P50 Median</div>
          <div className={`kpi-val-lg mono ${cand.median_us > report.contract.deadline_us ? "text-fail" : ""}`} style={{ margin: "4px 0" }}>
            {formatUs(cand.median_us)}
          </div>
          <div className="mono text-muted" style={{ fontSize: 11 }}>
            base {formatUs(base.median_us)} ({formatPct(report.comparison.median_delta_pct)})
          </div>
        </article>

        <article className="panel-tight">
          <div className="kicker">P95 Tail</div>
          <div className={`kpi-val-lg mono ${cand.p95_us > report.contract.max_p95_us ? "text-fail" : "text-pass"}`} style={{ margin: "4px 0" }}>
            {formatUs(cand.p95_us)}
          </div>
          <div className="mono text-muted" style={{ fontSize: 11 }}>
            base {formatUs(base.p95_us)} · CI [{report.comparison.p95_ci_low_us.toFixed(0)}, {report.comparison.p95_ci_high_us.toFixed(0)}]
          </div>
        </article>

        <article className="panel-tight">
          <div className="kicker">P99 Tail</div>
          <div className={`kpi-val-lg mono ${cand.p99_us > report.contract.max_p99_us ? "text-fail" : "text-pass"}`} style={{ margin: "4px 0" }}>
            {formatUs(cand.p99_us)}
          </div>
          <div className="mono text-muted" style={{ fontSize: 11 }}>
            base {formatUs(base.p99_us)} · CI [{report.comparison.p99_ci_low_us.toFixed(0)}, {report.comparison.p99_ci_high_us.toFixed(0)}]
          </div>
        </article>

        <article className="panel-tight">
          <div className="kicker">Max / Jitter / IQR</div>
          <div className="kpi-val-lg mono" style={{ margin: "4px 0" }}>
            {formatUs(cand.max_us)}
          </div>
          <div className="mono text-muted" style={{ fontSize: 11 }}>
            Jitter {formatUs(cand.jitter_us)} · IQR {formatUs(cand.iqr_us)}
          </div>
        </article>

        <article className="panel-tight">
          <div className="kicker">Misses &amp; Functional</div>
          <div className={`kpi-val-lg mono ${cand.deadline_misses > 0 ? "text-fail" : "text-pass"}`} style={{ margin: "4px 0" }}>
            {cand.deadline_misses} / {cand.count}
          </div>
          <div className="mono text-pass" style={{ fontSize: 11 }}>
            base {base.deadline_misses}/{base.count} · func err {cand.functional_failures}
          </div>
        </article>

        <article className="panel-tight">
          <div className="kicker">Mann-Whitney U</div>
          <div className="kpi-val-lg mono" style={{ margin: "4px 0" }}>
            p={report.comparison.p_value.toExponential(2)}
          </div>
          <div className="mono text-muted" style={{ fontSize: 11 }}>
            U={report.comparison.mann_whitney_u.toFixed(0)} · CV {cand.cv.toFixed(3)}
          </div>
        </article>
      </section>

      {/* Visualization Panel with Compact Switcher */}
      <section className="panel" aria-label="Latency visualization">
        <div className="panel-head">
          <div className="tab-group" role="tablist" aria-label="Visualization mode">
            <button
              type="button"
              role="tab"
              aria-selected={vizMode === "histogram"}
              className={`tab-btn ${vizMode === "histogram" ? "active" : ""}`}
              onClick={() => setVizMode("histogram")}
            >
              Latency Distribution
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={vizMode === "sequence"}
              className={`tab-btn ${vizMode === "sequence" ? "active" : ""}`}
              onClick={() => setVizMode("sequence")}
            >
              Per-Job Execution Sequence
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={vizMode === "phases"}
              className={`tab-btn ${vizMode === "phases" ? "active" : ""}`}
              onClick={() => setVizMode("phases")}
            >
              Execution Phase Breakdown
            </button>
          </div>

          <div className="mono" style={{ display: "flex", flexWrap: "wrap", gap: 14, fontSize: 11 }}>
            <span className="text-ready">
              Baseline (N={base.count} · CV {(base.cv * 100).toFixed(1)}%)
            </span>
            <span className="text-fail">
              Candidate (N={cand.count} · CV {(cand.cv * 100).toFixed(1)}%)
            </span>
            <span className="text-inconclusive">
              Deadline ({formatUs(report.contract.deadline_us)})
            </span>
          </div>
        </div>

        {!hasSamples ? (
          <div className="panel-recessed mono text-muted" style={{ padding: 20, textAlign: "center" }}>
            Per-job sample arrays are unavailable for this run.
          </div>
        ) : vizMode === "histogram" ? (
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={histogramData}>
              <CartesianGrid stroke={STITCH_PALETTE.grid} strokeDasharray="3 3" />
              <XAxis dataKey="label" stroke={STITCH_PALETTE.muted} fontSize={11} unit=" µs" />
              <YAxis stroke={STITCH_PALETTE.muted} fontSize={11} />
              <Tooltip
                contentStyle={{
                  background: STITCH_PALETTE.panel,
                  border: `1px solid ${STITCH_PALETTE.grid}`,
                  fontSize: 12,
                }}
              />
              <Legend />
              <Bar dataKey="baseline" name="Baseline Jobs" fill={STITCH_PALETTE.ready} radius={[2, 2, 0, 0]} isAnimationActive={false} />
              <Bar dataKey="candidate" name="Candidate Jobs" fill={STITCH_PALETTE.fail} radius={[2, 2, 0, 0]} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        ) : vizMode === "sequence" ? (
          <ResponsiveContainer width="100%" height={260}>
            <LineChart data={sequenceData}>
              <CartesianGrid stroke={STITCH_PALETTE.grid} strokeDasharray="3 3" />
              <XAxis dataKey="job" stroke={STITCH_PALETTE.muted} fontSize={11} />
              <YAxis stroke={STITCH_PALETTE.muted} fontSize={11} unit=" µs" />
              <Tooltip
                contentStyle={{
                  background: STITCH_PALETTE.panel,
                  border: `1px solid ${STITCH_PALETTE.grid}`,
                  fontSize: 12,
                }}
              />
              <Legend />
              <ReferenceLine
                y={report.contract.deadline_us}
                stroke={STITCH_PALETTE.inconclusive}
                strokeDasharray="5 5"
                label={{ value: "Deadline", fill: STITCH_PALETTE.inconclusive, fontSize: 11 }}
              />
              <Line type="monotone" dataKey="baseline" name="Baseline (µs)" stroke={STITCH_PALETTE.ready} dot={false} strokeWidth={2} isAnimationActive={false} />
              <Line type="monotone" dataKey="candidate" name="Candidate (µs)" stroke={STITCH_PALETTE.fail} dot={false} strokeWidth={2} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        ) : (
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={phaseData}>
              <CartesianGrid stroke={STITCH_PALETTE.grid} strokeDasharray="3 3" />
              <XAxis dataKey="phase" stroke={STITCH_PALETTE.muted} fontSize={11} />
              <YAxis stroke={STITCH_PALETTE.muted} fontSize={11} unit=" µs" />
              <Tooltip
                contentStyle={{
                  background: STITCH_PALETTE.panel,
                  border: `1px solid ${STITCH_PALETTE.grid}`,
                  fontSize: 12,
                }}
              />
              <Legend />
              <Bar dataKey="baseline" name="Baseline (Mean µs)" fill={STITCH_PALETTE.ready} radius={[2, 2, 0, 0]} isAnimationActive={false} />
              <Bar dataKey="candidate" name="Candidate (Mean µs)" fill={STITCH_PALETTE.fail} radius={[2, 2, 0, 0]} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        )}
      </section>

      {/* Expandable Full Distribution Metrics */}
      <section className="panel" aria-label="Full distribution metrics">
        <div className="panel-head" style={{ marginBottom: fullStatsOpen ? 10 : 0, borderBottom: fullStatsOpen ? undefined : "none", paddingBottom: fullStatsOpen ? 8 : 0 }}>
          <h2 className="section-title">Detailed Backend Distribution Metrics</h2>
          <button
            type="button"
            className="btn-outline btn-sm"
            aria-expanded={fullStatsOpen}
            onClick={() => setFullStatsOpen((v) => !v)}
          >
            {fullStatsOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
            <span>{fullStatsOpen ? "Hide Extended Metrics" : "Show All Backend Metrics"}</span>
          </button>
        </div>

        {fullStatsOpen && (
          <div className="table-wrap">
            <table className="ws-table mono">
              <thead>
                <tr>
                  <th>Metric</th>
                  <th className="num">Baseline</th>
                  <th className="num">Candidate</th>
                </tr>
              </thead>
              <tbody>
                <tr><td>Min / Mean / Max</td><td className="num">{base.min_us.toFixed(1)} / {base.mean_us.toFixed(1)} / {base.max_us.toFixed(1)} µs</td><td className="num">{cand.min_us.toFixed(1)} / {cand.mean_us.toFixed(1)} / {cand.max_us.toFixed(1)} µs</td></tr>
                <tr><td>Std Dev / IQR / CV</td><td className="num">{base.std_us.toFixed(1)} / {base.iqr_us.toFixed(1)} / {base.cv.toFixed(4)}</td><td className="num">{cand.std_us.toFixed(1)} / {cand.iqr_us.toFixed(1)} / {cand.cv.toFixed(4)}</td></tr>
                <tr><td>Tail Outlier Count</td><td className="num">{base.tail_outlier_count ?? "Unavailable"}</td><td className="num">{cand.tail_outlier_count ?? "Unavailable"}</td></tr>
                <tr><td>Release Jitter P95</td><td className="num">{formatUs(base.release_jitter_p95_us)}</td><td className="num">{formatUs(cand.release_jitter_p95_us)}</td></tr>
                <tr><td>Soak Slope / Early-vs-Late</td><td className="num">{base.soak_slope_us_per_job !== undefined ? `${base.soak_slope_us_per_job.toFixed(3)} µs/job` : "Unavailable"}</td><td className="num">{cand.soak_slope_us_per_job !== undefined ? `${cand.soak_slope_us_per_job.toFixed(3)} µs/job` : "Unavailable"}</td></tr>
                <tr><td>Throughput (jobs/s)</td><td className="num">{base.throughput_jps !== undefined ? base.throughput_jps.toFixed(1) : "Unavailable"}</td><td className="num">{cand.throughput_jps !== undefined ? cand.throughput_jps.toFixed(1) : "Unavailable"}</td></tr>
                <tr><td>Phase P95 Deltas (Mutex / IPC / Compute)</td><td className="num">—</td><td className="num">{report.comparison.mutex_wait_p95_delta_us.toFixed(1)} / {report.comparison.ipc_p95_delta_us.toFixed(1)} / {report.comparison.compute_p95_delta_us.toFixed(1)} µs</td></tr>
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Top Tail-Spike Windows Table */}
      <section className="panel" aria-label="Phase A tail spike samples">
        <div className="panel-head">
          <h2 className="section-title">Top Tail-Spike Windows (Phase A ClockCycles())</h2>
          <span className="mono text-muted" style={{ fontSize: 11 }}>
            Measured per-job ClockCycles() windows ordered by candidate latency
          </span>
        </div>
        <div className="table-wrap">
          <table className="ws-table mono">
            <thead>
              <tr>
                <th>Job ID</th>
                <th className="num">Baseline (<span style={{ textTransform: "none" }}>µs</span>)</th>
                <th className="num">Candidate (<span style={{ textTransform: "none" }}>µs</span>)</th>
                <th className="num">Delta</th>
                <th>Phase Attribution</th>
                <th className="num">Contract</th>
              </tr>
            </thead>
            <tbody>
              {tailRows.length === 0 ? (
                <tr>
                  <td colSpan={6} className="text-muted" style={{ textAlign: "center", padding: 14 }}>
                    No Phase A sample windows available.
                  </td>
                </tr>
              ) : (
                tailRows.map((row) => (
                  <tr key={row.jobId}>
                    <td>job_{String(row.jobId).padStart(3, "0")}</td>
                    <td className="num text-muted">{formatUs(row.baselineUs)}</td>
                    <td className={`num ${row.deadlineMissed ? "text-fail" : "text-pass"}`}>
                      {formatUs(row.candidateUs)}
                    </td>
                    <td className={`num ${row.deltaUs !== null && row.deltaUs > 50 ? "text-fail" : ""}`}>
                      {row.deltaUs !== null ? `${row.deltaUs >= 0 ? "+" : ""}${row.deltaUs.toFixed(1)} µs` : "Unavailable"}
                    </td>
                    <td style={{ fontSize: 11 }}>{row.phaseNote}</td>
                    <td className="num">
                      <span className={`gate-pill ${row.deadlineMissed ? "FAIL" : "PASS"}`}>
                        {row.deadlineMissed ? "DEADLINE_MISS" : "WITHIN_DEADLINE"}
                      </span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
