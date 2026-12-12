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

