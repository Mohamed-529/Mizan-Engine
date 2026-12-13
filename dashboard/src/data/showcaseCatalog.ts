export interface WorkloadModeSpec {
  id: string;
  label: string;
  group: "basic" | "advanced";
  summary: string;
  expectedCategories: string[];
}

/**
 * Exact 11 workload modes from chronoguard/orchestrator.py ALLOWED_WORKLOAD_MODES.
 * Distinct from FailureCategory (18 enum values in chronoguard/models.py).
 */
export const WORKLOAD_MODES: WorkloadModeSpec[] = [
  {
    id: "baseline",
    label: "baseline",
    group: "basic",
    summary: "Clean FIFO control loop with priority-inheritance mutexes and nominal IPC.",
    expectedCategories: [],
  },
  {
    id: "mutex_contention",
    label: "mutex_contention",
    group: "basic",
    summary: "PTHREAD_PRIO_NONE mutex contention with medium-priority contender thread.",
    expectedCategories: ["DEADLINE_VIOLATION", "MUTEX_CONTENTION", "PRIORITY_INVERSION"],
  },
  {
    id: "ipc_delay",
    label: "ipc_delay",
    group: "basic",
    summary: "Slow QNX MsgSend/MsgReply IPC server response path inflating THREPLY wait.",
    expectedCategories: ["DEADLINE_VIOLATION", "IPC_SERVICE_DELAY"],
  },
  {
    id: "exec_slowdown",
    label: "exec_slowdown",
    group: "basic",
    summary: "Increased on-CPU compute load without blocking or lock contention.",
    expectedCategories: ["DEADLINE_VIOLATION", "EXECUTION_SLOWDOWN"],
  },
  {
    id: "cpu_contention",
    label: "cpu_contention",
    group: "basic",
    summary: "SMP ready-queue starvation and involuntary preemptions under CPU contenders.",
    expectedCategories: ["DEADLINE_VIOLATION", "SCHEDULING_DELAY", "CPU_CONTENTION"],
  },
  {
    id: "transitive_pi",
    label: "transitive_pi",
    group: "advanced",
    summary: "Multi-hop chain: Control (prio 30) -> IPC Server -> Low-Prio Mutex Owner.",
    expectedCategories: ["DEADLINE_VIOLATION", "IPC_SERVICE_DELAY", "TRANSITIVE_PRIORITY_INVERSION"],
  },
  {
    id: "tail_spike",
    label: "tail_spike",
    group: "advanced",
    summary: "Periodic 5% extreme latency outliers (~3.4 ms) with stable median.",
    expectedCategories: ["DEADLINE_VIOLATION", "TAIL_SPIKE_OUTLIER"],
  },
  {
    id: "memory_pressure",
    label: "memory_pressure",
    group: "advanced",
    summary: "2 MB mmap + 4 KB page-fault churn driving procnto (pid:1) memory-manager IPC.",
    expectedCategories: ["DEADLINE_VIOLATION", "MEMORY_PRESSURE"],
  },
  {
    id: "soak_drift",
    label: "soak_drift",
    group: "advanced",
    summary: "Monotonic per-job latency drift (+32 us/job) testing OLS trend detection.",
    expectedCategories: ["SOAK_DEGRADATION", "THROUGHPUT_REGRESSION"],
  },
  {
    id: "deadlock_ab_ba",
    label: "deadlock_ab_ba",
    group: "advanced",
    summary: "AB/BA circular mutex wait guarded by a 150 ms watchdog timer.",
    expectedCategories: ["DEADLINE_VIOLATION", "DEADLOCK_CYCLE", "MUTEX_CONTENTION"],
  },
  {
    id: "combined_fault",
    label: "combined_fault",
    group: "advanced",
    summary: "Simultaneous IPC bottleneck, ready-queue contention, migrations, and deadlock.",
    expectedCategories: [
      "DEADLINE_VIOLATION",
      "IPC_SERVICE_DELAY",
      "SCHEDULING_DELAY",
      "CPU_CONTENTION",
      "DEADLOCK_CYCLE",
      "MULTICORE_MIGRATION",
      "THROUGHPUT_REGRESSION",
    ],
  },
];

/**
 * Exact 18 FailureCategory values defined in chronoguard/models.py.
 */
