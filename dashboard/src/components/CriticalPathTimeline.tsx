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
