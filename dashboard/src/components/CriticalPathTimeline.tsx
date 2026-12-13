import React, { useEffect, useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, ZoomIn, ZoomOut } from "lucide-react";
import type { CriticalPathDiff, CriticalPathSegment, ReconstructedJob } from "../types";

export const STATE_COLORS: Record<string, { bg: string; label: string; short: string }> = {
  ON_CPU: { bg: "#15803D", label: "ON_CPU", short: "ON_CPU" },
  READY: { bg: "#0F766E", label: "READY", short: "READY" },
  MUTEX_WAIT: { bg: "#C2410C", label: "MUTEX_WAIT", short: "MUTEX_WAIT" },
  IPC_WAIT: { bg: "#B45309", label: "IPC_WAIT", short: "IPC_WAIT" },
  SLEEP_WAIT: { bg: "#64748B", label: "SLEEP_WAIT", short: "SLEEP_WAIT" },
  OTHER_BLOCKED: { bg: "#475569", label: "OTHER_BLOCKED", short: "OTHER" },
};

export interface SelectedTimelineSegment {
  track: "Baseline" | "Candidate";
  seg: CriticalPathSegment;
}

interface Props {
  diff: CriticalPathDiff | null | undefined;
  deadlineUs: number;
  highlightState?: string | null;
  onHighlightStateChange?: (state: string | null) => void;
  selectedSeg?: SelectedTimelineSegment | null;
  onSelectSegChange?: (sel: SelectedTimelineSegment | null) => void;
}

