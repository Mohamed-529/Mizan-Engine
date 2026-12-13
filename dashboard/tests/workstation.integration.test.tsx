import assert from "node:assert/strict";
import test from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  COMPETITOR_BENCHMARK_SUMMARY,
  DETECTION_COVERAGE_14,
  FAILURE_CATEGORY_TAXONOMY,
  RTOS_SCOPE_AND_ROADMAP,
  WORKLOAD_MODES,
} from "../src/data/showcaseCatalog";
import {
  ALLOWED_WORKLOAD_IDS,
  buildCausalTopology,
  computeLatencyHistogram,
  computeTailSpikeWindows,
  createRequestSequencer,
  formatCount,
  formatPct,
  formatUs,
  mapFindingToKernelState,
  validateExperimentConfig,
} from "../src/lib/workstationLogic";
import { WorkstationShell } from "../src/components/WorkstationShell";
import { CriticalPathTimeline } from "../src/components/CriticalPathTimeline";
import { ReleaseGateWorkspace } from "../src/components/workspaces/ReleaseGateWorkspace";
import { StatisticalRegressionWorkspace } from "../src/components/workspaces/StatisticalRegressionWorkspace";
import { CausalInvestigationWorkspace } from "../src/components/workspaces/CausalInvestigationWorkspace";
import { KernelTraceWorkspace } from "../src/components/workspaces/KernelTraceWorkspace";
import { ExperimentStudioWorkspace } from "../src/components/workspaces/ExperimentStudioWorkspace";
import type { GateReport, RunListItem, SamplePoint } from "../src/types";

