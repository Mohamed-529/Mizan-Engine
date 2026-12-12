# ChronoGuard — 14-Category Capability Gap Matrix (Live QNX 8.0 Verified)

> **Policy:** Every category below is backed by real QNX 8.0.0 (`procnto-smp-instr`) execution evidence and automated unit tests (`26/26` passing). Where a category has scope boundaries or an external blocker, it is stated explicitly rather than hidden.

| # | Regression Category | Detection Mechanism | Controlled QNX 8.0 Experiment | Live QNX 8.0 Observed Result | Automated Test | Status |
|---|---|---|---|---|---|---|
| 1 | **Deadline violations** | `ClockCycles()` vs contract `deadline_us` (individual & rate) | `regression-ipc-delay`, `external-sensor-app-regression` | `FAIL (exit 1)` — `90/90` misses (`356.5 -> 2750.1 us`) | `test_mutex_contention_fail_and_diagnosis` | **SOLVED & VERIFIED** |
| 2 | **Latency distribution regression** | Mann-Whitney U + seeded bootstrap 95% CI on P95/P99 | `regression-exec-slowdown`, 10x repeatability (`baseline-clean`) | `FAIL` on slowdown (`952.7 -> 2978.8 us`); `0/10` false-positive `FAIL` on identical builds | `test_clean_pass_verdict`, `test_mann_whitney_detects_shift` | **SOLVED & VERIFIED** |
| 3 | **Jitter & periodic instability** | Tail jitter (`P99 - P50`) + `release_jitter_us` (`clock_nanosleep` wake-up delta) | `regression-mutex-pi`, `adv-tail-spike` | `JITTER_REGRESSION` detected (`1481.5 us > 800 us`) | `test_engine.py` | **SOLVED & VERIFIED** |
| 4 | **Rare tail-latency spikes** | Extreme outlier detector (`> max(2*P50, P50 + 5*IQR)` & `> deadline`) with stable median | `adv-tail-spike` (5% spikes to `3.4 ms`, median stable) | `FAIL (exit 1)` — `P95 801.9->880.0 us`, `max=3833.1 us`, `TAIL_SPIKE_OUTLIER` | `test_tail_spike_outlier_detection` | **SOLVED & VERIFIED** |
