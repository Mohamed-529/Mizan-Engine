import React, { useEffect, useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, Layers, ZoomIn, ZoomOut } from "lucide-react";
import type { CriticalPathDiff, CriticalPathSegment, ReconstructedJob } from "../types";

const STATE_COLORS: Record<string, { bg: string; label: string }> = {
  ON_CPU: { bg: "#38bdf8", label: "ON_CPU (Running)" },
  READY: { bg: "#f59e0b", label: "READY (Preempted / Queue)" },
  MUTEX_WAIT: { bg: "#ef4444", label: "MUTEX_WAIT (Lock / PI)" },
  IPC_WAIT: { bg: "#a855f7", label: "IPC_WAIT (MsgSend/Reply)" },
  SLEEP_WAIT: { bg: "#64748b", label: "SLEEP_WAIT" },
  OTHER_BLOCKED: { bg: "#475569", label: "OTHER_BLOCKED" },
};

interface Props {
  diff: CriticalPathDiff | null | undefined;
  deadlineUs: number;
}

export function CriticalPathTimeline({ diff, deadlineUs }: Props) {
  const [zoom, setZoom] = useState(1);
  const [selectedSeg, setSelectedSeg] = useState<{
    track: "Baseline" | "Candidate";
    seg: CriticalPathSegment;
  } | null>(null);
  const [highlightState, setHighlightState] = useState<string | null>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setSelectedSeg(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const maxSpanUs = useMemo(() => {
    if (!diff) return deadlineUs;
    const bDur = diff.baseline_representative_job?.duration_us ?? 0;
    const cDur = diff.candidate_representative_job?.duration_us ?? 0;
    return Math.max(deadlineUs * 1.05, bDur * 1.05, cDur * 1.05, 500);
  }, [diff, deadlineUs]);

  if (!diff) {
    return null;
  }

  if (diff.status !== "RECONSTRUCTED") {
    return (
      <div className="panel">
        <div className="panel-header">
          <div className="panel-title">
            <Layers size={14} style={{ verticalAlign: "middle", marginRight: 6 }} />
            Per-Job Critical-Path Causal Segment Diff
          </div>
          <span className="badge INCONCLUSIVE">INCONCLUSIVE</span>
        </div>
        <div style={{ fontSize: 13, color: "#fbbf24", display: "flex", alignItems: "center", gap: 8 }}>
          <AlertTriangle size={16} />
          <span>{diff.reason}</span>
        </div>
      </div>
    );
  }

  const renderTrack = (label: "Baseline" | "Candidate", job: ReconstructedJob | null) => {
    if (!job) return null;
    const deadlinePct = Math.min(100, (deadlineUs / maxSpanUs) * 100);
    return (
      <div style={{ marginBottom: 14 }}>
        <div
          className="mono"
          style={{
            display: "flex",
            justifyContent: "space-between",
            fontSize: 11,
            color: "var(--muted)",
            marginBottom: 4,
          }}
        >
          <span>
            <strong style={{ color: "var(--text)" }}>{label}</strong> — P95 Job #{job.job_id} (pid={job.pid},
            tid={job.tid}, migrations={job.cpu_migrations}, PI={job.priority_inversions})
          </span>
          <span>
            Total: <strong style={{ color: "var(--text)" }}>{job.duration_us.toFixed(1)} us</strong> | Accounting
            error: {job.accounting_error_us.toFixed(2)} us
          </span>
        </div>
        <div
          style={{
            overflowX: "auto",
            background: "#06090f",
            border: "1px solid var(--border)",
            borderRadius: 6,
            padding: "8px 6px",
          }}
        >
          <div style={{ position: "relative", height: 34, width: `${zoom * 100}%`, minWidth: "100%" }}>
            {/* Deadline vertical marker */}
            <div
              title={`Hard Deadline: ${deadlineUs} us`}
              style={{
                position: "absolute",
                left: `${deadlinePct}%`,
                top: -4,
                bottom: -4,
                width: 2,
                background: "#ef4444",
                zIndex: 4,
                pointerEvents: "none",
              }}
            />
            {job.segments.map((seg, idx) => {
              const leftPct = (seg.start_us / maxSpanUs) * 100;
              const widthPct = Math.max(0.35, (seg.duration_us / maxSpanUs) * 100);
              const color = STATE_COLORS[seg.state]?.bg ?? "#475569";
              const isSelected =
                selectedSeg?.track === label &&
                selectedSeg.seg.trace_start_us === seg.trace_start_us &&
                selectedSeg.seg.state === seg.state;
              const dimmed = highlightState !== null && highlightState !== seg.state;
              return (
                <button
                  key={idx}
                  onClick={() => setSelectedSeg({ track: label, seg })}
                  title={`${seg.state} | ${seg.duration_us.toFixed(1)} us | CPU:${seg.cpu} | ${seg.qnx_event}`}
                  style={{
                    position: "absolute",
                    left: `${leftPct}%`,
                    width: `${widthPct}%`,
                    top: 2,
                    height: 30,
                    background: color,
                    opacity: dimmed ? 0.22 : 0.92,
                    border: isSelected
                      ? "2px solid #ffffff"
                      : seg.priority_inversion
                      ? "2px solid #fde047"
                      : "1px solid rgba(0,0,0,0.45)",
                    borderRadius: 3,
                    cursor: "pointer",
                    padding: 0,
                    overflow: "hidden",
                    color: "#04101b",
                    fontSize: 10,
                    fontWeight: 700,
                    fontFamily: "var(--mono)",
                  }}
                >
                  {widthPct > 6 ? `${seg.state} ${seg.duration_us.toFixed(0)}us` : ""}
                </button>
              );
            })}
          </div>
        </div>
      </div>
    );
  };

  return (
    <div className="panel">
      <div className="panel-header">
        <div>
          <div className="panel-title">
            <Layers size={14} style={{ verticalAlign: "middle", marginRight: 6 }} />
            Interactive Baseline vs. Candidate Critical-Path Timeline (Zero Double-Counting)
          </div>
          <div className="mono" style={{ fontSize: 11, color: "var(--muted)", marginTop: 2 }}>
            {diff.reason} | Partition invariant:{" "}
            {diff.double_count_check_passed ? (
              <span style={{ color: "#4ade80" }}>
                <CheckCircle2 size={11} style={{ verticalAlign: "middle" }} /> VERIFIED
              </span>
            ) : (
              <span style={{ color: "#f87171" }}>CHECK WARNING</span>
            )}
          </div>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <button
            className="btn btn-ghost"
            style={{ padding: "4px 8px" }}
            onClick={() => setZoom((z) => Math.max(1, Number((z - 0.5).toFixed(1))))}
          >
            <ZoomOut size={13} />
          </button>
          <span className="mono" style={{ fontSize: 11, minWidth: 38, textAlign: "center" }}>
            {zoom.toFixed(1)}x
          </span>
          <button
            className="btn btn-ghost"
            style={{ padding: "4px 8px" }}
            onClick={() => setZoom((z) => Math.min(5, Number((z + 0.5).toFixed(1))))}
          >
            <ZoomIn size={13} />
          </button>
        </div>
      </div>

      {/* State Legend (clickable filter) */}
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 12 }}>
        {Object.entries(STATE_COLORS).map(([state, meta]) => {
          const active = highlightState === state;
          return (
            <button
              key={state}
              onClick={() => setHighlightState(active ? null : state)}
              className="mono"
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 6,
                background: active ? "rgba(56,189,248,0.16)" : "var(--surface-2)",
                border: active ? "1px solid var(--accent)" : "1px solid var(--border)",
                color: "var(--text)",
                borderRadius: 4,
                padding: "3px 8px",
                fontSize: 11,
                cursor: "pointer",
              }}
            >
              <span style={{ width: 9, height: 9, borderRadius: 2, background: meta.bg }} />
              {meta.label}
            </button>
          );
        })}
      </div>

      {renderTrack("Baseline", diff.baseline_representative_job)}
      {renderTrack("Candidate", diff.candidate_representative_job)}

      {/* Selected Segment Forensic Inspector */}
      {selectedSeg && (
        <div
          className="mono"
          style={{
            background: "#0a111d",
            border: "1px solid var(--accent)",
            borderRadius: 6,
            padding: 12,
            marginBottom: 14,
            fontSize: 12,
          }}
        >
          <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 4 }}>
            <strong>
              Selected Kernel Segment [{selectedSeg.track}] — {selectedSeg.seg.state} (
              {selectedSeg.seg.duration_us.toFixed(2)} us)
            </strong>
            <button
              className="btn btn-ghost"
              style={{ padding: "2px 6px", fontSize: 10 }}
              onClick={() => setSelectedSeg(null)}
            >
              Close
            </button>
          </div>
          <div style={{ color: "var(--muted)" }}>
            Job Window: {selectedSeg.seg.start_us.toFixed(1)} .. {selectedSeg.seg.end_us.toFixed(1)} us | Trace
            Timestamp: t={selectedSeg.seg.trace_start_us.toFixed(1)} .. {selectedSeg.seg.trace_end_us.toFixed(1)}{" "}
            us | CPU:{String(selectedSeg.seg.cpu).padStart(2, "0")} | QNX Event:{" "}
            <strong>{selectedSeg.seg.qnx_event}</strong> | PID:TID={selectedSeg.seg.pid}:{selectedSeg.seg.tid}{" "}
            (prio={selectedSeg.seg.priority})
          </div>
          {selectedSeg.seg.blocker_detail && (
            <div style={{ color: "#fde047", marginTop: 4 }}>
              Blocker / Contention Evidence: {selectedSeg.seg.blocker_detail}
            </div>
          )}
        </div>
      )}

      {/* Causal State Attribution Table */}
      <table className="evidence-table mono">
        <thead>
          <tr>
            <th>Kernel State</th>
            <th>Baseline P95 Job</th>
            <th>Candidate P95 Job</th>
            <th>Delta (us)</th>
            <th>Share of Regression</th>
            <th>Primary Trace Evidence</th>
          </tr>
        </thead>
        <tbody>
          {diff.state_attributions
            .filter((a) => a.baseline_us > 0 || a.candidate_us > 0)
            .map((a) => {
              const ev = a.top_evidence[0];
              return (
                <tr
                  key={a.state}
                  onClick={() => setHighlightState(highlightState === a.state ? null : a.state)}
                  style={{ cursor: "pointer" }}
                >
                  <td>
                    <span
                      style={{
                        display: "inline-block",
                        width: 8,
                        height: 8,
                        borderRadius: 2,
                        background: STATE_COLORS[a.state]?.bg ?? "#64748b",
                        marginRight: 6,
                      }}
                    />
                    {a.state}
                  </td>
                  <td>{a.baseline_us.toFixed(1)} us</td>
                  <td>{a.candidate_us.toFixed(1)} us</td>
                  <td className={a.delta_us > 50 ? "delta-bad" : ""}>
                    {a.delta_us >= 0 ? "+" : ""}
                    {a.delta_us.toFixed(1)} us
                  </td>
                  <td>{a.contribution_pct >= 0 ? "+" : ""}{a.contribution_pct.toFixed(1)}%</td>
                  <td style={{ color: "var(--muted)" }}>
                    {ev
                      ? `t=${ev.trace_start_us.toFixed(0)}us CPU:${String(ev.cpu).padStart(2, "0")} ${ev.qnx_event} (${ev.duration_us.toFixed(1)}us)${ev.blocker_detail ? ` — ${ev.blocker_detail}` : ""}`
                      : "—"}
                  </td>
                </tr>
              );
            })}
        </tbody>
      </table>
    </div>
  );
}