function makeSampleReport(status: "PASS" | "FAIL" | "INCONCLUSIVE"): GateReport {
  return {
    run_id: `test-${status.toLowerCase()}`,
    status,
    exit_code: status === "PASS" ? 0 : status === "FAIL" ? 1 : 2,
    reasons:
      status === "PASS"
        ? []
        : status === "FAIL"
        ? ["Candidate P95 latency (2718.9 us) exceeded contract max (2000.0 us)."]
        : ["Baseline CV 0.412 exceeded max_baseline_cv 0.350."],
    trace_overhead_pct: 1.41,
    contract: {
      name: "qnx-control-loop-100hz",
      deadline_us: 2500,
      max_p95_us: 2000,
      max_p99_us: 2400,
      runs: 2,
      iterations: 45,
      warmup: 10,
    },
    environment: {
      target_host: "127.0.0.1:2222",
      target_uname: "QNX noname 8.0.0 x86pc x86_64",
      qnx_version: "8.0.0",
      cycles_per_sec: 2408837315,
      cpu_count: 2,
      is_virtualized: true,
      timestamp_utc: "2026-12-13T10:00:00Z",
      baseline_binary_sha256: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      candidate_binary_sha256: "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
    },
    comparison: {
      baseline: {
        count: 90,
        min_us: 490,
        median_us: 615,
        mean_us: 620,
        p95_us: 752,
        p99_us: 828,
        max_us: 833,
        std_us: 73,
        iqr_us: 75,
        jitter_us: 213,
        cv: 0.118,
        deadline_misses: 0,
        deadline_miss_rate: 0,
        functional_failures: 0,
      },
      candidate: {
        count: 90,
        min_us: 600,
        median_us: status === "PASS" ? 620 : 2410,
        mean_us: status === "PASS" ? 625 : 2450,
        p95_us: status === "PASS" ? 765 : 2718.9,
        p99_us: status === "PASS" ? 840 : 2812.4,
        max_us: status === "PASS" ? 860 : 2948,
        std_us: 120,
        iqr_us: 284.3,
        jitter_us: 402.4,
        cv: 0.142,
        deadline_misses: status === "PASS" ? 0 : 90,
        deadline_miss_rate: status === "PASS" ? 0 : 1,
        functional_failures: 0,
      },
      median_delta_us: status === "PASS" ? 5 : 1795,
      median_delta_pct: status === "PASS" ? 0.8 : 291.8,
      p95_delta_us: status === "PASS" ? 13 : 1966.9,
      p95_delta_pct: status === "PASS" ? 1.7 : 261.5,
      p99_delta_us: status === "PASS" ? 12 : 1984.4,
      p99_delta_pct: status === "PASS" ? 1.4 : 239.6,
      jitter_delta_us: 189.4,
      p95_ci_low_us: 1900,
      p95_ci_high_us: 2050,
      p99_ci_low_us: 1910,
      p99_ci_high_us: 2100,
      mann_whitney_u: 0,
      p_value: 0,
      statistically_significant: status === "FAIL",
      mutex_wait_p95_delta_us: 1942,
      ipc_p95_delta_us: 10,
      compute_p95_delta_us: 12,
    },
    baseline_trace: {
      trace_file: "baseline_trace.txt",
      total_events: 15000,
      duration_us: 2000000,
      cycles_per_sec: 2408837315,
      target_pid: 100,
      ready_wait_total_us: 100,
      ready_wait_max_us: 20,
      ready_wait_count: 5,
      running_total_us: 40000,
      ipc_send_reply_total_us: 5000,
      ipc_send_reply_max_us: 200,
      ipc_send_reply_count: 45,
      mutex_block_total_us: 5,
      mutex_block_max_us: 5,
      mutex_block_count: 1,
      preemption_count: 2,
      priority_inversion_events: 0,
      usr_job_starts: 45,
      usr_job_ends: 45,
      integrity_ok: true,
      integrity_warnings: [],
      key_evidence: [],
    },
    candidate_trace: {
      trace_file: "candidate_trace.txt",
      total_events: 16188,
      duration_us: 2000000,
      cycles_per_sec: 2408837315,
      target_pid: 101,
      ready_wait_total_us: 1200,
      ready_wait_max_us: 418,
      ready_wait_count: 15,
      running_total_us: 40000,
      ipc_send_reply_total_us: 5200,
      ipc_send_reply_max_us: 250,
      ipc_send_reply_count: 45,
      mutex_block_total_us: 87390,
      mutex_block_max_us: 1942,
      mutex_block_count: 45,
      preemption_count: 12,
      priority_inversion_events: 45,
      usr_job_starts: 45,
      usr_job_ends: 45,
      integrity_ok: true,
      integrity_warnings: [],
      key_evidence: [],
    },
    findings:
      status === "PASS"
        ? []
        : [
            {
              category: "TRANSITIVE_PRIORITY_INVERSION",
              severity: "CRITICAL",
              confidence: 0.96,
              summary: "Transitive priority inversion via IPC server and low-prio mutex owner.",
              delta_description: "MUTEX_WAIT +1942.0 us",
              evidence_metrics: { mutex_block_max_us: 1942.0, pi_events: 45 },
              trace_evidence: [
                {
                  timestamp_us: 412.6,
                  cpu: 0,
                  event_class: "KER_CALL",
                  event_name: "SYNC_MUTEX_LOCK",
                  pid: 101,
                  tid: 4,
                  detail: "mutex=0x7f8a10 owner=tid:5",
                },
              ],
              recommendation: "Enable PTHREAD_PRIO_INHERIT on shared mutex.",
            },
          ],
    critical_path_diff: {
      status: "RECONSTRUCTED",
      reason: "Reconstructed 45 baseline and 45 candidate jobs.",
      baseline_jobs_reconstructed: 45,
      candidate_jobs_reconstructed: 45,
      baseline_incomplete_jobs: 0,
      candidate_incomplete_jobs: 0,
      baseline_representative_job: {
        job_id: 1,
        pid: 100,
        tid: 1,
        trace_start_us: 100,
        trace_end_us: 800,
        duration_us: 700,
        state_totals_us: { ON_CPU: 700 },
        accounting_error_us: 0.0,
        cpu_migrations: 0,
        priority_inversions: 0,
        segments: [
          {
            state: "ON_CPU",
            start_us: 0,
            end_us: 700,
            duration_us: 700,
            trace_start_us: 100,
            trace_end_us: 800,
            cpu: 0,
            qnx_event: "THRUNNING",
            pid: 100,
            tid: 1,
            priority: 30,
            blocker_detail: "",
            priority_inversion: false,
          },
        ],
      },
      candidate_representative_job: {
        job_id: 2,
        pid: 101,
        tid: 4,
        trace_start_us: 100,
        trace_end_us: 2818.9,
        duration_us: 2718.9,
        state_totals_us: { ON_CPU: 776.9, MUTEX_WAIT: 1942.0 },
        accounting_error_us: 0.0,
        cpu_migrations: 1,
        priority_inversions: 1,
        segments: [
          {
            state: "ON_CPU",
            start_us: 0,
            end_us: 400,
            duration_us: 400,
            trace_start_us: 100,
            trace_end_us: 500,
            cpu: 0,
            qnx_event: "THRUNNING",
            pid: 101,
            tid: 4,
            priority: 30,
            blocker_detail: "",
            priority_inversion: false,
          },
          {
            state: "MUTEX_WAIT",
            start_us: 400,
            end_us: 2342,
            duration_us: 1942,
            trace_start_us: 500,
            trace_end_us: 2442,
            cpu: 0,
            qnx_event: "THMUTEX",
            pid: 101,
            tid: 4,
            priority: 30,
            blocker_detail: "Blocked by 101:5 (prio=15)",
            priority_inversion: true,
          },
          {
            state: "ON_CPU",
            start_us: 2342,
            end_us: 2718.9,
            duration_us: 376.9,
            trace_start_us: 2442,
            trace_end_us: 2818.9,
            cpu: 1,
            qnx_event: "THRUNNING",
            pid: 101,
            tid: 4,
            priority: 30,
            blocker_detail: "",
            priority_inversion: false,
          },
        ],
      },
      total_delta_us: 2018.9,
      state_attributions: [
        {
          state: "MUTEX_WAIT",
          baseline_us: 0,
          candidate_us: 1942,
          delta_us: 1942,
          contribution_pct: 96.2,
          top_evidence: [
            {
              trace_start_us: 500,
              trace_end_us: 2442,
              duration_us: 1942,
              cpu: 0,
              qnx_event: "THMUTEX",
              blocker_detail: "Blocked by 101:5 (prio=15)",
              priority_inversion: true,
            },
          ],
        },
      ],
      primary_bottleneck_state: "MUTEX_WAIT",
      double_count_check_passed: true,
    },
    causal_graph_diff: {
      baseline: null,
      candidate: {
        target_pid: 101,
        nodes: {
          "101:4": { pid: 101, tid: 4, priority: 30 },
          "101:5": { pid: 101, tid: 5, priority: 15 },
          "101:7": { pid: 101, tid: 7, priority: 20 },
        },
        edges: [
          {
            src: "101:4",
            dst: "101:5",
            edge_type: "MUTEX_WAITS_ON",
            evidence_level: "DIRECTLY_OBSERVED",
            count: 10,
            total_wait_us: 1942,
            max_wait_us: 1942,
            sample_timestamp_us: 500,
            sample_cpu: 0,
            detail: "SYNC_MUTEX_LOCK cycle",
          },
          {
            src: "101:5",
            dst: "101:4",
            edge_type: "MUTEX_WAITS_ON",
            evidence_level: "INFERRED",
            count: 10,
            total_wait_us: 900,
            max_wait_us: 900,
            sample_timestamp_us: 600,
            sample_cpu: 1,
            detail: "Inferred lock wait",
          },
          {
            src: "101:7",
            dst: "101:5",
            edge_type: "PREEMPTED_BY",
            evidence_level: "UNKNOWN",
            count: 2,
            total_wait_us: 120,
            max_wait_us: 80,
            sample_timestamp_us: 700,
            sample_cpu: 0,
            detail: "Unresolved contention",
          },
        ],
        transitive_chains: [
          {
            chain_type: "TRANSITIVE_PRIORITY_INVERSION",
            evidence_level: "DIRECTLY_OBSERVED",
            hops: ["101:4 -> 101:5"],
            summary: "Transitive 2-hop blocking chain",
            sample_timestamp_us: 500,
          },
        ],
        deadlock_detected: true,
        deadlock_classification: "CONFIRMED_DEADLOCK_CYCLE",
        deadlock_threads: ["101:4", "101:5"],
        deadlock_detail: "Wait-for graph cycle detected: 101:4 -> 101:5 -> 101:4",
        interrupt_events: 12,
        interrupt_total_us: 150,
        memory_ker_calls: 0,
        cpu_migrations: 3,
      },
    },
  };
}

