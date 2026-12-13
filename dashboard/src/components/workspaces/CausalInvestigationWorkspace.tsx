import React, { useMemo, useState } from "react";
import { CheckCircle2, ChevronDown, ChevronRight, GitBranch, Layers, ShieldAlert } from "lucide-react";
import {
  STITCH_PALETTE,
  buildCausalTopology,
  mapFindingToKernelState,
} from "../../lib/workstationLogic";
import type { CausalFinding, CausalGraphEdge, GateReport } from "../../types";

interface Props {
  report: GateReport | null;
  onJumpToTrace: (kernelState: string | null) => void;
}

export function CausalInvestigationWorkspace({ report, onJumpToTrace }: Props) {
  const [selectedFindingIdx, setSelectedFindingIdx] = useState(0);
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null);
  const [metricsOpen, setMetricsOpen] = useState(true);
  const [evidenceSource, setEvidenceSource] = useState<"finding" | "trace_key">("finding");

  const candGraph = report?.causal_graph_diff?.candidate ?? null;
  const topology = useMemo(() => buildCausalTopology(candGraph), [candGraph]);

  if (!report) {
    return (
      <div className="panel">
        <h1 className="page-title">Causal Investigation &amp; Critical-Path Dependency Graph</h1>
        <p className="page-subtitle">Select a forensic run to inspect deterministic causal findings and wait-for topology.</p>
      </div>
    );
  }

  const findings = report.findings;
  const activeFinding: CausalFinding | null =
    findings.length > 0 ? findings[Math.min(selectedFindingIdx, findings.length - 1)] : null;

  const selectedEdge: CausalGraphEdge | null =
    topology.edges.find((e) => e.id === selectedEdgeId)?.edge ??
    topology.edges[0]?.edge ??
    null;

  const traceRows =
    evidenceSource === "finding" && activeFinding
      ? activeFinding.trace_evidence
      : report.candidate_trace?.key_evidence ?? [];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      {/* Header & Epistemic Certainty Legend */}
      <div className="page-head">
        <div>
          <h1 className="page-title">Causal Investigation &amp; Critical-Path Dependency Graph</h1>
          <p className="page-subtitle">
            Deterministic zero-LLM causal attribution &amp; cross-thread wait-for topology · {report.run_id}.
          </p>
        </div>

        <div className="panel-tight mono" style={{ display: "flex", flexWrap: "wrap", gap: 12, fontSize: 11, padding: "6px 12px" }}>
          <span className="text-pass">━━ DIRECTLY OBSERVED</span>
          <span className="text-inconclusive">┄┄ INFERRED</span>
          <span className="text-sleep">··· UNKNOWN (Non-Confirmed)</span>
        </div>
      </div>

      {/* Arbitrary-Category Findings Navigator */}
      <section className="panel-tight" aria-label="Causal findings navigator" style={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
        {findings.length === 0 ? (
          <div style={{ display: "flex", alignItems: "center", gap: 8 }} className="text-pass">
            <CheckCircle2 size={16} />
            <span className="mono" style={{ fontSize: 12 }}>
              Clean verification: 0 timing regression findings reported for {report.run_id}.
            </span>
          </div>
        ) : (
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }} role="tablist" aria-label="Finding categories">
            {findings.map((f, idx) => {
              const active = idx === selectedFindingIdx;
              return (
                <button
                  key={`${f.category}-${idx}`}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  className={`tab-btn mono ${active ? "active" : ""}`}
                  style={{
                    border: "1px solid var(--border-hairline)",
                    padding: "4px 10px",
                  }}
                  onClick={() => {
                    setSelectedFindingIdx(idx);
                    setEvidenceSource("finding");
                  }}
                >
                  {idx + 1}. {f.category} ({f.severity} · {(f.confidence * 100).toFixed(0)}%)
                </button>
              );
            })}
          </div>
        )}
      </section>

      {/* Main Split: 2/3 Directed Graph (or Evidence-Only Fallback) + 1/3 Forensic Inspector */}
      <div className="split-2-1">
        {topology.mode === "GRAPH" && candGraph ? (
          <section className="panel" aria-label="Directed causal wait-for graph" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div className="panel-head" style={{ marginBottom: 4 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <GitBranch size={15} />
                <h2 className="section-title">Critical-Path Wait-For Topology</h2>
                <span className={`gate-pill ${candGraph.deadlock_detected ? "FAIL" : "READY"} mono`}>
                  {topology.patternBadge}
                </span>
              </div>
              <span className="mono text-muted" style={{ fontSize: 11 }}>
                {candGraph.edges.length} edges · {Object.keys(candGraph.nodes).length} threads
              </span>
            </div>

            {candGraph.deadlock_detected && (
              <div className="state-banner FAIL mono" style={{ fontSize: 11 }}>
                <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                  <ShieldAlert size={14} />
                  <strong>{candGraph.deadlock_classification || "DEADLOCK"}:</strong> {candGraph.deadlock_detail}
                </span>
              </div>
            )}

            <div className="graph-canvas-box">
              <svg
                viewBox="0 0 760 340"
                className="graph-svg"
                role="img"
                aria-label={`Causal wait-for graph for ${report.run_id} with ${topology.nodes.length} threads and ${topology.edges.length} edges`}
              >
                <defs>
                  <marker id="arrow-obs" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                    <path d="M0,1 L7,4 L0,7 Z" fill={STITCH_PALETTE.fail} />
                  </marker>
                  <marker id="arrow-inf" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                    <path d="M0,1 L7,4 L0,7 Z" fill={STITCH_PALETTE.inconclusive} />
                  </marker>
                  <marker id="arrow-unk" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                    <path d="M0,1 L7,4 L0,7 Z" fill={STITCH_PALETTE.sleep} />
                  </marker>
                </defs>

                {topology.edges.map((pe, idx) => {
                  const isObs = pe.edge.evidence_level === "DIRECTLY_OBSERVED";
                  const isUnk = pe.edge.evidence_level === "UNKNOWN";
                  const stroke = isUnk
                    ? STITCH_PALETTE.sleep
                    : isObs
                    ? STITCH_PALETTE.fail
                    : STITCH_PALETTE.inconclusive;
                  const dash = isUnk ? "3,3" : isObs ? undefined : "6,4";
                  const marker = isUnk ? "url(#arrow-unk)" : isObs ? "url(#arrow-obs)" : "url(#arrow-inf)";
                  const midX = (pe.x1 + pe.x2) / 2;
                  const midY = (pe.y1 + pe.y2) / 2 + (idx % 2 === 0 ? -12 : 14);
                  const isSelected = selectedEdgeId === pe.id || (!selectedEdgeId && idx === 0);

                  return (
                    <g
                      key={pe.id}
                      className="graph-edge-hit"
                      tabIndex={0}
                      role="button"
                      aria-label={`Edge ${pe.edge.src} to ${pe.edge.dst}: ${pe.edge.edge_type} (${pe.edge.evidence_level})`}
                      onClick={() => setSelectedEdgeId(pe.id)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          setSelectedEdgeId(pe.id);
                        }
                      }}
                    >
                      <line
                        x1={pe.x1}
                        y1={pe.y1}
                        x2={pe.x2}
                        y2={pe.y2}
                        stroke={stroke}
                        strokeWidth={isSelected ? 2.8 : 1.8}
                        strokeDasharray={dash}
                        markerEnd={marker}
                      />
                      <rect
                        x={midX - 78}
                        y={midY - 11}
                        width={156}
                        height={20}
                        rx={2}
                        fill={STITCH_PALETTE.panel}
                        stroke={isSelected ? STITCH_PALETTE.ink : stroke}
                        strokeWidth={1}
                      />
                      <text
                        x={midX}
                        y={midY + 3}
                        textAnchor="middle"
                        fill={STITCH_PALETTE.ink}
                        fontFamily="JetBrains Mono, monospace"
                        fontSize="10"
                      >
                        {pe.edge.edge_type} · {pe.edge.total_wait_us.toFixed(0)}µs
                      </text>
                    </g>
                  );
                })}

                {topology.nodes.map((node) => (
                  <g key={node.id}>
                    <rect
                      x={node.x - 74}
                      y={node.y - 26}
                      width={148}
                      height={52}
                      rx={4}
                      fill={STITCH_PALETTE.panel}
                      stroke={node.isDeadlocked ? STITCH_PALETTE.fail : STITCH_PALETTE.ready}
                      strokeWidth={node.isDeadlocked ? 2 : 1.4}
                    />
                    <text
                      x={node.x}
                      y={node.y - 5}
                      textAnchor="middle"
                      fill={STITCH_PALETTE.ink}
                      fontFamily="JetBrains Mono, monospace"
                      fontSize="11"
                      fontWeight="600"
                    >
                      {node.id}
                    </text>
                    <text
                      x={node.x}
                      y={node.y + 13}
                      textAnchor="middle"
                      fill={STITCH_PALETTE.muted}
                      fontFamily="JetBrains Mono, monospace"
                      fontSize="10"
                    >
                      prio {node.priority}{node.isDeadlocked ? " · CYCLE" : ""}
                    </text>
                  </g>
                ))}
              </svg>
            </div>

            {candGraph.transitive_chains.length > 0 && (
              <div className="panel-recessed mono" style={{ fontSize: 11 }}>
                <div className="kicker" style={{ marginBottom: 4 }}>Transitive Priority Inversion Chains</div>
                {candGraph.transitive_chains.map((ch, idx) => (
                  <div key={idx} style={{ marginTop: 4 }}>
                    <span className={`gate-pill ${ch.evidence_level === "DIRECTLY_OBSERVED" ? "PASS" : "INCONCLUSIVE"}`} style={{ marginRight: 6 }}>
                      {ch.evidence_level}
                    </span>
                    <span>{ch.summary}</span>
                  </div>
                ))}
              </div>
            )}
          </section>
        ) : (
          <section className="panel" aria-label="Evidence-only causal view" style={{ display: "flex", flexDirection: "column", justifyContent: "center", gap: 10 }}>
            <div className="state-banner INCONCLUSIVE">
              <strong>Evidence-Only Investigation Mode</strong>
              <span className="mono" style={{ fontSize: 11 }}>
                No cross-thread wait-for graph edges were emitted for this trace; displaying verified Phase B kernel evidence without fabricated topology.
              </span>
            </div>
            {activeFinding && (
              <div className="panel-recessed">
                <div className="kicker">Primary Diagnosis</div>
                <p style={{ margin: "6px 0" }}>{activeFinding.summary}</p>
                <div className="mono text-muted" style={{ fontSize: 11 }}>{activeFinding.delta_description}</div>
              </div>
            )}
          </section>
        )}

        {/* Right Root-Cause & Selected-Edge Forensic Inspector */}
        <aside className="panel" aria-label="Root cause inspector" style={{ display: "flex", flexDirection: "column", justifyContent: "space-between", gap: 12 }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div className="panel-head" style={{ marginBottom: 0 }}>
              <h2 className="section-title">Selected Finding &amp; Edge</h2>
              {activeFinding && (
                <span className={`gate-pill ${activeFinding.severity === "CRITICAL" ? "FAIL" : activeFinding.severity === "HIGH" ? "INCONCLUSIVE" : "READY"} mono`}>
                  {activeFinding.severity} · {(activeFinding.confidence * 100).toFixed(0)}%
                </span>
              )}
            </div>

            {activeFinding ? (
              <>
                <div>
                  <div className="kicker">What Regressed</div>
                  <p style={{ margin: "4px 0 0", fontSize: 12 }}>{activeFinding.summary}</p>
                  <div className="mono text-muted" style={{ fontSize: 11, marginTop: 4 }}>
                    {activeFinding.delta_description}
                  </div>
                </div>

                {selectedEdge && (
                  <div className="panel-recessed mono" style={{ fontSize: 11 }}>
                    <div className="kicker" style={{ marginBottom: 4 }}>Selected Graph Edge</div>
                    <div>
                      <strong>{selectedEdge.src} → {selectedEdge.dst}</strong> ({selectedEdge.edge_type})
                    </div>
                    <div className="text-muted" style={{ marginTop: 2 }}>
                      {selectedEdge.evidence_level} · {selectedEdge.total_wait_us.toFixed(1)} µs ({selectedEdge.count}×) · CPU:{String(selectedEdge.sample_cpu).padStart(2, "0")}
                    </div>
                    <div style={{ marginTop: 4 }}>{selectedEdge.detail}</div>
                  </div>
                )}

                <div className="panel-recessed" style={{ borderLeft: "3px solid var(--ready)" }}>
                  <div className="kicker">Recommended Action</div>
                  <p style={{ margin: "4px 0 0", fontSize: 12 }}>{activeFinding.recommendation}</p>
                </div>

                <div>
                  <button
                    type="button"
                    className="btn-outline btn-sm mono"
                    aria-expanded={metricsOpen}
                    onClick={() => setMetricsOpen((v) => !v)}
                  >
                    {metricsOpen ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
                    <span>Evidence Metrics ({Object.keys(activeFinding.evidence_metrics).length})</span>
                  </button>

                  {metricsOpen && (
                    <div className="panel-recessed mono" style={{ marginTop: 6, fontSize: 11, display: "grid", gridTemplateColumns: "1fr auto", gap: "4px 10px" }}>
                      {Object.entries(activeFinding.evidence_metrics).map(([k, v]) => (
                        <React.Fragment key={k}>
                          <span className="text-muted">{k}</span>
                          <span>{String(v)}</span>
                        </React.Fragment>
                      ))}
                    </div>
                  )}
                </div>
              </>
            ) : (
              <div className="panel-recessed text-muted mono" style={{ fontSize: 11 }}>
                No causal regression findings for this run.
              </div>
            )}
          </div>

          <button
            type="button"
            className="btn-solid"
            onClick={() => onJumpToTrace(activeFinding ? mapFindingToKernelState(activeFinding.category) : null)}
          >
            <Layers size={14} />
            <span>Jump to Kernel Trace Timeline</span>
          </button>
        </aside>
      </div>

      {/* Native Kernel Event Evidence Table */}
      <section className="panel" aria-label="Native kernel event evidence">
        <div className="panel-head">
          <h2 className="section-title">Native Event Evidence (Phase B tracelogger)</h2>
          <div className="tab-group" role="group" aria-label="Trace evidence source">
            <button
              type="button"
              className={`tab-btn mono ${evidenceSource === "finding" ? "active" : ""}`}
              onClick={() => setEvidenceSource("finding")}
            >
              Active Finding ({activeFinding?.trace_evidence.length ?? 0})
            </button>
            <button
              type="button"
              className={`tab-btn mono ${evidenceSource === "trace_key" ? "active" : ""}`}
              onClick={() => setEvidenceSource("trace_key")}
            >
              Trace Key Events ({report.candidate_trace?.key_evidence.length ?? 0})
            </button>
          </div>
        </div>

        <div className="table-wrap">
          <table className="ws-table mono">
            <thead>
              <tr>
                <th>Timestamp (µs)</th>
                <th>CPU</th>
                <th>Event Class / Name</th>
                <th>PID : TID</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {traceRows.length === 0 ? (
                <tr>
                  <td colSpan={5} className="text-muted" style={{ textAlign: "center", padding: 14 }}>
                    No trace evidence events available for the selected view.
                  </td>
                </tr>
              ) : (
                traceRows.map((ev, idx) => (
                  <tr key={idx}>
                    <td className="text-ready">{ev.timestamp_us.toFixed(1)} µs</td>
                    <td className="text-muted">CPU:{String(ev.cpu).padStart(2, "0")}</td>
                    <td className="text-fail">{ev.event_class}:{ev.event_name}</td>
                    <td>{ev.pid ?? "-"}:{ev.tid ?? "-"}</td>
                    <td className="text-muted">{ev.detail}</td>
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
