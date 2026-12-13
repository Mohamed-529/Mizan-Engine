import React, { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { WorkstationShell } from "./components/WorkstationShell";
import { ReleaseGateWorkspace } from "./components/workspaces/ReleaseGateWorkspace";
import { ExperimentStudioWorkspace, type ExecuteExperimentPayload } from "./components/workspaces/ExperimentStudioWorkspace";
import type { SelectedTimelineSegment } from "./components/CriticalPathTimeline";
import { createRequestSequencer } from "./lib/workstationLogic";
import type { GateReport, HealthInfo, RunDetailPayload, RunListItem, WorkspaceId } from "./types";

const StatisticalRegressionWorkspace = React.lazy(() =>
  import("./components/workspaces/StatisticalRegressionWorkspace").then((m) => ({
    default: m.StatisticalRegressionWorkspace,
  }))
);

const CausalInvestigationWorkspace = React.lazy(() =>
  import("./components/workspaces/CausalInvestigationWorkspace").then((m) => ({
    default: m.CausalInvestigationWorkspace,
  }))
);

const KernelTraceWorkspace = React.lazy(() =>
  import("./components/workspaces/KernelTraceWorkspace").then((m) => ({
    default: m.KernelTraceWorkspace,
  }))
);

export default function App() {
  const [activeWorkspace, setActiveWorkspace] = useState<WorkspaceId>("release_gate");
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [runs, setRuns] = useState<RunListItem[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [detail, setDetail] = useState<RunDetailPayload | null>(null);
  const [reportCache, setReportCache] = useState<Record<string, GateReport>>({});
  const [loadingRun, setLoadingRun] = useState(false);
  const [apiError, setApiError] = useState<string | null>(null);

  // Cross-workspace coordinated trace inspection state
  const [traceHighlightState, setTraceHighlightState] = useState<string | null>(null);
  const [selectedSeg, setSelectedSeg] = useState<SelectedTimelineSegment | null>(null);

  // Live experiment execution state
  const [runningLive, setRunningLive] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [lastCompletedRunId, setLastCompletedRunId] = useState<string | null>(null);

  const runReqSeq = useRef(createRequestSequencer());
  const selectedIdRef = useRef(selectedId);
  selectedIdRef.current = selectedId;

  const fetchIndex = useCallback(async () => {
    setApiError(null);
    try {
      const [hResp, rResp] = await Promise.all([fetch("/api/health"), fetch("/api/runs")]);
      if (!hResp.ok || !rResp.ok) {
        throw new Error(`API returned HTTP ${hResp.status} / ${rResp.status}`);
      }
      const [hData, rData] = await Promise.all([hResp.json(), rResp.json()]);
      setHealth(hData);
      const list: RunListItem[] = rData.runs || [];
      setRuns(list);
      if (!selectedIdRef.current && list.length > 0) {
        setSelectedId(list[0].run_id);
      }
    } catch (err) {
      setApiError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    fetchIndex();
  }, [fetchIndex]);

  useEffect(() => {
    if (!selectedId) return;
    const token = runReqSeq.current.next();
    setLoadingRun(true);
    setSelectedSeg(null);
    setTraceHighlightState(null);

    fetch(`/api/runs/${encodeURIComponent(selectedId)}`)
      .then(async (res) => {
        const data = await res.json();
        if (!res.ok) {
          throw new Error(data.error || `Failed to load run ${selectedId} (HTTP ${res.status})`);
        }
        if (!runReqSeq.current.isCurrent(token)) return;
        if (data.report) {
          setDetail(data);
          setReportCache((prev) => ({ ...prev, [data.report.run_id]: data.report }));
        }
      })
      .catch((err) => {
        if (!runReqSeq.current.isCurrent(token)) return;
        setApiError(err instanceof Error ? err.message : String(err));
      })
      .finally(() => {
        if (runReqSeq.current.isCurrent(token)) {
          setLoadingRun(false);
        }
      });
  }, [selectedId]);

  const handleExecuteLive = async (payload: ExecuteExperimentPayload) => {
    if (runningLive) return;
    setRunningLive(true);
    setRunError(null);
    try {
      const res = await fetch("/api/runs/execute", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) {
        setRunError(data.error || `Live QNX execution failed (HTTP ${res.status})`);
      } else if (data.report) {
        runReqSeq.current.next();
        setDetail(data);
        setSelectedId(data.report.run_id);
        setLastCompletedRunId(data.report.run_id);
        setReportCache((prev) => ({ ...prev, [data.report.run_id]: data.report }));
        await fetchIndex();
      }
    } catch (err) {
      setRunError(err instanceof Error ? err.message : String(err));
    } finally {
      setRunningLive(false);
    }
  };

  const activeReport = detail?.report ?? null;
  const activeSamples = detail?.samples ?? { baseline: [], candidate: [] };

  const handleJumpToTrace = (kernelState: string | null) => {
    setTraceHighlightState(kernelState);
    setSelectedSeg(null);
    setActiveWorkspace("trace");
  };

  return (
    <WorkstationShell
      activeWorkspace={activeWorkspace}
      onSelectWorkspace={setActiveWorkspace}
      health={health}
      runs={runs}
      selectedId={selectedId}
      onSelectRun={setSelectedId}
      report={activeReport}
      loadingRun={loadingRun}
      runningLive={runningLive}
      apiError={apiError}
      onRetryIndex={fetchIndex}
    >
      {activeWorkspace === "release_gate" && (
        <ReleaseGateWorkspace
          runs={runs}
          selectedId={selectedId}
          report={activeReport}
          reportCache={reportCache}
          onSelectRun={setSelectedId}
          onNavigateWorkspace={setActiveWorkspace}
        />
      )}

      {activeWorkspace === "studio" && (
        <ExperimentStudioWorkspace
          health={health}
          runs={runs}
          runningLive={runningLive}
          runError={runError}
          lastCompletedRunId={lastCompletedRunId}
          onExecute={handleExecuteLive}
          onSelectRun={setSelectedId}
          onNavigateWorkspace={setActiveWorkspace}
        />
      )}

      <Suspense
        fallback={
          <div className="state-banner NEUTRAL mono">
            Loading workstation module...
          </div>
        }
      >
        {activeWorkspace === "regression" && (
          <StatisticalRegressionWorkspace report={activeReport} samples={activeSamples} />
        )}

        {activeWorkspace === "causal" && (
          <CausalInvestigationWorkspace report={activeReport} onJumpToTrace={handleJumpToTrace} />
        )}

        {activeWorkspace === "trace" && (
          <KernelTraceWorkspace
            report={activeReport}
            highlightState={traceHighlightState}
            onHighlightStateChange={setTraceHighlightState}
            selectedSeg={selectedSeg}
            onSelectSegChange={setSelectedSeg}
          />
        )}
      </Suspense>
    </WorkstationShell>
  );
}