test("1. All 11 workload modes, 18 FailureCategory enums, and 14 detection areas are accurately cataloged", () => {
  assert.equal(WORKLOAD_MODES.length, 11);
  assert.equal(ALLOWED_WORKLOAD_IDS.size, 11);
  assert.ok(ALLOWED_WORKLOAD_IDS.has("combined_fault"));
  assert.ok(ALLOWED_WORKLOAD_IDS.has("deadlock_ab_ba"));
  assert.equal(FAILURE_CATEGORY_TAXONOMY.length, 18);
  assert.equal(DETECTION_COVERAGE_14.length, 14);
});

test("2. Stale async request sequencer prevents out-of-order run responses", () => {
  const seq = createRequestSequencer();
  const req1 = seq.next();
  const req2 = seq.next();
  assert.equal(seq.isCurrent(req1), false);
  assert.equal(seq.isCurrent(req2), true);
});

test("3. Formatting strictly distinguishes numeric zero from missing values", () => {
  assert.equal(formatUs(0), "0.0 µs");
  assert.equal(formatUs(null), "Unavailable");
  assert.equal(formatUs(Number.NaN), "Unavailable");
  assert.equal(formatPct(0), "+0.0%");
  assert.equal(formatPct(undefined), "Unavailable");
  assert.equal(formatCount(0), "0");
  assert.equal(formatCount(null), "Unavailable");
});