export const FAILURE_CATEGORY_TAXONOMY: string[] = [
  "DEADLINE_VIOLATION",
  "LATENCY_REGRESSION",
  "JITTER_REGRESSION",
  "TAIL_SPIKE_OUTLIER",
  "MUTEX_CONTENTION",
  "PRIORITY_INVERSION",
  "TRANSITIVE_PRIORITY_INVERSION",
  "IPC_SERVICE_DELAY",
  "CPU_CONTENTION",
  "SCHEDULING_DELAY",
  "EXECUTION_SLOWDOWN",
  "DEADLOCK_CYCLE",
  "MEMORY_PRESSURE",
  "INTERRUPT_INTERFERENCE",
  "MULTICORE_MIGRATION",
  "THROUGHPUT_REGRESSION",
  "SOAK_DEGRADATION",
  "INCONCLUSIVE",
];

export interface DetectionCoverageRow {
  id: number;
  area: string;
  categories: string[];
  mechanism: string;
  experimentRunId: string | null;
  experimentLabel: string;
  negativeControl: string;
  automatedTest: string;
  status: "VERIFIED" | "CLI_QEMU_VERIFIED";
}

export const DETECTION_COVERAGE_14: DetectionCoverageRow[] = [
  {
    id: 1,
    area: "Deadline violations",
    categories: ["DEADLINE_VIOLATION"],
    mechanism: "Phase A ClockCycles() total_us vs contract deadline_us & miss rate",
    experimentRunId: "external-sensor-app-regression",
    experimentLabel: "external-sensor-app-regression (90/90 misses)",
    negativeControl: "baseline-clean (0/90 misses)",
    automatedTest: "test_mutex_contention_fail_and_diagnosis",
    status: "VERIFIED",
  },
  {
    id: 2,
    area: "Latency distribution regression",
    categories: ["LATENCY_REGRESSION"],
    mechanism: "Mann-Whitney U + seeded bootstrap 95% CI + min_effect_us threshold",
    experimentRunId: "regression-exec-slowdown",
    experimentLabel: "regression-exec-slowdown (742.9 -> 2980.1 us)",
    negativeControl: "10x baseline repeatability (0/10 false FAIL)",
    automatedTest: "test_mann_whitney_detects_shift",
    status: "VERIFIED",
  },
  {
    id: 3,
    area: "Jitter & periodic instability",
    categories: ["JITTER_REGRESSION"],
    mechanism: "Tail jitter (P99 - P50) + clock_nanosleep release_jitter_p95_us",
    experimentRunId: "regression-mutex-pi",
    experimentLabel: "regression-mutex-pi / adv-tail-spike",
    negativeControl: "baseline-clean",
    automatedTest: "test_engine.py",
    status: "VERIFIED",
  },
  {
    id: 4,
    area: "Rare tail-latency spikes",
    categories: ["TAIL_SPIKE_OUTLIER"],
    mechanism: "Extreme outlier detector (> max(2*P50, P50 + 5*IQR) & > deadline)",
    experimentRunId: "adv-tail-spike",
    experimentLabel: "adv-tail-spike (P95 880 us, max 3833 us)",
    negativeControl: "baseline-clean (0 outliers)",
    automatedTest: "test_tail_spike_outlier_detection",
    status: "VERIFIED",
  },
  {
    id: 5,
    area: "Priority inversion (direct & transitive)",
    categories: ["PRIORITY_INVERSION", "TRANSITIVE_PRIORITY_INVERSION"],
    mechanism: "THMUTEX + co-running lower-prio thread + IPC_WAITS_ON -> MUTEX_WAITS_ON",
    experimentRunId: "adv-transitive-pi",
    experimentLabel: "adv-transitive-pi (DIRECTLY_OBSERVED 2-hop)",
    negativeControl: "baseline-clean",
    automatedTest: "test_transitive_priority_inversion_4_hop_chain",
    status: "VERIFIED",
  },
  {
    id: 6,
    area: "CPU starvation & scheduling delay",
    categories: ["CPU_CONTENTION", "SCHEDULING_DELAY"],
    mechanism: "THREADY -> THRUNNING ready-queue wait + involuntary preemptions",
    experimentRunId: "regression-cpu-contention",
    experimentLabel: "regression-cpu-contention (P95 770 -> 3115 us)",
    negativeControl: "baseline-clean",
    automatedTest: "test_critical_path_zero_double_counting_and_migration",
    status: "VERIFIED",
  },
  {
    id: 7,
    area: "IPC dependency bottlenecks",
    categories: ["IPC_SERVICE_DELAY"],
    mechanism: "COMM:REPLY_MESSAGE, THSEND/THREPLY + Phase A ClockCycles() IPC phase",
    experimentRunId: "regression-ipc-delay",
    experimentLabel: "regression-ipc-delay (P95 813 -> 3438 us)",
    negativeControl: "baseline-clean",
    automatedTest: "test_ipc_delay_diagnosis",
    status: "VERIFIED",
  },
  {
    id: 8,
    area: "Mutex ownership & contention",
    categories: ["MUTEX_CONTENTION"],
    mechanism: "SYNC_MUTEX_UNLOCK -> THREADY owner resolution + THMUTEX max wait",
    experimentRunId: "regression-mutex-pi",
    experimentLabel: "regression-mutex-pi (P95 791 -> 2436 us)",
    negativeControl: "baseline-clean",
    automatedTest: "test_mutex_contention_fail_and_diagnosis",
    status: "VERIFIED",
  },
  {
    id: 9,
    area: "Deadlock detection (wait-for cycle)",
    categories: ["DEADLOCK_CYCLE"],
    mechanism: "DFS on live SYNC_MUTEX_LOCK (sync_p + owner) active wait-for graph",
    experimentRunId: "adv-deadlock-ab-ba",
    experimentLabel: "adv-deadlock-ab-ba & adv-combined-fault",
    negativeControl: "regression-mutex-pi & baseline-clean (NONE)",
    automatedTest: "test_confirmed_circular_wait_for_deadlock_via_sync_mutex_lock",
    status: "VERIFIED",
  },
  {
    id: 10,
    area: "Memory-pressure degradation",
    categories: ["MEMORY_PRESSURE"],
    mechanism: "procnto (pid:1) memory-manager IPC count + direct IPC wait duration",
    experimentRunId: "adv-memory-pressure",
    experimentLabel: "adv-memory-pressure (P95 767 -> 5218 us)",
    negativeControl: "baseline-clean",
    automatedTest: "test_memory_pressure_detection",
    status: "VERIFIED",
  },
  {
    id: 11,
    area: "Interrupt interference",
    categories: ["INTERRUPT_INTERFERENCE"],
    mechanism: "QNX THRUNNING -> THINTR IST duration + device-driver IST (pid > 1) delta",
    experimentRunId: "adv-soak-drift",
    experimentLabel: "QEMU devb-eide IRQ storm (+251 ISTs / +4,879 us) & adv-soak-drift",
    negativeControl: "baseline-clean (findings=[])",
    automatedTest: "test_interrupt_interference_positive_and_negative",
    status: "CLI_QEMU_VERIFIED",
  },
  {
    id: 12,
    area: "Multicore scheduling & migration",
    categories: ["MULTICORE_MIGRATION"],
    mechanism: "Cross-CPU THRUNNING core switches per target thread",
    experimentRunId: "adv-combined-fault",
    experimentLabel: "adv-combined-fault (235 migrations)",
    negativeControl: "baseline-clean (0 alerts)",
    automatedTest: "test_critical_path_zero_double_counting_and_migration",
    status: "VERIFIED",
  },
  {
    id: 13,
    area: "Throughput regression",
    categories: ["THROUGHPUT_REGRESSION"],
    mechanism: "Completed jobs per second (throughput_jps) > 30% drop",
    experimentRunId: "adv-combined-fault",
    experimentLabel: "adv-combined-fault (1610 -> 249 jps)",
    negativeControl: "baseline-clean (0 alerts)",
    automatedTest: "stats_engine.py",
    status: "VERIFIED",
  },
  {
    id: 14,
    area: "Long-duration soak degradation",
    categories: ["SOAK_DEGRADATION"],
    mechanism: "Chronological OLS slope (us/job) + early-third vs late-third median shift",
    experimentRunId: "adv-soak-drift",
    experimentLabel: "adv-soak-drift (+32 us/job) vs 5m43s 30k-job clean soak",
    negativeControl: "5m43s 30,000-job QNX soak (0 misses, +0.001 us/job)",
    automatedTest: "test_soak_degradation_trend_detection",
    status: "VERIFIED",
  },
];

