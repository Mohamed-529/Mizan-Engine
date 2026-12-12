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
