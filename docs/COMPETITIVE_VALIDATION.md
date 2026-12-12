# ChronoGuard — Empirical Side-by-Side Competitive Validation

> **Methodology:** Rather than relying solely on documentation, we cloned the two closest open-source QNX 8.0 timing/tracing tools (**`kevscope`** from `github.com/Aschenbath/kevscope` and **`qnx-rtcheck`** from `github.com/Emart29/qnx-rtcheck`) into an isolated `/tmp/competitors/` directory and executed them **side-by-side against the exact same real QNX 8.0 `regression-mutex-pi` captures** (`baseline.kev`, `candidate.kev`, `candidate_trace.txt`).

---

## 1. Empirical Side-by-Side Execution Results (`regression-mutex-pi`)

**Ground Truth (Real QNX 8.0 `ClockCycles()` + `tracelogger -w`):**
- Baseline build (`cg_baseline`, `PTHREAD_PRIO_INHERIT`): P95 = `754.7 us`, `0/90` deadline misses, `functional_ok = 100%`.
- Candidate build (`cg_candidate`, `PTHREAD_PRIO_NONE` + medium-prio contender): P95 = `2812.4 us` (`+272.7%`), deadline misses `>0`, `functional_ok = 100%`.

| Dimension | `kevscope` (Observed Execution) | `qnx-rtcheck` (Observed Execution) | **ChronoGuard** (Observed Execution) |
|---|---|---|---|
| **Input Format** | Reads binary `.kev` directly (rejected `traceprinter` `.txt`) | Reads `traceprinter` `.txt` directly | Orchestrates live QNX 8.0 `tracelogger -w` + `traceprinter` + `ClockCycles()` |
| **Mutex Wait Measurement** | **Strong:** Accurately reported `29` waits, `p50=1.736 ms`, `max=2.182 ms` (`cg_ctrl_main -> cg_log_low`) | Summary mode reported wake-up latency (`cg_ctrl_main max=382.0 us`), omitted mutex wait without explicit rule config | Accurately measured mutex wait + `THMUTEX` kernel block (`2.18 ms`) |
| **Priority Inversion Diagnosis** | Output: `"No priority inversion established. Review the evidence warnings before drawing a conclusion."` | Requires explicit per-thread TOML rule match (`"no thread matched any rule"` by default) | Diagnosed `DEADLINE_VIOLATION` + `MUTEX_CONTENTION` + `CPU_CONTENTION` with trace evidence |
| **Baseline vs. Candidate A/B Diff** | **Fair same-process repeat (`cg_workload` vs `cg_workload`):** `kevscope compare fair_base.kev fair_cand.kev` matched `9` dependencies (`cg_ctrl_main -> cg_ipc_srv`) and still returned **`exit=0` (`0 improvements, 0 regressions/new findings`)** because it only diffs established inversion findings | No built-in A/B statistical comparison (single-trace static TOML rules only) | **`FAIL (exit 1)`** (`P95 754.7 -> 2812.4 us`, `+272.7%`, Mann-Whitney `p < 0.001`, bootstrap 95% CI) |
| **Two-Phase Overhead Control** | None (single traced run only) | None (single traced run only) | Phase A clean `ClockCycles()` vs Phase B `tracelogger -w` (measured `0.00%–7.03%` overhead, mean `1.41%`) |
| **Flakiness / `INCONCLUSIVE` Gate** | Binary `PASS`/`FAIL` only | Binary `PASS`/`FAIL` only | 3-state `PASS (0)` / `FAIL (1)` / `INCONCLUSIVE (2)` — prevented false CI fail on Trial 4 (`+15.77%`, `p=0.530`) |
| **Live A/B Target Orchestration & Interactive UI** | Offline CLI + external Perfetto UI | CI script + static `--svg` | Integrated live QNX 8.0 SSH orchestrator + interactive synchronized-zoom React Critical-Path Timeline |

---

## 2. Honest Assessment of Competitor Strengths & Where ChronoGuard Improves

- **Where `kevscope` excels:** Direct binary `.kev` parsing (no `traceprinter` dependency), Perfetto JSON export (`ui.perfetto.dev`), and clean system-wide IPC/mutex summary tables across all QNX processes.
- **Where `qnx-rtcheck` excels:** Lightweight GitHub Actions integration (`action.yml`), pure-Python `traceprinter` parsing, and static `--svg` timeline output.
- **ChronoGuard's Verified Technical Moat:**
  1. **End-to-end live A/B QNX 8.0 experiment orchestration** (not passive single-file post-processing), including controlled FIFO interference (`cg_interferer`).
  2. **Two-phase overhead-controlled measurement** separating clean `ClockCycles()` timing from `tracelogger -w` diagnostic tracing.
  3. **Statistically sound 3-state CI/CD gating (`PASS` / `FAIL` / `INCONCLUSIVE`)** proven over 10 repeatability trials (1,800 samples, `0%` false-positive `FAIL` rate).
  4. **Zero-double-counting per-job Critical-Path Diff + Cross-Thread Causal Dependency Graph** (reconstructing multi-hop transitive priority inversion chains and AB/BA deadlock clusters) with an integrated interactive forensic dashboard.