export const VALIDATION_EVIDENCE_SUMMARY = {
  repeatability: {
    trials: 10,
    totalSamples: 1800,
    falseFailCount: 0,
    passCount: 9,
    inconclusiveCount: 1,
    wilson95CiPct: "[0.0%, 27.75%]",
    note: "Trial 4 (+15.77% VM jitter, Mann-Whitney p=0.530) returned INCONCLUSIVE [2], preventing a false CI break.",
  },
  overheadAndInvariant: {
    traceOverheadRange: "0.00% – 7.03%",
    traceOverheadMean: "1.41%",
    overheadCeiling: "25.0%",
    partitionErrorRange: "0.00 – 0.01 us",
    partitionPassRate: "10 / 10 trials",
  },
  soakEndurance: {
    wallClock: "5m 43s (15 x 20s windows)",
    completedJobs: "30,000 / 30,000",
    deadlineMisses: "0 / 30,000 (0.00%)",
    functionalFailures: "0 / 30,000 (0.00%)",
    p50Us: "613.35 us",
    p95Us: "770.29 us",
    p99Us: "910.85 us",
    slopeUsPerJob: "+0.001 us/job",
    memoryStability: "FreeMem 834 MB -> 832 MB (22 procs / 116 threads constant)",
    limitation: "30-min and 60-min endurance campaigns were not executed due to hackathon timeboxing.",
  },
  hardwareAndCi: {
    verifiedVmTarget: "QNX SDP 8.0 x86_64 (procnto-smp-instr, 2-vCPU QEMU/KVM, 2.409 GHz)",
    arm64Build: "Verified cross-compilation via qcc -Vgcc_ntoaarch64le",
    hardwareBlocker: "No physical ARM64/x86 QNX target attached; zero physical hardware WCET guarantees claimed from QEMU/KVM.",
    hostedCiNote: "Hosted GitHub Actions CI verifies unit tests, clean pip install, and frontend build; native QNX execution requires an authorized self-hosted QNX 8.0 runner.",
  },
};

