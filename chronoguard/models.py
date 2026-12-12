"""
ChronoGuard — Core Data Models & Contract Schema.
All engineering verdicts are strictly deterministic: PASS, FAIL, or INCONCLUSIVE.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class GateStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    INCONCLUSIVE = "INCONCLUSIVE"

    @property
    def exit_code(self) -> int:
        if self is GateStatus.PASS:
            return 0
        if self is GateStatus.FAIL:
            return 1
        return 2  # Distinct non-zero CI code for INCONCLUSIVE


class FailureCategory(str, Enum):
    DEADLINE_VIOLATION = "DEADLINE_VIOLATION"
    LATENCY_REGRESSION = "LATENCY_REGRESSION"
    JITTER_REGRESSION = "JITTER_REGRESSION"
    TAIL_SPIKE_OUTLIER = "TAIL_SPIKE_OUTLIER"
    MUTEX_CONTENTION = "MUTEX_CONTENTION"
    PRIORITY_INVERSION = "PRIORITY_INVERSION"
    TRANSITIVE_PRIORITY_INVERSION = "TRANSITIVE_PRIORITY_INVERSION"
    IPC_SERVICE_DELAY = "IPC_SERVICE_DELAY"
    CPU_CONTENTION = "CPU_CONTENTION"
    SCHEDULING_DELAY = "SCHEDULING_DELAY"
    EXECUTION_SLOWDOWN = "EXECUTION_SLOWDOWN"
    DEADLOCK_CYCLE = "DEADLOCK_CYCLE"
    MEMORY_PRESSURE = "MEMORY_PRESSURE"
    INTERRUPT_INTERFERENCE = "INTERRUPT_INTERFERENCE"
    MULTICORE_MIGRATION = "MULTICORE_MIGRATION"
    THROUGHPUT_REGRESSION = "THROUGHPUT_REGRESSION"
    SOAK_DEGRADATION = "SOAK_DEGRADATION"
    INCONCLUSIVE = "INCONCLUSIVE"


@dataclass
class TimingContract:
    name: str = "default-qnx-contract"
    deadline_us: float = 2500.0
    max_p95_us: float = 2000.0
    max_p99_us: float = 2400.0
    max_jitter_us: float = 800.0
    max_deadline_miss_rate: float = 0.0
    max_p95_regression_pct: float = 15.0
    max_p99_regression_pct: float = 20.0
    min_effect_us: float = 50.0
    alpha: float = 0.05
    max_baseline_cv: float = 0.35
    max_trace_overhead_pct: float = 25.0
    min_samples_per_run: int = 30
    runs: int = 3
    warmup: int = 10
    iterations: int = 60
    period_us: int = 10000

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TimingContract":
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid}
        return cls(**filtered)


@dataclass
class SampleRecord:
    job_id: int
    total_us: float
    mutex_wait_us: float = 0.0
    ipc_us: float = 0.0
    compute_us: float = 0.0
    deadline_us: float = 0.0
    deadline_missed: bool = False
    functional_ok: bool = True
    release_jitter_us: float = 0.0


@dataclass
class DistributionSummary:
    count: int
    min_us: float
    median_us: float
    mean_us: float
    p95_us: float
    p99_us: float
    max_us: float
    std_us: float
    iqr_us: float
    jitter_us: float  # P99 - P50 tail jitter
    cv: float         # Coefficient of variation (std / mean)
    deadline_misses: int
    deadline_miss_rate: float
    functional_failures: int
    tail_outlier_count: int = 0
    release_jitter_p95_us: float = 0.0
    soak_slope_us_per_job: float = 0.0
    soak_early_vs_late_delta_us: float = 0.0
    soak_rank_corr: float = 0.0
    throughput_jps: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TraceEvidenceItem:
    timestamp_us: float
    cpu: int
    event_class: str
    event_name: str
    pid: Optional[int]
    tid: Optional[int]
    detail: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TraceSummary:
    trace_file: str
    total_events: int
    duration_us: float
    cycles_per_sec: int
    target_pid: Optional[int]
    thread_names: Dict[str, str] = field(default_factory=dict)
    # Per-state aggregated durations (microseconds) for the target process/main thread
    ready_wait_total_us: float = 0.0
    ready_wait_max_us: float = 0.0
    ready_wait_count: int = 0
    running_total_us: float = 0.0
    ipc_send_reply_total_us: float = 0.0
    ipc_send_reply_max_us: float = 0.0
    ipc_send_reply_count: int = 0
    mutex_block_total_us: float = 0.0
    mutex_block_max_us: float = 0.0
    mutex_block_count: int = 0
    preemption_count: int = 0
    priority_inversion_events: int = 0
    usr_job_starts: int = 0
    usr_job_ends: int = 0
    integrity_ok: bool = True
    integrity_warnings: List[str] = field(default_factory=list)
    key_evidence: List[TraceEvidenceItem] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        return d


@dataclass
class CausalFinding:
    category: FailureCategory
    severity: str  # "CRITICAL", "HIGH", "MEDIUM", "INFO"
    confidence: float  # 0.0 to 1.0
    summary: str
    delta_description: str
    evidence_metrics: Dict[str, Any] = field(default_factory=dict)
    trace_evidence: List[TraceEvidenceItem] = field(default_factory=list)
    recommendation: str = ""

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["category"] = self.category.value
        return d


@dataclass
class RegressionComparison:
    baseline: DistributionSummary
    candidate: DistributionSummary
    median_delta_us: float
    median_delta_pct: float
    p95_delta_us: float
    p95_delta_pct: float
    p99_delta_us: float
    p99_delta_pct: float
    jitter_delta_us: float
    p95_ci_low_us: float
    p95_ci_high_us: float
    p99_ci_low_us: float
    p99_ci_high_us: float
    mann_whitney_u: float
    p_value: float
    statistically_significant: bool
    # Sub-phase deltas from native ClockCycles() breakdown (when available)
    mutex_wait_p95_delta_us: float = 0.0
    ipc_p95_delta_us: float = 0.0
    compute_p95_delta_us: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class EnvironmentFingerprint:
    target_host: str
    target_uname: str
    qnx_version: str
    cycles_per_sec: int
    cpu_count: int
    is_virtualized: bool
    timestamp_utc: str
    baseline_binary_sha256: str = ""
    candidate_binary_sha256: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class GateVerdict:
    status: GateStatus
    exit_code: int
    reasons: List[str]
    contract: TimingContract
    environment: EnvironmentFingerprint
    comparison: RegressionComparison
    baseline_trace: Optional[TraceSummary]
    candidate_trace: Optional[TraceSummary]
    trace_overhead_pct: Optional[float]
    findings: List[CausalFinding]
    run_id: str
    critical_path_diff: Optional[Dict[str, Any]] = None
    causal_graph_diff: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["status"] = self.status.value
        d["findings"] = [f.to_dict() for f in self.findings]
        return d