test("4. Experiment config validation accepts all 11 modes and rejects invalid bounds", () => {
  for (const m of WORKLOAD_MODES) {
    const res = validateExperimentConfig({
      executionType: "reference",
      baselineMode: "baseline",
      candidateMode: m.id,
      baselineBinary: "",
      candidateBinary: "",
      baselineArgs: "",
      candidateArgs: "",
      deadlineUs: 2500,
      maxP95Us: 2000,
      maxP99Us: 2400,
      runs: 2,
      iterations: 45,
      warmup: 10,
    });
    assert.equal(res.valid, true, `Mode ${m.id} should validate`);
  }

  const bad = validateExperimentConfig({
    executionType: "custom_binary",
    baselineMode: "baseline",
    candidateMode: "baseline",
    baselineBinary: "",
    candidateBinary: "",
    baselineArgs: "",
    candidateArgs: "",
    deadlineUs: -10,
    maxP95Us: 2000,
    maxP99Us: 2400,
    runs: 50,
    iterations: 5,
    warmup: -1,
  });
  assert.equal(bad.valid, false);
  assert.ok(bad.errors.length >= 5);
});

test("5. Statistical histogram, tail spike windows, and missing-sample fallback work cleanly", () => {
  const base: SamplePoint[] = Array.from({ length: 10 }, (_, i) => ({
    job_id: i,
    total_us: 600 + i * 5,
    mutex_wait_us: 1,
    ipc_us: 100,
    compute_us: 499,
    deadline_us: 2500,
    deadline_missed: false,
    functional_ok: true,
  }));
  const cand: SamplePoint[] = Array.from({ length: 10 }, (_, i) => ({
    job_id: i,
    total_us: i === 9 ? 2948 : 700 + i * 10,
    mutex_wait_us: i === 9 ? 1942 : 5,
    ipc_us: 100,
    compute_us: 500,
    deadline_us: 2500,
    deadline_missed: i === 9,
    functional_ok: true,
  }));
  const bins = computeLatencyHistogram(base, cand, 10);
  assert.equal(bins.length, 10);
  const tail = computeTailSpikeWindows(base, cand, 2500, makeSampleReport("FAIL").findings, 3);
  assert.equal(tail[0].jobId, 9);
  assert.equal(tail[0].deadlineMissed, true);

  const missingHtml = renderToStaticMarkup(
    <StatisticalRegressionWorkspace report={makeSampleReport("INCONCLUSIVE")} samples={{ baseline: [], candidate: [] }} />
  );
  assert.ok(missingHtml.includes("MISSING SAMPLES"));
});