export interface CompetitorRow {
  tool: string;
  role: string;
  strengths: string;
  observedLimitationVsMizan: string;
}

export const COMPETITOR_BENCHMARK_SUMMARY: CompetitorRow[] = [
  {
    tool: "kevscope (OSS QNX 8)",
    role: "Offline .kev analyzer & Perfetto JSON exporter",
    strengths: "Direct binary .kev parsing (no traceprinter step), Perfetto UI tracks, system-wide IPC/mutex blame (29 waits, max 2.182 ms).",
    observedLimitationVsMizan: "Fair same-process compare on regression-mutex-pi returned exit=0 (0 regressions); no live A/B orchestration, no Phase A ClockCycles() separation, no 3-state statistical gate.",
  },
  {
    tool: "qnx-rtcheck (OSS QNX 8)",
    role: "CI traceprinter threshold checker",
    strengths: "Lightweight GitHub Action integration, pure-Python traceprinter parser, JUnit XML & static --svg output.",
    observedLimitationVsMizan: "Evaluates single-build static TOML thresholds on traced runs rather than two-phase A/B statistical diffs with INCONCLUSIVE gating.",
  },
  {
    tool: "QNX System Profiler",
    role: "Commercial/SDP IDE interactive kernel profiler",
    strengths: "Gold-standard deep visual forensic inspection across system processes inside Momentics / VS Code.",
    observedLimitationVsMizan: "Manual interactive GUI tool rather than a headless automated A/B regression gate with Mann-Whitney U + bootstrap CI.",
  },
  {
    tool: "Percepio / Rapita RVS",
    role: "Commercial RTOS trace & certification suites",
    strengths: "Percepio excels on FreeRTOS/Zephyr/Linux TraceRecorder; Rapita RVS provides DO-178C / ISO 26262 certification tooling.",
    observedLimitationVsMizan: "High commercial licensing/setup overhead or non-QNX TraceRecorder focus; Mizan complements them as an MIT QNX 8.0 pre-deployment gate.",
  },
];

export const RTOS_SCOPE_AND_ROADMAP = {
  domains: [
    "Automotive controllers",
    "Robotics & motion control",
    "Industrial automation",
    "Medical devices",
    "Aerospace & telecommunications",
  ],
  supportedToday: {
    platform: "QNX Neutrino SDP 8.0",
    mechanisms: "procnto-smp-instr, ClockCycles(), TraceEvent(), tracelogger -w, traceprinter, qcc",
  },
  futureAdapters: [
    {
      platform: "Linux PREEMPT_RT",
      adapter: "ftrace / perf kernel trace adapter (roadmap — not supported today)",
    },
    {
      platform: "FreeRTOS",
      adapter: "Trace hooks / stream adapter (roadmap — not supported today)",
    },
    {
      platform: "Zephyr RTOS",
      adapter: "CTF tracing adapter (roadmap — not supported today)",
    },
  ],
};
