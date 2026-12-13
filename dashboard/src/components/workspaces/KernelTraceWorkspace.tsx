import React, { useState } from "react";
import { ChevronDown, ChevronRight, Download, ShieldCheck } from "lucide-react";
import { CriticalPathTimeline, type SelectedTimelineSegment } from "../CriticalPathTimeline";
import type { GateReport } from "../../types";

interface Props {
  report: GateReport | null;
  highlightState: string | null;
  onHighlightStateChange: (state: string | null) => void;
  selectedSeg: SelectedTimelineSegment | null;
  onSelectSegChange: (sel: SelectedTimelineSegment | null) => void;
}

export function KernelTraceWorkspace({
  report,
  highlightState,
  onHighlightStateChange,
  selectedSeg,
  onSelectSegChange,
}: Props) {
  const [drawerOpen, setDrawerOpen] = useState(true);

  if (!report) {
    return (
      <div className="panel">
        <h1 className="page-title">Kernel Trace Timeline &amp; Forensic Evidence</h1>
        <p className="page-subtitle">
          Select a forensic run to inspect representative-job critical paths, partition accounting, and trace integrity.
        </p>
      </div>
    );
  }

  const candTrace = report.candidate_trace;
  const candGraph = report.causal_graph_diff?.candidate ?? null;
  const maxOverhead = report.contract.max_trace_overhead_pct ?? 25.0;
  const overheadOk =
    report.trace_overhead_pct === null || report.trace_overhead_pct <= maxOverhead;

  const downloadClientJsonSlice = () => {
    const payload = {
      run_id: report.run_id,
      status: report.status,
      critical_path_diff: report.critical_path_diff ?? null,
      causal_graph_diff: report.causal_graph_diff ?? null,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${report.run_id}-trace-slice.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <div className="page-head">
        <div>
          <h1 className="page-title">Kernel Trace Timeline &amp; Forensic Evidence</h1>
          <p className="page-subtitle">
            Aligned Baseline vs. Candidate representative-job timelines ({report.run_id}) · Mutually exclusive kernel states.
          </p>
        </div>

        <span
          className={`gate-pill ${
            report.critical_path_diff?.status === "RECONSTRUCTED"
              ? "PASS"
              : report.critical_path_diff
              ? "INCONCLUSIVE"
              : "NEUTRAL"
          } mono`}
        >
          {report.critical_path_diff?.status ?? "UNAVAILABLE"}
        </span>
      </div>

      {/* Interactive Critical Path Timeline */}
      <CriticalPathTimeline
        diff={report.critical_path_diff}
        deadlineUs={report.contract.deadline_us}
        highlightState={highlightState}
        onHighlightStateChange={onHighlightStateChange}
        selectedSeg={selectedSeg}
        onSelectSegChange={onSelectSegChange}
      />

      {/* Collapsible Phase B Integrity & Supported Report Downloads */}
      <section className="panel" aria-label="Forensic evidence drawer">
        <div
          className="panel-head"
          style={{
            marginBottom: drawerOpen ? 12 : 0,
            borderBottom: drawerOpen ? undefined : "none",
            paddingBottom: drawerOpen ? 10 : 0,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <ShieldCheck size={16} className={candTrace?.integrity_ok ? "text-pass" : "text-inconclusive"} />
            <h2 className="section-title">Phase B Integrity &amp; Supported Report Downloads</h2>
            <span className={`gate-pill ${overheadOk ? "PASS" : "INCONCLUSIVE"} mono`}>
              OVERHEAD {report.trace_overhead_pct !== null ? `${report.trace_overhead_pct.toFixed(2)}%` : "N/A"} (
              {overheadOk ? "VALID" : "EXCEEDS CEILING"})
            </span>
          </div>
          <button
            type="button"
            className="btn-outline btn-sm"
            aria-expanded={drawerOpen}
            onClick={() => setDrawerOpen((v) => !v)}
          >
            {drawerOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
            <span>{drawerOpen ? "Collapse" : "Expand"}</span>
          </button>
        </div>

        {drawerOpen && (
          <div className="grid-3">
            <div className="panel-recessed mono" style={{ fontSize: 11, display: "flex", flexDirection: "column", gap: 5 }}>
              <span className="kicker">tracelogger Integrity</span>
              <div style={{ display: "flex", justifyContent: "space-between" }}>
                <span className="text-muted">Integrity Status</span>
                <span className={candTrace?.integrity_ok ? "text-pass" : "text-fail"}>
                  {candTrace ? (candTrace.integrity_ok ? "OK" : "WARNINGS") : "Unavailable"}
                </span>
              </div>
              <div style={{ display: "flex", justifyContent: "space-between" }}>
                <span className="text-muted">User Job Markers</span>
                <span>
                  {candTrace ? `${candTrace.usr_job_starts} starts / ${candTrace.usr_job_ends} ends` : "Unavailable"}
                </span>
              </div>
              <div style={{ display: "flex", justifyContent: "space-between" }}>
                <span className="text-muted">Preemptions / PI</span>
                <span>
                  {candTrace ? `${candTrace.preemption_count} preempt / ${candTrace.priority_inversion_events} PI` : "Unavailable"}
                </span>
              </div>
              {candTrace && candTrace.integrity_warnings.length > 0 && (
                <div className="text-fail">{candTrace.integrity_warnings.join("; ")}</div>
              )}
            </div>

            <div className="panel-recessed mono" style={{ fontSize: 11, display: "flex", flexDirection: "column", gap: 5 }}>
              <span className="kicker">Kernel &amp; Overhead Counters</span>
              <div style={{ display: "flex", justifyContent: "space-between" }}>
                <span className="text-muted">Measured Overhead</span>
                <span>{report.trace_overhead_pct !== null ? `${report.trace_overhead_pct.toFixed(2)}%` : "Unavailable"}</span>
              </div>
              <div style={{ display: "flex", justifyContent: "space-between" }}>
                <span className="text-muted">Events Parsed</span>
                <span>{candTrace ? candTrace.total_events.toLocaleString() : "Unavailable"}</span>
              </div>
              <div style={{ display: "flex", justifyContent: "space-between" }}>
                <span className="text-muted">Interrupt / IST / Mem</span>
                <span>
                  {candGraph
                    ? `${candGraph.interrupt_events} IRQ · ${candGraph.interrupt_ist_events ?? 0} IST · ${candGraph.memory_ker_calls} mem`
                    : "Unavailable"}
                </span>
              </div>
            </div>

            <div className="panel-recessed" style={{ display: "flex", flexDirection: "column", justifyContent: "space-between", gap: 8 }}>
              <span className="kicker">Supported Report Downloads</span>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                <a className="btn-outline btn-sm mono" href={`/api/runs/${encodeURIComponent(report.run_id)}/artifact/report.json`}>
                  <Download size={11} /> report.json
                </a>
                <a className="btn-outline btn-sm mono" href={`/api/runs/${encodeURIComponent(report.run_id)}/artifact/report.md`}>
                  <Download size={11} /> report.md
                </a>
                <a className="btn-outline btn-sm mono" href={`/api/runs/${encodeURIComponent(report.run_id)}/artifact/junit.xml`}>
                  <Download size={11} /> junit.xml
                </a>
                <button type="button" className="btn-outline btn-sm mono" onClick={downloadClientJsonSlice}>
                  <Download size={11} /> trace-slice.json
                </button>
              </div>
              <span className="mono text-muted" style={{ fontSize: 10 }}>
                Raw .kev &amp; traceprinter .txt files remain on local target host (`runs/{report.run_id}/`) and are not exposed via HTTP.
              </span>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