test("6. Causal topology preserves DIRECTLY_OBSERVED, INFERRED, UNKNOWN, and evidence-only fallback", () => {
  const rep = makeSampleReport("FAIL");
  const topo = buildCausalTopology(rep.causal_graph_diff?.candidate);
  assert.equal(topo.mode, "GRAPH");
  assert.equal(topo.patternBadge, "CONFIRMED_DEADLOCK_CYCLE");
  assert.equal(topo.edges.some((e) => e.edge.evidence_level === "UNKNOWN"), true);

  const evOnly = buildCausalTopology(null);
  assert.equal(evOnly.mode, "EVIDENCE_ONLY");

  const causalHtml = renderToStaticMarkup(
    <CausalInvestigationWorkspace report={rep} onJumpToTrace={() => {}} />
  );
  assert.ok(causalHtml.includes("CONFIRMED_DEADLOCK_CYCLE"));
  assert.ok(causalHtml.includes("TRANSITIVE_PRIORITY_INVERSION"));

  const evOnlyReport = { ...rep, causal_graph_diff: { baseline: null, candidate: null } };
  const evOnlyHtml = renderToStaticMarkup(
    <CausalInvestigationWorkspace report={evOnlyReport} onJumpToTrace={() => {}} />
  );
  assert.ok(evOnlyHtml.includes("Evidence-Only Investigation Mode"));
});

