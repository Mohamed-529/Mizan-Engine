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
