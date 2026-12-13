import React, { useEffect, useMemo, useState } from "react";
import {
  Activity,
  ChevronLeft,
  ChevronRight,
  Download,
  GitBranch,
  History,
  Layers,
  Play,
  RefreshCw,
  ShieldCheck,
  Sliders,
  X,
} from "lucide-react";
import { formatPct, formatUs } from "../lib/workstationLogic";
import type { GateReport, HealthInfo, RunListItem, WorkspaceId } from "../types";

export interface WorkstationShellProps {
  activeWorkspace: WorkspaceId;
  onSelectWorkspace: (ws: WorkspaceId) => void;
  health: HealthInfo | null;
  runs: RunListItem[];
  selectedId: string;
  onSelectRun: (runId: string) => void;
  report: GateReport | null;
  loadingRun: boolean;
  runningLive: boolean;
  apiError: string | null;
  onRetryIndex: () => void;
  children: React.ReactNode;
}

const NAV_ITEMS: Array<{
  id: WorkspaceId;
  code: string;
  label: string;
  icon: React.ComponentType<{ size?: string | number }>;
}> = [
  { id: "release_gate", code: "01", label: "Release Gate", icon: ShieldCheck },
  { id: "regression", code: "02", label: "Regression", icon: Activity },
  { id: "causal", code: "03", label: "Causal Graph", icon: GitBranch },
  { id: "trace", code: "04", label: "Trace & Forensics", icon: Layers },
  { id: "studio", code: "05", label: "Experiment Studio", icon: Sliders },
];

const STAGE_LABELS: Record<WorkspaceId, string> = {
  release_gate: "01 · RELEASE GATE",
  regression: "02 · REGRESSION",
  causal: "03 · CAUSAL GRAPH",
  trace: "04 · TRACE & FORENSICS",
  studio: "05 · EXPERIMENT STUDIO",
};