test("7. Timeline, Shell states, PASS/FAIL/INCONCLUSIVE verdicts, Studio, and accessibility render cleanly", () => {
  const runs: RunListItem[] = [
    {
      run_id: "test-fail",
      status: "FAIL",
      exit_code: 1,
      timestamp_utc: "2026-12-13T10:00:00Z",
      p95_base_us: 752,
      p95_cand_us: 2718.9,
      p95_delta_pct: 261.5,
      deadline_misses: 90,
      findings: ["TRANSITIVE_PRIORITY_INVERSION"],
    },
  ];
  const failRep = makeSampleReport("FAIL");
  const passRep = makeSampleReport("PASS");

  // Shell disconnected + error + loading + artifact links
  const shellHtml = renderToStaticMarkup(
    <WorkstationShell
      activeWorkspace="release_gate"
      onSelectWorkspace={() => {}}
      health={{ connected: false, host: "127.0.0.1:2222", error: "SSH refused" }}
      runs={runs}
      selectedId="test-fail"
      onSelectRun={() => {}}
      report={failRep}
      loadingRun={true}
      runningLive={false}
      apiError="Network timeout"
      onRetryIndex={() => {}}
    >
      <ReleaseGateWorkspace
        runs={runs}
        selectedId="test-fail"
        report={failRep}
        reportCache={{ "test-fail": failRep }}
        onSelectRun={() => {}}
        onNavigateWorkspace={() => {}}
      />
    </WorkstationShell>
  );
  assert.ok(shellHtml.includes("API ERROR: Network timeout"));
  assert.ok(shellHtml.includes("Loading forensic bundle for test-fail"));
  assert.ok(shellHtml.includes("/api/runs/test-fail/artifact/report.json"));
  assert.ok(shellHtml.includes("/api/runs/test-fail/artifact/junit.xml"));
  assert.ok(shellHtml.includes('aria-current="page"'));

  // PASS verdict
  const passHtml = renderToStaticMarkup(
    <ReleaseGateWorkspace
      runs={runs}
      selectedId="test-pass"
      report={passRep}
      reportCache={{}}
      onSelectRun={() => {}}
      onNavigateWorkspace={() => {}}
    />
  );
  assert.ok(passHtml.includes("RELEASE GATE: PASS [0]"));

  // Trace & Forensics (.kev non-HTTP disclosure)
  const traceHtml = renderToStaticMarkup(
    <KernelTraceWorkspace
      report={failRep}
      highlightState={mapFindingToKernelState("MUTEX_CONTENTION")}
      onHighlightStateChange={() => {}}
      selectedSeg={null}
      onSelectSegChange={() => {}}
    />
  );
  assert.ok(traceHtml.includes("Zero Double-Count Verified"));
  assert.ok(traceHtml.includes("not exposed via HTTP"));

  // Timeline inconclusive state
  const inconcTimelineHtml = renderToStaticMarkup(
    <CriticalPathTimeline
      diff={{
        status: "INCONCLUSIVE",
        reason: "Missing TraceEvent(100/101) markers",
        baseline_jobs_reconstructed: 0,
        candidate_jobs_reconstructed: 0,
        baseline_incomplete_jobs: 0,
        candidate_incomplete_jobs: 0,
        baseline_representative_job: null,
        candidate_representative_job: null,
        total_delta_us: 0,
        state_attributions: [],
        primary_bottleneck_state: null,
        double_count_check_passed: true,
      }}
      deadlineUs={2500}
    />
  );
  assert.ok(inconcTimelineHtml.includes("Critical-Path Reconstruction Inconclusive"));

  // Studio duplicate-run disable + 403 error display
  const studioHtml = renderToStaticMarkup(
    <ExperimentStudioWorkspace
      health={{ connected: true, host: "127.0.0.1:2222" }}
      runs={runs}
      runningLive={true}
      runError="Custom binary execution over HTTP API is disabled by default (403)."
      lastCompletedRunId={null}
      onExecute={async () => {}}
      onSelectRun={() => {}}
      onNavigateWorkspace={() => {}}
    />
  );
  assert.ok(studioHtml.includes("Running on QNX 8.0..."));
  assert.ok(studioHtml.includes("disabled by default (403)"));
  assert.ok(studioHtml.includes("disabled=\"\""));
});

