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
