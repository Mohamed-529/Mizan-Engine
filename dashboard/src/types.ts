export type WorkspaceId =
  | "release_gate"
  | "regression"
  | "causal"
  | "trace"
  | "studio";

export type GateStatus = "PASS" | "FAIL" | "INCONCLUSIVE";

export type KernelStateName =
  | "ON_CPU"
  | "READY"
  | "MUTEX_WAIT"
  | "IPC_WAIT"
  | "SLEEP_WAIT"
  | "OTHER_BLOCKED";

export interface RunListItem {
  run_id: string;
  status: GateStatus;
  exit_code: number;
  timestamp_utc: string;
  p95_base_us: number;
  p95_cand_us: number;
  p95_delta_pct: number;
  deadline_misses: number;
  findings: string[];
}

export interface DistributionSummary {
  count: number;
  min_us: number;
  median_us: number;
  mean_us: number;
  p95_us: number;
  p99_us: number;
  max_us: number;
  std_us: number;
  iqr_us: number;
  jitter_us: number;
  cv: number;
  deadline_misses: number;
  deadline_miss_rate: number;
  functional_failures: number;
  tail_outlier_count?: number;
  release_jitter_p95_us?: number;
  soak_slope_us_per_job?: number;
  soak_early_vs_late_delta_us?: number;
  soak_rank_corr?: number;
  throughput_jps?: number;
}

export interface TraceEvidenceItem {
  timestamp_us: number;
  cpu: number;
  event_class: string;
  event_name: string;
  pid: number | null;
  tid: number | null;
  detail: string;
}

export interface TraceSummary {
  trace_file: string;
  total_events: number;
  duration_us: number;
  cycles_per_sec: number;
  target_pid: number | null;
  thread_names?: Record<string, string>;
  ready_wait_total_us: number;
  ready_wait_max_us: number;
  ready_wait_count: number;
  running_total_us: number;
  ipc_send_reply_total_us: number;
  ipc_send_reply_max_us: number;
  ipc_send_reply_count: number;
  mutex_block_total_us: number;
  mutex_block_max_us: number;
  mutex_block_count: number;
  preemption_count: number;
  priority_inversion_events: number;
  usr_job_starts: number;
  usr_job_ends: number;
  integrity_ok: boolean;
  integrity_warnings: string[];
  key_evidence: TraceEvidenceItem[];
}

export interface CausalFinding {
  category: string;
  severity: "CRITICAL" | "HIGH" | "MEDIUM" | "INFO";
  confidence: number;
  summary: string;
  delta_description: string;
  evidence_metrics: Record<string, number | boolean | string>;
  trace_evidence: TraceEvidenceItem[];
  recommendation: string;
}

export interface CriticalPathSegment {
  state: KernelStateName;
  start_us: number;
  end_us: number;
  duration_us: number;
  trace_start_us: number;
  trace_end_us: number;
  cpu: number;
  qnx_event: string;
  pid: number;
  tid: number;
  priority: number;
  blocker_detail: string;
  priority_inversion: boolean;
}

export interface ReconstructedJob {
  job_id: number;
  pid: number;
  tid: number;
  trace_start_us: number;
  trace_end_us: number;
  duration_us: number;
  state_totals_us: Record<string, number>;
  accounting_error_us: number;
  cpu_migrations: number;
  priority_inversions: number;
  segments: CriticalPathSegment[];
}

export interface StateDeltaAttribution {
  state: string;
  baseline_us: number;
  candidate_us: number;
  delta_us: number;
  contribution_pct: number;
  top_evidence: Array<{
    trace_start_us: number;
    trace_end_us: number;
    duration_us: number;
    cpu: number;
    qnx_event: string;
    blocker_detail: string;
    priority_inversion: boolean;
  }>;
}

export interface CriticalPathDiff {
  status: "RECONSTRUCTED" | "INCONCLUSIVE";
  reason: string;
  baseline_jobs_reconstructed: number;
  candidate_jobs_reconstructed: number;
  baseline_incomplete_jobs: number;
  candidate_incomplete_jobs: number;
  baseline_representative_job: ReconstructedJob | null;
  candidate_representative_job: ReconstructedJob | null;
  total_delta_us: number;
  state_attributions: StateDeltaAttribution[];
  primary_bottleneck_state: string | null;
  double_count_check_passed: boolean;
}