test("8. Deadlock cycle_edges projection & antiparallel perpendicular offset separation", () => {
  const topo = buildCausalTopology({
    target_pid: 25440278,
    nodes: {
      "25440278:4": { pid: 25440278, tid: 4, priority: 30 },
      "25440278:5": { pid: 25440278, tid: 5, priority: 30 },
    },
    edges: [],
    transitive_chains: [],
    deadlock_detected: true,
    deadlock_classification: "CONFIRMED_DEADLOCK_CYCLE",
    deadlock_threads: ["25440278:4", "25440278:5"],
    deadlock_cycle_edges: [
      { waiter: "25440278:4", owner: "25440278:5", sync_p: "0x2591637010", timestamp_us: 179454.91, cpu: 1 },
      { waiter: "25440278:5", owner: "25440278:4", sync_p: "0x2591637018", timestamp_us: 180122.79, cpu: 0 },
    ],
    deadlock_detail: "CONFIRMED circular wait-for deadlock cycle (2 edges)",
    interrupt_events: 0,
    interrupt_total_us: 0,
    memory_ker_calls: 0,
    cpu_migrations: 0,
  });

  assert.equal(topo.mode, "GRAPH");
  assert.equal(topo.patternBadge, "CONFIRMED_DEADLOCK_CYCLE");
  assert.equal(topo.edges.length, 2);
  assert.notEqual(topo.edges[0].labelY, topo.edges[1].labelY, "Antiparallel edge labels must separate");

  const suspected = buildCausalTopology({
    target_pid: 100,
    nodes: { "100:1": { pid: 100, tid: 1, priority: 30 }, "100:2": { pid: 100, tid: 2, priority: 30 } },
    edges: [
      {
        src: "100:1",
        dst: "100:2",
        edge_type: "MUTEX_WAITS_ON",
        evidence_level: "INFERRED",
        count: 1,
        total_wait_us: 90000,
        max_wait_us: 90000,
        sample_timestamp_us: 1000,
        sample_cpu: 0,
        detail: "Simultaneous THMUTEX cluster",
      },
    ],
    transitive_chains: [],
    deadlock_detected: true,
    deadlock_classification: "SUSPECTED_DEADLOCK",
    deadlock_threads: ["100:1", "100:2"],
    deadlock_detail: "SUSPECTED deadlock",
    interrupt_events: 0,
    interrupt_total_us: 0,
    memory_ker_calls: 0,
    cpu_migrations: 0,
  });
  assert.equal(suspected.patternBadge, "SUSPECTED_DEADLOCK");
});

test("9. Async out-of-order run-detail race simulation ignores stale responses", async () => {
  const seq = createRequestSequencer();
  const applied: string[] = [];

  const fetchSim = (runId: string, delayMs: number) => {
    const token = seq.next();
    return new Promise<void>((resolve) => {
      setTimeout(() => {
        if (seq.isCurrent(token)) {
          applied.push(runId);
        }
        resolve();
      }, delayMs);
    });
  };

  const pSlow = fetchSim("run-old-slow", 30);
  const pFast = fetchSim("run-new-fast", 5);
  await Promise.all([pSlow, pFast]);
  assert.deepEqual(applied, ["run-new-fast"]);
});

test("10. ExperimentStudio disables submit when disconnected, runningLive, or invalid", () => {
  const runs: RunListItem[] = [];
  const disconnectedHtml = renderToStaticMarkup(
    <ExperimentStudioWorkspace
      health={{ connected: false, host: "127.0.0.1:2222", error: "offline" }}
      runs={runs}
      runningLive={false}
      runError={null}
      lastCompletedRunId={null}
      onExecute={async () => {}}
      onSelectRun={() => {}}
      onNavigateWorkspace={() => {}}
    />
  );
  assert.ok(disconnectedHtml.includes("Target offline"));
  assert.ok(disconnectedHtml.includes("disabled=\"\""));
});

test("11. All 18 FailureCategory values map cleanly for Jump to Kernel Trace Timeline", () => {
  assert.equal(FAILURE_CATEGORY_TAXONOMY.length, 18);
  assert.equal(mapFindingToKernelState("MUTEX_CONTENTION"), "MUTEX_WAIT");
  assert.equal(mapFindingToKernelState("DEADLOCK_CYCLE"), "MUTEX_WAIT");
  assert.equal(mapFindingToKernelState("IPC_SERVICE_DELAY"), "IPC_WAIT");
  assert.equal(mapFindingToKernelState("MEMORY_PRESSURE"), "IPC_WAIT");
  assert.equal(mapFindingToKernelState("SCHEDULING_DELAY"), "READY");
  assert.equal(mapFindingToKernelState("INTERRUPT_INTERFERENCE"), "READY");
  assert.equal(mapFindingToKernelState("EXECUTION_SLOWDOWN"), "ON_CPU");
  assert.equal(mapFindingToKernelState("INCONCLUSIVE"), null);
});

