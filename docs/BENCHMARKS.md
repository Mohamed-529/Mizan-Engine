# ChronoGuard — Real QNX 8.0 Benchmark Results

> **Target Environment:** `QNX noname 8.0.0 2026/10/30-09:10:05EDT x86pc x86_64`, `procnto-smp-instr`, 2 vCPUs under hardware `/dev/kvm`, `cycles_per_sec = 2,408,837,315 Hz` (`2.409 GHz`).
> **Disclosure:** All measurements below were collected on a virtualized QEMU/KVM QNX 8.0 target. Virtualized targets validate relative A/B regression detection, QNX kernel scheduling/tracing mechanics, and CI quality gates, but do **not** establish physical automotive hardware WCET certification guarantees.

---

## 1. Controlled Regression Detection & Causal Attribution Suite (6 Live Scenarios)

Each scenario ran **2 clean runs × 45 measured jobs (+10 warmup)** per build (**180 clean `ClockCycles()` samples/scenario**) plus dedicated Phase B `/system/bin/tracelogger -w` captures for both Baseline and Candidate. **Functional correctness (`functional_ok`) was `100%` across all 6 scenarios.**

| Scenario | Build Type | Gate Verdict (Exit) | Baseline P95 (us) | Candidate P95 (us) | Delta (%) | Deadline Misses (>2500 us) | Primary Causal Findings | Zero Double-Count Check |
|---|---|---|---:|---:|---:|---:|---|---|
| `baseline-clean` | Reference | **PASS (`0`)** | 700.1 | 737.8 | +5.4% | 0 / 90 | None | `PASS` |
| `regression-mutex-pi` | Reference | **FAIL (`1`)** | 754.7 | 2812.4 | +272.7% | >0 / 90 | `DEADLINE_VIOLATION`, `MUTEX_CONTENTION`, `CPU_CONTENTION` | `PASS` |
| `regression-ipc-delay` | Reference | **FAIL (`1`)** | 752.6 | 3345.9 | +344.6% | >0 / 90 | `DEADLINE_VIOLATION`, `IPC_SERVICE_DELAY` | `PASS` |
| `regression-exec-slowdown` | Reference | **FAIL (`1`)** | 952.7 | 2978.8 | +212.7% | >0 / 90 | `DEADLINE_VIOLATION`, `EXECUTION_SLOWDOWN` | `PASS` |
| `regression-cpu-contention` | Reference | **FAIL (`1`)** | 739.9 | 4032.4 | +445.0% | >0 / 90 | `DEADLINE_VIOLATION`, `SCHEDULING_DELAY`, `CPU_CONTENTION` | `PASS` |
| `external-sensor-app-regression` | Independent User C Binary | **FAIL (`1`)** | 356.5 | 2750.1 | +671.4% | 90 / 90 | `DEADLINE_VIOLATION`, `EXECUTION_SLOWDOWN` | `PASS` |

- **Observed True-Positive Detection Rate (known injected regressions):** `5 / 5` (`100%`)
- **Observed False-Negative Rate:** `0 / 5` (`0%`)

---

## 2. Identical-Build Repeatability & False-Positive Evaluation (10 Trials, 1,800 Real Samples)

Ten consecutive identical-build (`baseline` vs. `baseline`) experiments were executed on live QNX 8.0 (`2 runs × 45 jobs = 90` baseline + `90` candidate samples per trial; **1,800 total samples**):

| Trial | Verdict | Baseline P95 (us) | Candidate P95 (us) | P95 Delta (%) | Mann-Whitney $p$-value | Baseline CV | Measured Trace Overhead (%) | Zero Double-Count |
|---:|---|---:|---:|---:|---:|---:|---:|---|
| 1 | `PASS` | 690.5 | 747.9 | +8.30% | `0.0775` | 0.0902 | 0.00% | `True` |
| 2 | `PASS` | 756.7 | 719.8 | -4.87% | `0.1153` | 0.1451 | 0.00% | `True` |
| 3 | `PASS` | 764.6 | 726.1 | -5.03% | `0.9760` | 0.1353 | 2.99% | `True` |
| 4 | `INCONCLUSIVE` | 600.5 | 695.2 | +15.77% | `0.5300` | 0.0556 | 3.39% | `True` |
| 5 | `PASS` | 655.9 | 703.5 | +7.25% | `0.7869` | 0.0895 | 0.00% | `True` |
| 6 | `PASS` | 562.8 | 609.5 | +8.30% | `0.0041` | 0.0389 | 0.13% | `True` |
| 7 | `PASS` | 611.8 | 611.7 | -0.01% | `0.9909` | 0.0592 | 7.03% | `True` |
| 8 | `PASS` | 799.6 | 749.5 | -6.27% | `0.0469` | 0.1167 | 0.00% | `True` |
| 9 | `PASS` | 650.6 | 630.9 | -3.03% | `0.4415` | 0.0830 | 0.00% | `True` |
| 10 | `PASS` | 588.9 | 602.7 | +2.34% | `0.0029` | 0.0567 | 0.54% | `True` |

### Key Benchmark Findings
1. **False-Positive (`FAIL`) Rate:** **`0 / 10` (`0.0%`, Wilson 95% CI `[0.0%, 27.75%]`)**. While `0/10` is a strong initial result, the wide upper bound (`27.75%`) reflects the finite sample size ($N=10$ trials); bounding the true false-positive rate strictly below `5%` at 95% confidence requires a larger campaign ($N \ge 75$ trials).
2. **Value of the 3-State Gate (Trial 4):** On Trial 4, QEMU host jitter caused an observed `+15.77%` P95 shift (exceeding the `15%` contract threshold), **but** the Mann-Whitney U test showed `p = 0.5300 >= 0.05` (not statistically significant). A naive threshold checker would have falsely failed the CI build; ChronoGuard correctly returned **`INCONCLUSIVE` (exit code `2`)**.
3. **Diagnostic Trace Overhead (`tracelogger -w`):** `0.00% – 7.03%` (mean `1.41%`, well within the `25.0%` guard threshold).
4. **Critical-Path Partition Integrity:** `10 / 10` (`100%`) trials satisfied the zero double-counting invariant (`accounting_error_us <= 0.1 us`).