export interface CausalGraphNode {
  pid: number;
  tid: number;
  priority: number;
}

export interface CausalGraphEdge {
  src: string;
  dst: string;
  edge_type: string;
  evidence_level: "DIRECTLY_OBSERVED" | "INFERRED" | "UNKNOWN" | string;
  count: number;
  total_wait_us: number;
  max_wait_us: number;
  sample_timestamp_us: number;
  sample_cpu: number;
  detail: string;
}

export interface TransitiveChain {
  chain_type: string;
  evidence_level: string;
  hops: string[];
  summary: string;
  sample_timestamp_us: number;
}

export interface DeadlockCycleEdge {
  waiter?: string;
  owner?: string;
  sync_p?: string;
  timestamp_us?: number;
  cpu?: number;
}

export interface CausalGraphSummary {
  target_pid: number | null;
  nodes: Record<string, CausalGraphNode>;
  edges: CausalGraphEdge[];
  transitive_chains: TransitiveChain[];
  deadlock_detected: boolean;
  deadlock_classification?: string;
  deadlock_threads: string[];
  deadlock_cycle_edges?: DeadlockCycleEdge[];
  deadlock_detail: string;
  interrupt_events: number;
  interrupt_total_us: number;
  interrupt_ist_events?: number;
  interrupt_ist_total_us?: number;
  memory_ker_calls: number;
  memory_ipc_wait_us?: number;
  cpu_migrations: number;
}

export interface TimingContract {
  name: string;
  deadline_us: number;
  max_p95_us: number;
  max_p99_us: number;
  max_jitter_us?: number;
  max_deadline_miss_rate?: number;
  max_p95_regression_pct?: number;
  max_p99_regression_pct?: number;
  min_effect_us?: number;
  alpha?: number;
  max_baseline_cv?: number;
  max_trace_overhead_pct?: number;
  min_samples_per_run?: number;
  runs: number;
  iterations: number;
  warmup: number;
  period_us?: number;
}

export interface GateReport {
  run_id: string;
  status: GateStatus;
  exit_code: number;
  reasons: string[];
  trace_overhead_pct: number | null;
  contract: TimingContract;
  environment: {
    target_host: string;
    target_uname: string;
    qnx_version: string;
    cycles_per_sec: number;
    cpu_count: number;
    is_virtualized: boolean;
    timestamp_utc: string;
    baseline_binary_sha256: string;
    candidate_binary_sha256: string;
  };
  comparison: {
    baseline: DistributionSummary;
    candidate: DistributionSummary;
    median_delta_us: number;
    median_delta_pct: number;
    p95_delta_us: number;
    p95_delta_pct: number;
    p99_delta_us: number;
    p99_delta_pct: number;
    jitter_delta_us: number;
    p95_ci_low_us: number;
    p95_ci_high_us: number;
    p99_ci_low_us: number;
    p99_ci_high_us: number;
    mann_whitney_u: number;
    p_value: number;
    statistically_significant: boolean;
    mutex_wait_p95_delta_us: number;
    ipc_p95_delta_us: number;
    compute_p95_delta_us: number;
  };
  baseline_trace: TraceSummary | null;
  candidate_trace: TraceSummary | null;
  findings: CausalFinding[];
  critical_path_diff?: CriticalPathDiff | null;
  causal_graph_diff?: {
    baseline: CausalGraphSummary | null;
    candidate: CausalGraphSummary | null;
  } | null;
}

export interface SamplePoint {
  job_id: number;
  total_us: number;
  mutex_wait_us: number;
  ipc_us: number;
  compute_us: number;
  deadline_us: number;
  deadline_missed: boolean;
  functional_ok: boolean;
  release_jitter_us?: number;
}

export interface RunDetailPayload {
  report: GateReport;
  samples: {
    baseline: SamplePoint[];
    candidate: SamplePoint[];
  };
}

export interface HealthInfo {
  connected: boolean;
  host: string;
  uname?: string;
  error?: string;
}