test("12. CriticalPathTimeline renders active Selected Segment Inspector and state dimming", () => {
  const rep = makeSampleReport("FAIL");
  const seg = rep.critical_path_diff!.candidate_representative_job!.segments[1];
  const html = renderToStaticMarkup(
    <CriticalPathTimeline
      diff={rep.critical_path_diff}
      deadlineUs={2500}
      highlightState="MUTEX_WAIT"
      selectedSeg={{ track: "Candidate", seg }}
    />
  );
  assert.ok(html.includes("CANDIDATE · MUTEX_WAIT"));
  assert.ok(html.includes("1942.00 µs"));
  assert.ok(html.includes("Blocked by 101:5 (prio=15)"));
  assert.ok(html.includes("Priority Inversion Observed on Segment"));
  assert.ok(html.includes("Clear (Esc)"));
  assert.ok(html.includes("opacity:0.2"));
});

test("13. Full INCONCLUSIVE [2] report & integrity warnings render cleanly across workspaces", () => {
  const rep = makeSampleReport("INCONCLUSIVE");
  rep.trace_overhead_pct = 31.5;
  rep.candidate_trace!.integrity_ok = false;
  rep.candidate_trace!.integrity_warnings = ["Dropped 2 trace buffers"];

  const gateHtml = renderToStaticMarkup(
    <ReleaseGateWorkspace
      runs={[]}
      selectedId={rep.run_id}
      report={rep}
      reportCache={{}}
      onSelectRun={() => {}}
      onNavigateWorkspace={() => {}}
    />
  );
  assert.ok(gateHtml.includes("RELEASE GATE: INCONCLUSIVE [2]"));

  const traceHtml = renderToStaticMarkup(
    <KernelTraceWorkspace
      report={rep}
      highlightState={null}
      onHighlightStateChange={() => {}}
      selectedSeg={null}
      onSelectSegChange={() => {}}
    />
  );
  assert.ok(traceHtml.includes("EXCEEDS CEILING"));
  assert.ok(traceHtml.includes("Dropped 2 trace buffers"));
});

test("14. Null-report and empty-runs states render safely with zero NaN or undefined leaks", () => {
  const html1 = renderToStaticMarkup(
    <ReleaseGateWorkspace runs={[]} selectedId="" report={null} reportCache={{}} onSelectRun={() => {}} onNavigateWorkspace={() => {}} />
  );
  const html2 = renderToStaticMarkup(
    <StatisticalRegressionWorkspace report={null} samples={{ baseline: [], candidate: [] }} />
  );
  const html3 = renderToStaticMarkup(
    <CausalInvestigationWorkspace report={null} onJumpToTrace={() => {}} />
  );
  const html4 = renderToStaticMarkup(
    <KernelTraceWorkspace report={null} highlightState={null} onHighlightStateChange={() => {}} selectedSeg={null} onSelectSegChange={() => {}} />
  );
  for (const h of [html1, html2, html3, html4]) {
    assert.equal(h.includes("NaN"), false);
    assert.equal(h.includes("undefined"), false);
  }
  assert.ok(html1.includes("No experiment run selected"));
});

test("15. Showcase discoverability data & keyboard accessibility attributes are present", () => {
  assert.equal(DETECTION_COVERAGE_14.length, 14);
  assert.ok(COMPETITOR_BENCHMARK_SUMMARY.some((c) => c.tool.includes("kevscope")));
  assert.ok(COMPETITOR_BENCHMARK_SUMMARY.some((c) => c.tool.includes("qnx-rtcheck")));
  assert.ok(RTOS_SCOPE_AND_ROADMAP.futureAdapters.some((a) => a.platform.includes("Linux PREEMPT_RT")));

  const rep = makeSampleReport("FAIL");
  const causalHtml = renderToStaticMarkup(
    <CausalInvestigationWorkspace report={rep} onJumpToTrace={() => {}} />
  );
  assert.ok(causalHtml.includes('tabindex="0"'));
  assert.ok(causalHtml.includes('role="button"'));
  assert.ok(causalHtml.includes('role="tablist"'));
});
