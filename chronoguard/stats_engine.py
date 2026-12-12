"""
ChronoGuard — Statistical Regression Engine.

Implements deterministic, zero-external-dependency non-parametric statistical
comparison for real-time timing distributions:
  - Exact quantiles (P50, P95, P99), IQR, tail jitter, CV
  - Two-sided Mann-Whitney U test (tie-corrected normal approximation)
  - Deterministic seeded bootstrap 95% confidence intervals for P95 and P99 deltas
  - Flakiness / variance guard that flags INCONCLUSIVE rather than guessing PASS/FAIL
"""

from __future__ import annotations

import math
import random
from typing import List, Sequence, Tuple

from .models import DistributionSummary, RegressionComparison, SampleRecord


def percentile(sorted_vals: Sequence[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    n = len(sorted_vals)
    if n == 1:
        return float(sorted_vals[0])
    idx = (p / 100.0) * (n - 1)
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    if lo == hi:
        return float(sorted_vals[lo])
    frac = idx - lo
    return float(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac)


def _spearman_rank_corr(vals: Sequence[float]) -> float:
    """Spearman rank correlation between chronological index 0..n-1 and values."""
    n = len(vals)
    if n < 6:
        return 0.0
    indexed = sorted((v, i) for i, v in enumerate(vals))
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and indexed[j + 1][0] == indexed[i][0]:
            j += 1
        avg_r = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            ranks[indexed[k][1]] = avg_r
        i = j + 1
    mean_x = (n + 1) / 2.0
    mean_y = sum(ranks) / n
    num = sum((idx + 1 - mean_x) * (ranks[idx] - mean_y) for idx in range(n))
    den_x = sum((idx + 1 - mean_x) ** 2 for idx in range(n))
    den_y = sum((r - mean_y) ** 2 for r in ranks)
    denom = math.sqrt(den_x * den_y)
    return (num / denom) if denom > 1e-12 else 0.0


def summarize_samples(samples: Sequence[SampleRecord]) -> DistributionSummary:
    if not samples:
        return DistributionSummary(
            count=0,
            min_us=0.0,
            median_us=0.0,
            mean_us=0.0,
            p95_us=0.0,
            p99_us=0.0,
            max_us=0.0,
            std_us=0.0,
            iqr_us=0.0,
            jitter_us=0.0,
            cv=0.0,
            deadline_misses=0,
            deadline_miss_rate=0.0,
            functional_failures=0,
        )

    vals = sorted(s.total_us for s in samples)
    n = len(vals)
    mean_v = sum(vals) / n
    var_v = sum((x - mean_v) ** 2 for x in vals) / max(1, n - 1)
    std_v = math.sqrt(var_v)
    p25 = percentile(vals, 25.0)
    p50 = percentile(vals, 50.0)
    p75 = percentile(vals, 75.0)
    p95 = percentile(vals, 95.0)
    p99 = percentile(vals, 99.0)
    misses = sum(1 for s in samples if s.deadline_missed)
    func_fails = sum(1 for s in samples if not s.functional_ok)

    # Tail-spike outlier detection: samples exceeding median + max(5*IQR, 500 us) AND > 2x median
    iqr = p75 - p25
    outlier_thresh = max(p50 * 2.0, p50 + max(5.0 * iqr, 500.0))
    tail_outliers = sum(1 for v in vals if v > outlier_thresh)

    # Periodic release jitter P95
    rj_vals = sorted(s.release_jitter_us for s in samples)
    rj_p95 = percentile(rj_vals, 95.0)

    # Soak degradation trend: OLS slope, early-vs-late delta, and Spearman rank correlation
    chron = [s.total_us for s in samples]
    slope = 0.0
    early_late_delta = 0.0
    rank_corr = 0.0
    if n >= 12:
        x_mean = (n - 1) / 2.0
        num = sum((i - x_mean) * (chron[i] - mean_v) for i in range(n))
        den = sum((i - x_mean) ** 2 for i in range(n))
        slope = (num / den) if den > 1e-9 else 0.0
        third = max(1, n // 3)
        early_med = percentile(sorted(chron[:third]), 50.0)
        late_med = percentile(sorted(chron[-third:]), 50.0)
        early_late_delta = late_med - early_med
        rank_corr = _spearman_rank_corr(chron)

    # Effective throughput (jobs per second based on mean job execution + period floor)
    total_exec_s = sum(chron) / 1_000_000.0
    throughput = (n / total_exec_s) if total_exec_s > 1e-6 else 0.0

    return DistributionSummary(
        count=n,
        min_us=round(vals[0], 3),
        median_us=round(p50, 3),
        mean_us=round(mean_v, 3),
        p95_us=round(p95, 3),
        p99_us=round(p99, 3),
        max_us=round(vals[-1], 3),
        std_us=round(std_v, 3),
        iqr_us=round(iqr, 3),
        jitter_us=round(p99 - p50, 3),
        cv=round(std_v / mean_v, 4) if mean_v > 1e-9 else 0.0,
        deadline_misses=misses,
        deadline_miss_rate=round(misses / n, 6),
        functional_failures=func_fails,
        tail_outlier_count=tail_outliers,
        release_jitter_p95_us=round(rj_p95, 3),
        soak_slope_us_per_job=round(slope, 3),
        soak_early_vs_late_delta_us=round(early_late_delta, 3),
        soak_rank_corr=round(rank_corr, 4),
        throughput_jps=round(throughput, 2),
    )


def mann_whitney_u(xs: Sequence[float], ys: Sequence[float]) -> Tuple[float, float]:
    """Two-sided Mann-Whitney U test with tie correction."""
    n1 = len(xs)
    n2 = len(ys)
    if n1 == 0 or n2 == 0:
        return 0.0, 1.0

    combined = [(v, 0) for v in xs] + [(v, 1) for v in ys]
    combined.sort(key=lambda item: item[0])

    n = n1 + n2
    ranks = [0.0] * n
    tie_correction = 0.0
    i = 0
    while i < n:
        j = i
        while j + 1 < n and combined[j + 1][0] == combined[i][0]:
            j += 1
        avg_rank = 0.5 * (i + j) + 1.0
        t = j - i + 1
        if t > 1:
            tie_correction += t * (t * t - 1)
        for k in range(i, j + 1):
            ranks[k] = avg_rank
        i = j + 1

    r1 = sum(ranks[k] for k in range(n) if combined[k][1] == 0)
    u1 = r1 - n1 * (n1 + 1) / 2.0
    u2 = n1 * n2 - u1
    u = min(u1, u2)

    mu = n1 * n2 / 2.0
    denom_term = (n * (n - 1))
    if denom_term <= 0:
        return u, 1.0
    sigma_sq = (n1 * n2 / 12.0) * ((n + 1.0) - tie_correction / denom_term)
    if sigma_sq <= 1e-12:
        return u, 1.0

    # Continuity correction
    z = (abs(u - mu) - 0.5) / math.sqrt(sigma_sq)
    z = max(0.0, z)
    p_value = math.erfc(z / math.sqrt(2.0))
    return round(u, 3), min(1.0, max(0.0, p_value))


def bootstrap_percentile_delta_ci(
    base_vals: Sequence[float],
    cand_vals: Sequence[float],
    p: float,
    resamples: int = 1000,
    seed: int = 42,
) -> Tuple[float, float]:
    """Deterministic seeded bootstrap 95% CI for (cand_P - base_P)."""
    if not base_vals or not cand_vals:
        return 0.0, 0.0
    rng = random.Random(seed)
    n1 = len(base_vals)
    n2 = len(cand_vals)
    deltas: List[float] = []
    for _ in range(resamples):
        b_sample = sorted(base_vals[rng.randrange(n1)] for _ in range(n1))
        c_sample = sorted(cand_vals[rng.randrange(n2)] for _ in range(n2))
        deltas.append(percentile(c_sample, p) - percentile(b_sample, p))
    deltas.sort()
    return round(percentile(deltas, 2.5), 3), round(percentile(deltas, 97.5), 3)


def _pct_delta(base: float, cand: float) -> float:
    if base <= 1e-9:
        return 0.0 if cand <= 1e-9 else 100.0
    return round(((cand - base) / base) * 100.0, 2)


def compare_distributions(
    baseline_samples: Sequence[SampleRecord],
    candidate_samples: Sequence[SampleRecord],
    alpha: float = 0.05,
) -> RegressionComparison:
    base_sum = summarize_samples(baseline_samples)
    cand_sum = summarize_samples(candidate_samples)

    base_totals = [s.total_us for s in baseline_samples]
    cand_totals = [s.total_us for s in candidate_samples]

    u_stat, p_val = mann_whitney_u(base_totals, cand_totals)
    p95_lo, p95_hi = bootstrap_percentile_delta_ci(base_totals, cand_totals, 95.0)
    p99_lo, p99_hi = bootstrap_percentile_delta_ci(base_totals, cand_totals, 99.0)

    # Phase-level P95 deltas from ClockCycles() instrumentation
    b_mutex = sorted(s.mutex_wait_us for s in baseline_samples)
    c_mutex = sorted(s.mutex_wait_us for s in candidate_samples)
    b_ipc = sorted(s.ipc_us for s in baseline_samples)
    c_ipc = sorted(s.ipc_us for s in candidate_samples)
    b_comp = sorted(s.compute_us for s in baseline_samples)
    c_comp = sorted(s.compute_us for s in candidate_samples)

    return RegressionComparison(
        baseline=base_sum,
        candidate=cand_sum,
        median_delta_us=round(cand_sum.median_us - base_sum.median_us, 3),
        median_delta_pct=_pct_delta(base_sum.median_us, cand_sum.median_us),
        p95_delta_us=round(cand_sum.p95_us - base_sum.p95_us, 3),
        p95_delta_pct=_pct_delta(base_sum.p95_us, cand_sum.p95_us),
        p99_delta_us=round(cand_sum.p99_us - base_sum.p99_us, 3),
        p99_delta_pct=_pct_delta(base_sum.p99_us, cand_sum.p99_us),
        jitter_delta_us=round(cand_sum.jitter_us - base_sum.jitter_us, 3),
        p95_ci_low_us=p95_lo,
        p95_ci_high_us=p95_hi,
        p99_ci_low_us=p99_lo,
        p99_ci_high_us=p99_hi,
        mann_whitney_u=u_stat,
        p_value=round(p_val, 8),
        statistically_significant=(p_val < alpha),
        mutex_wait_p95_delta_us=round(percentile(c_mutex, 95.0) - percentile(b_mutex, 95.0), 3),
        ipc_p95_delta_us=round(percentile(c_ipc, 95.0) - percentile(b_ipc, 95.0), 3),
        compute_p95_delta_us=round(percentile(c_comp, 95.0) - percentile(b_comp, 95.0), 3),
    )