export function CriticalPathTimeline({
  diff,
  deadlineUs,
  highlightState: controlledHighlight,
  onHighlightStateChange,
  selectedSeg: controlledSelected,
  onSelectSegChange,
}: Props) {
  const [zoom, setZoom] = useState(1);
  const [internalHighlight, setInternalHighlight] = useState<string | null>(null);
  const [internalSelected, setInternalSelected] = useState<SelectedTimelineSegment | null>(null);

  const highlightState = controlledHighlight !== undefined ? controlledHighlight : internalHighlight;
  const setHighlightState = onHighlightStateChange ?? setInternalHighlight;

  const selectedSeg = controlledSelected !== undefined ? controlledSelected : internalSelected;
  const setSelectedSeg = onSelectSegChange ?? setInternalSelected;

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setSelectedSeg(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [setSelectedSeg]);

  const maxSpanUs = useMemo(() => {
    if (!diff) return deadlineUs;
    const bDur = diff.baseline_representative_job?.duration_us ?? 0;
    const cDur = diff.candidate_representative_job?.duration_us ?? 0;
    return Math.max(deadlineUs * 1.08, bDur * 1.05, cDur * 1.05, 500);
  }, [diff, deadlineUs]);

  const rulerTicks = useMemo(() => {
    const stepCount = 5;
    return Array.from({ length: stepCount + 1 }, (_, i) => {
      const pct = (i / stepCount) * 100;
      const us = (maxSpanUs * i) / stepCount;
      return { pct, us };
    });
  }, [maxSpanUs]);

  const sortedAttributions = useMemo(() => {
    if (!diff?.state_attributions) return [];
    return [...diff.state_attributions].sort(
      (a, b) => Math.abs(b.delta_us) - Math.abs(a.delta_us)
    );
  }, [diff]);

  if (!diff) {
    return (
      <div className="state-banner NEUTRAL">
        <span className="mono">
          UNAVAILABLE: No per-job critical-path reconstruction attached to this run.
        </span>
      </div>
    );
  }

  if (diff.status !== "RECONSTRUCTED") {
    return (
      <div className="state-banner INCONCLUSIVE">
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <AlertTriangle size={15} />
          <strong>Critical-Path Reconstruction Inconclusive</strong>
        </div>
        <span className="mono" style={{ fontSize: 11 }}>
          {diff.reason} (Incomplete jobs: base {diff.baseline_incomplete_jobs}, cand{" "}
          {diff.candidate_incomplete_jobs})
        </span>
      </div>
    );
  }

  const deadlinePct = Math.min(100, (deadlineUs / maxSpanUs) * 100);

  const renderTrack = (label: "Baseline" | "Candidate", job: ReconstructedJob | null) => {
    if (!job) {
      return (
        <div className="mono text-muted" style={{ fontSize: 11, padding: "6px 0" }}>
          {label}: Representative job unavailable.
        </div>
      );
    }
    const overDeadline = job.duration_us > deadlineUs;
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
        <div
          className="mono"
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 8,
            fontSize: 11,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <span className={`gate-pill ${label === "Candidate" ? "FAIL" : "READY"}`}>
              {label.toUpperCase()}
            </span>
            <span>
              P95 Job #{job.job_id} · pid:{job.pid} tid:{job.tid}
            </span>
            <span className="text-muted">migrations: {job.cpu_migrations}</span>
            {job.priority_inversions > 0 && (
              <span className="text-fail">PI events: {job.priority_inversions}</span>
            )}
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <strong className={overDeadline ? "text-fail" : "text-pass"}>
              {job.duration_us.toFixed(1)} µs
            </strong>
            <span className="text-muted">err {job.accounting_error_us.toFixed(2)} µs</span>
          </div>
        </div>

        <div className="cp-track-bar" style={{ width: `${zoom * 100}%` }}>
          <div
            className="cp-deadline-rule"
            style={{ left: `${deadlinePct}%` }}
            title={`Hard Deadline: ${deadlineUs} µs`}
          />
          {job.segments.map((seg, idx) => {
            const leftPct = (seg.start_us / maxSpanUs) * 100;
            const widthPct = Math.max(0.35, (seg.duration_us / maxSpanUs) * 100);
            const meta = STATE_COLORS[seg.state] ?? { bg: "#475569", short: seg.state };
            const isSelected =
              selectedSeg?.track === label &&
              selectedSeg.seg.trace_start_us === seg.trace_start_us &&
              selectedSeg.seg.state === seg.state;
            const dimmed = highlightState !== null && highlightState !== seg.state;

            return (
              <button
                key={`${seg.trace_start_us}-${idx}`}
                type="button"
                onClick={() => setSelectedSeg(isSelected ? null : { track: label, seg })}
                title={`${seg.state} · ${seg.duration_us.toFixed(1)} µs · CPU:${String(seg.cpu).padStart(2, "0")} · ${seg.qnx_event}${seg.priority_inversion ? " [PRIORITY INVERSION]" : ""}`}
                className={`cp-seg-btn mono ${isSelected ? "selected" : ""} ${seg.priority_inversion ? "pi" : ""}`}
                style={{
                  left: `${leftPct}%`,
                  width: `${widthPct}%`,
                  backgroundColor: meta.bg,
                  opacity: dimmed ? 0.2 : 0.96,
                }}
              >
                {widthPct > 6.5 ? `${meta.short} ${seg.duration_us.toFixed(0)}µs` : ""}
              </button>
            );
          })}
        </div>
      </div>
    );
  };

  return (
    <div className="cp-wrap">
      {/* Interactive State Legend + Zoom Controls */}
      <div className="cp-controls">
        <div className="cp-legend-row" role="group" aria-label="Interactive state legend">
          <button
            type="button"
            className={`cp-chip mono ${highlightState === null ? "active" : ""}`}
            aria-pressed={highlightState === null}
            onClick={() => setHighlightState(null)}
          >
            ALL STATES
          </button>
          {Object.entries(STATE_COLORS).map(([state, meta]) => {
            const active = highlightState === state;
            return (
              <button
                key={state}
                type="button"
                aria-pressed={active}
                onClick={() => setHighlightState(active ? null : state)}
                className={`cp-chip mono ${active ? "active" : ""}`}
              >
                <span className="cp-swatch" style={{ backgroundColor: meta.bg }} />
                <span>{meta.label}</span>
              </button>
            );
          })}
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 10 }} className="mono">
          <span
            style={{ display: "inline-flex", alignItems: "center", gap: 4, fontSize: 11 }}
            title={diff.reason}
          >
            {diff.double_count_check_passed ? (
              <>
                <CheckCircle2 size={13} className="text-pass" />
                <span className="text-pass">Zero Double-Count Verified</span>
              </>
            ) : (
              <>
                <AlertTriangle size={13} className="text-inconclusive" />
                <span className="text-inconclusive">Partition Warning</span>
              </>
            )}
          </span>
          <div style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
            <button
              type="button"
              className="btn-outline btn-sm"
              aria-label="Zoom out timeline"
              onClick={() => setZoom((z) => Math.max(1, Number((z - 0.5).toFixed(1))))}
            >
              <ZoomOut size={12} />
            </button>
            <span style={{ minWidth: 36, textAlign: "center", fontSize: 11 }}>
              {zoom.toFixed(1)}x
            </span>
            <button
              type="button"
              className="btn-outline btn-sm"
              aria-label="Zoom in timeline"
              onClick={() => setZoom((z) => Math.min(5, Number((z + 0.5).toFixed(1))))}
            >
              <ZoomIn size={12} />
            </button>
          </div>
        </div>
      </div>

      {/* Synchronized Timeline & Selected-Segment Forensic Inspector */}
      <div className="split-2-1">
        <div className="cp-bed">
          <div className="cp-ruler mono" style={{ width: `${zoom * 100}%` }}>
            {rulerTicks.map((t, idx) => {
              const nearDeadline = Math.abs(t.pct - deadlinePct) < 13;
              if (nearDeadline && idx !== 0 && idx !== rulerTicks.length - 1) return null;
              return (
                <div
                  key={idx}
                  className={`cp-tick ${idx === rulerTicks.length - 1 ? "last" : ""}`}
                  style={{ left: `${t.pct}%` }}
                >
                  <span>{Math.round(t.us).toLocaleString()} µs</span>
                </div>
              );
            })}
            <div className="cp-deadline-badge" style={{ left: `${deadlinePct}%` }}>
              DEADLINE {deadlineUs.toLocaleString()} µs
            </div>
          </div>

          {renderTrack("Baseline", diff.baseline_representative_job)}
          {renderTrack("Candidate", diff.candidate_representative_job)}
        </div>

        {/* Selected Segment Forensic Inspector */}
        <aside className="panel" aria-label="Selected segment forensic inspector">
          <div className="panel-head">
            <h2 className="section-title">Selected Segment Inspector</h2>
            {selectedSeg && (
              <button
                type="button"
                className="btn-outline btn-sm mono"
                onClick={() => setSelectedSeg(null)}
              >
                Clear (Esc)
              </button>
            )}
          </div>

          {!selectedSeg ? (
            <div className="panel-recessed mono text-muted" style={{ fontSize: 11 }}>
              Click any segment in the Baseline or Candidate timeline to inspect exact trace timestamps, CPU core, PID:TID, priority, QNX kernel event, and blocker evidence.
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span className={`gate-pill ${selectedSeg.seg.state === "MUTEX_WAIT" ? "FAIL" : selectedSeg.seg.state === "ON_CPU" ? "PASS" : "READY"} mono`}>
                  {selectedSeg.track.toUpperCase()} · {selectedSeg.seg.state}
                </span>
                <strong className="mono" style={{ fontSize: 15 }}>
                  {selectedSeg.seg.duration_us.toFixed(2)} µs
                </strong>
              </div>

              <div className="panel-recessed mono" style={{ fontSize: 11, display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                <div>
                  <div className="kicker">CPU / PID:TID</div>
                  <div>
                    CPU:{String(selectedSeg.seg.cpu).padStart(2, "0")} · {selectedSeg.seg.pid}:{selectedSeg.seg.tid}
                  </div>
                </div>
                <div>
                  <div className="kicker">Priority</div>
                  <div>prio {selectedSeg.seg.priority}</div>
                </div>
                <div>
                  <div className="kicker">Job-Rel Window</div>
                  <div>
                    {selectedSeg.seg.start_us.toFixed(1)} – {selectedSeg.seg.end_us.toFixed(1)} µs
                  </div>
                </div>
                <div>
                  <div className="kicker">Trace Timestamp</div>
                  <div>
                    t={selectedSeg.seg.trace_start_us.toFixed(1)} – {selectedSeg.seg.trace_end_us.toFixed(1)} µs
                  </div>
                </div>
              </div>

              <div className="panel-recessed mono" style={{ fontSize: 11 }}>
                <div className="kicker">Native Event &amp; Blocker Evidence</div>
                <div style={{ marginTop: 4, fontWeight: 600 }}>{selectedSeg.seg.qnx_event}</div>
                {selectedSeg.seg.blocker_detail ? (
                  <div className="text-fail" style={{ marginTop: 4 }}>
                    {selectedSeg.seg.blocker_detail}
                  </div>
                ) : (
                  <div className="text-muted" style={{ marginTop: 4 }}>
                    No contention blocker attached to this segment.
                  </div>
                )}
                {selectedSeg.seg.priority_inversion && (
                  <div className="text-inconclusive" style={{ marginTop: 4 }}>
                    Priority Inversion Observed on Segment
                  </div>
                )}
              </div>
            </div>
          )}
        </aside>
      </div>

      {/* State Attribution & Partition-Invariant Table */}
      <section className="panel" aria-label="State attribution and partition invariant">
        <div className="panel-head">
          <div>
            <h2 className="section-title">State Attribution &amp; Partition Invariant</h2>
            <span className="mono text-muted" style={{ fontSize: 11 }}>
              Reconstructed jobs: base {diff.baseline_jobs_reconstructed} (incomplete {diff.baseline_incomplete_jobs}) · cand {diff.candidate_jobs_reconstructed} (incomplete {diff.candidate_incomplete_jobs})
            </span>
          </div>
          <span className="mono" style={{ fontSize: 11 }}>
            Total P95 Delta: <strong>{diff.total_delta_us >= 0 ? "+" : ""}{diff.total_delta_us.toFixed(1)} µs</strong>
          </span>
        </div>

        <div className="table-wrap">
          <table className="ws-table mono">
            <thead>
              <tr>
                <th>Kernel State</th>
                <th className="num">Baseline</th>
                <th className="num">Candidate</th>
                <th className="num">Delta (<span style={{ textTransform: "none" }}>µs</span>)</th>
                <th className="num">Share</th>
                <th>Primary Trace Evidence</th>
              </tr>
            </thead>
            <tbody>
              {sortedAttributions.map((a) => {
                const ev = a.top_evidence[0];
                const meta = STATE_COLORS[a.state] ?? { bg: "#64748B", label: a.state };
                const active = highlightState === a.state;
                return (
                  <tr
                    key={a.state}
                    className={active ? "row-selected" : ""}
                    style={{ cursor: "pointer" }}
                    onClick={() => setHighlightState(active ? null : a.state)}
                  >
                    <td>
                      <span className="cp-swatch" style={{ backgroundColor: meta.bg, marginRight: 6 }} />
                      {a.state}
                    </td>
                    <td className="num">{a.baseline_us.toFixed(1)} µs</td>
                    <td className="num">{a.candidate_us.toFixed(1)} µs</td>
                    <td className={`num ${a.delta_us > 50 ? "text-fail" : a.delta_us < -20 ? "text-pass" : ""}`}>
                      {a.delta_us >= 0 ? "+" : ""}
                      {a.delta_us.toFixed(1)} µs
                    </td>
                    <td className="num">
                      {a.contribution_pct >= 0 ? "+" : ""}
                      {a.contribution_pct.toFixed(1)}%
                    </td>
                    <td className="text-muted">
                      {ev
                        ? `t=${ev.trace_start_us.toFixed(0)}µs CPU:${String(ev.cpu).padStart(2, "0")} ${ev.qnx_event} (${ev.duration_us.toFixed(1)}µs)${ev.blocker_detail ? ` · ${ev.blocker_detail}` : ""}`
                        : "—"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
