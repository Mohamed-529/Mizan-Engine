export interface RunListItem {
  run_id: string;
  status: "PASS" | "FAIL" | "INCONCLUSIVE";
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
  state: "ON_CPU" | "READY" | "MUTEX_WAIT" | "IPC_WAIT" | "SLEEP_WAIT" | "OTHER_BLOCKED";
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

export interface GateReport {
  run_id: string;
  status: "PASS" | "FAIL" | "INCONCLUSIVE";
  exit_code: number;
  reasons: string[];
  trace_overhead_pct: number | null;
  contract: {
    name: string;
    deadline_us: number;
    max_p95_us: number;
    max_p99_us: number;
    max_jitter_us: number;
    runs: number;
    iterations: number;
    warmup: number;
  };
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