export function WorkstationShell({
  activeWorkspace,
  onSelectWorkspace,
  health,
  runs,
  selectedId,
  onSelectRun,
  report,
  loadingRun,
  runningLive,
  apiError,
  onRetryIndex,
  children,
}: WorkstationShellProps) {
  const [railCollapsed, setRailCollapsed] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [historyQuery, setHistoryQuery] = useState("");
  const [historyFilter, setHistoryFilter] = useState<"ALL" | "PASS" | "FAIL" | "INCONCLUSIVE">("ALL");

  useEffect(() => {
    if (!historyOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setHistoryOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [historyOpen]);

  const filteredHistory = useMemo(() => {
    const q = historyQuery.trim().toLowerCase();
    return runs.filter((r) => {
      if (historyFilter !== "ALL" && r.status !== historyFilter) return false;
      if (!q) return true;
      return (
        r.run_id.toLowerCase().includes(q) ||
        r.status.toLowerCase().includes(q) ||
        r.findings.some((f) => f.toLowerCase().includes(q))
      );
    });
  }, [runs, historyQuery, historyFilter]);

  const activeRunMeta = runs.find((r) => r.run_id === selectedId) ?? null;
  const activeStatus = report?.status ?? activeRunMeta?.status ?? null;
  const activeExit = report?.exit_code ?? activeRunMeta?.exit_code ?? null;
  const clockGhz = report?.environment?.cycles_per_sec
    ? `${(report.environment.cycles_per_sec / 1e9).toFixed(3)} GHz`
    : "2.409 GHz";

  return (
    <div className="ws-shell">
      {/* Left Dark Forest Navigation Rail */}
      <aside className={`ws-rail ${railCollapsed ? "collapsed" : ""}`} aria-label="Workstation navigation">
        <div>
          <div className="ws-rail-brand">
            <div className="ws-brand-left">
              <span className="ws-brand-badge mono">M</span>
              {!railCollapsed && (
                <div className="ws-brand-text">
                  <span className="ws-brand-title">Mizan Engine</span>
                  <span className="ws-brand-sub mono">QNX 8.0 · RT</span>
                </div>
              )}
            </div>
            <button
              type="button"
              className="ws-chrome-btn icon-only"
              aria-label={railCollapsed ? "Expand navigation rail" : "Collapse navigation rail"}
              onClick={() => setRailCollapsed((v) => !v)}
            >
              {railCollapsed ? <ChevronRight size={14} /> : <ChevronLeft size={14} />}
            </button>
          </div>

          <nav className="ws-rail-nav" aria-label="Workstation stages">
            {!railCollapsed && <span className="ws-nav-kicker">Workflow</span>}
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const isCurrent = activeWorkspace === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  aria-current={isCurrent ? "page" : undefined}
                  className={`ws-nav-item ${isCurrent ? "active" : ""}`}
                  title={item.label}
                  onClick={() => onSelectWorkspace(item.id)}
                >
                  <Icon size={15} />
                  {!railCollapsed && <span>{item.label}</span>}
                </button>
              );
            })}
          </nav>
        </div>

        <div className="ws-rail-footer">
          <div className="ws-rail-footer-row">
            {!railCollapsed && <span className="ws-kicker-chrome">KERNEL</span>}
            <span className={`ws-status-pill-chrome mono ${health?.connected ? "" : "offline"}`}>
              <span className={`ws-dot ${health?.connected ? "online" : "offline"}`} />
              {!railCollapsed && <span>{health?.connected ? "ONLINE" : "OFFLINE"}</span>}
            </span>
          </div>
          {!railCollapsed && (
            <>
              <span className="mono" style={{ fontSize: 11, color: "var(--on-chrome)" }}>
                procnto-smp-instr
              </span>
              <span className="mono" style={{ fontSize: 10, color: "var(--on-chrome-muted)" }}>
                {clockGhz} · {report?.environment?.is_virtualized === false ? "Physical" : "QEMU/KVM VM"}
              </span>
            </>
          )}
        </div>
      </aside>

      {/* Main Workstation Column */}
      <div className="ws-column">
        {/* Persistent Top Context Bar */}
        <header className="ws-topbar">
          <div className="ws-topbar-left">
            <span className="ws-stage-chip mono">{STAGE_LABELS[activeWorkspace]}</span>
            {activeStatus && (
              <span className={`gate-pill ${activeStatus} mono`}>
                {activeStatus} [{activeExit}]
              </span>
            )}

            <span className="ws-sep" />

            <label htmlFor="run-selector" className="ws-kicker-chrome" style={{ marginRight: 2 }}>
              RUN
            </label>
            <select
              id="run-selector"
              className="ws-run-select mono"
              value={selectedId}
              onChange={(e) => onSelectRun(e.target.value)}
              disabled={runs.length === 0}
            >
              {runs.length === 0 ? (
                <option value="">No recorded runs</option>
              ) : (
                runs.map((r) => (
                  <option key={r.run_id} value={r.run_id}>
                    {r.run_id} ({r.status})
                  </option>
                ))
              )}
            </select>

            <button
              type="button"
              className="ws-chrome-btn"
              aria-expanded={historyOpen}
              aria-controls="history-drawer"
              onClick={() => setHistoryOpen((v) => !v)}
            >
              <History size={13} />
              <span>History ({runs.length})</span>
            </button>

            <span className="ws-sep" />

            <div className="ws-status-pill-chrome mono" role="status" aria-label="Target connection state">
              <span className={`ws-dot ${health?.connected ? "online" : "offline"}`} />
              <span style={{ color: "var(--on-chrome)", fontSize: 11 }}>
                {health?.host || "127.0.0.1:2222"} · {health?.connected ? "Connected" : "Disconnected"}
              </span>
            </div>

            <button
              type="button"
              className="ws-chrome-btn icon-only"
              title="Refresh target health and run list"
              aria-label="Refresh target health and run list"
              onClick={onRetryIndex}
            >
              <RefreshCw size={12} />
            </button>
          </div>

          <div className="ws-topbar-right">
            {report && (
              <>
                <a
                  className="ws-chrome-btn mono"
                  href={`/api/runs/${encodeURIComponent(report.run_id)}/artifact/report.json`}
                  title="Download report.json"
                >
                  <Download size={12} />
                  <span>report.json</span>
                </a>
                <a
                  className="ws-chrome-btn mono"
                  href={`/api/runs/${encodeURIComponent(report.run_id)}/artifact/report.md`}
                  title="Download report.md"
                >
                  <Download size={12} />
                  <span>report.md</span>
                </a>
                <a
                  className="ws-chrome-btn mono"
                  href={`/api/runs/${encodeURIComponent(report.run_id)}/artifact/junit.xml`}
                  title="Download junit.xml"
                >
                  <Download size={12} />
                  <span>junit.xml</span>
                </a>
              </>
            )}

            <button
              type="button"
              className="ws-chrome-cta"
              onClick={() => onSelectWorkspace("studio")}
            >
              <Play size={12} />
              <span>Run Experiment</span>
            </button>
          </div>
        </header>

        {/* Searchable Experiment History Popover Drawer */}
        {historyOpen && (
          <section id="history-drawer" className="history-drawer" aria-label="Searchable experiment history">
            <div className="history-drawer-inner">
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <strong style={{ fontSize: 13 }}>Experiment Run History</strong>
                <span className="gate-pill NEUTRAL mono">{filteredHistory.length} SHOWN</span>
              </div>
              <div style={{ display: "flex", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                <input
                  type="search"
                  className="input-field-sm mono"
                  style={{ width: 220 }}
                  placeholder="Search run ID or finding..."
                  aria-label="Search run history"
                  value={historyQuery}
                  onChange={(e) => setHistoryQuery(e.target.value)}
                />
                <div className="tab-group" role="group" aria-label="Filter history by verdict">
                  {(["ALL", "PASS", "FAIL", "INCONCLUSIVE"] as const).map((v) => (
                    <button
                      key={v}
                      type="button"
                      className={`tab-btn mono ${historyFilter === v ? "active" : ""}`}
                      onClick={() => setHistoryFilter(v)}
                    >
                      {v}
                    </button>
                  ))}
                </div>
                <button
                  type="button"
                  className="btn-outline btn-sm"
                  aria-label="Close history drawer"
                  onClick={() => setHistoryOpen(false)}
                >
                  <X size={13} />
                </button>
              </div>
            </div>

            <div className="history-list-grid">
              {filteredHistory.map((r) => (
                <button
                  key={r.run_id}
                  type="button"
                  className={`history-run-card ${r.run_id === selectedId ? "active" : ""}`}
                  onClick={() => {
                    onSelectRun(r.run_id);
                    setHistoryOpen(false);
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                    <span className="mono" style={{ fontSize: 12, fontWeight: 600 }}>
                      {r.run_id}
                    </span>
                    <span className={`gate-pill ${r.status} mono`}>
                      {r.status} [{r.exit_code}]
                    </span>
                  </div>
                  <div className="mono text-muted" style={{ fontSize: 11, display: "flex", justifyContent: "space-between" }}>
                    <span>
                      P95 {formatUs(r.p95_cand_us)} (base {formatUs(r.p95_base_us)})
                    </span>
                    <span className={r.p95_delta_pct > 15 ? "text-fail" : "text-pass"}>
                      {formatPct(r.p95_delta_pct)}
                    </span>
                  </div>
                </button>
              ))}
              {filteredHistory.length === 0 && (
                <div className="text-muted" style={{ fontSize: 12, padding: 8 }}>
                  No recorded runs match the current search and verdict filter.
                </div>
              )}
            </div>
          </section>
        )}

        {/* Main Content */}
        <main className="ws-main">
          {/* System State Banners (Non-silent) */}
          {runningLive && (
            <div className="state-banner READY mono" role="status" aria-live="polite">
              <span>
                EXPERIMENT RUNNING: Executing Phase A ClockCycles() and Phase B tracelogger -w on live QNX 8.0 target...
              </span>
            </div>
          )}

          {apiError && (
            <div className="state-banner FAIL" role="alert">
              <span className="mono" style={{ fontSize: 12 }}>
                API ERROR: {apiError}
              </span>
              <button type="button" className="btn-outline btn-sm" onClick={onRetryIndex}>
                Retry Connection
              </button>
            </div>
          )}

          {health && !health.connected && !apiError && (
            <div className="state-banner INCONCLUSIVE" role="status" aria-live="polite">
              <span className="mono" style={{ fontSize: 11 }}>
                TARGET DISCONNECTED ({health.host}): {health.error || "Live QNX 8.0 SSH unreachable."} Cached forensic runs remain inspectable; live execution is disabled.
              </span>
            </div>
          )}

          {loadingRun && (
            <div className="state-banner NEUTRAL mono" role="status" aria-live="polite">
              <span>Loading forensic bundle for {selectedId}...</span>
            </div>
          )}

          {children}
        </main>
      </div>
    </div>
  );
}
