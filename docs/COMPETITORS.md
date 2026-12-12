# ChronoGuard — Competitor & Prior-Art Differentiation Analysis

> **Verification Standard:** All competitor capabilities below were checked against official documentation and public repositories (QNX SDP 8.0 docs, Percepio, Rapita Systems, and open-source QNX 8.0 tools `kevscope` and `qnx-rtcheck`) prior to finalizing ChronoGuard's scope.

---

## 1. Detailed Capability Comparison Matrix

| Capability | QNX System Profiler (Momentics / VS Code) | Percepio Tracealyzer / Detect | Rapita RVS (RapiTime / RapiTask) | `kevscope` (Open-Source QNX 8) | `qnx-rtcheck` (Open-Source QNX 8) | **ChronoGuard** |
|---|---|---|---|---|---|---|
| **Target OS Focus** | QNX Neutrino RTOS | FreeRTOS, Zephyr, ThreadX, SafeRTOS, Linux | Platform-agnostic (automotive/aerospace) | QNX 8.0 | QNX 8.0 | **QNX 8.0** |
| **Native `tracelogger` + `traceprinter` + `TraceEvent`** | Yes | No (`TraceRecorder` C library) | Partial (compiler instrumentation) | Yes | Yes | **Yes** |
| **Live Automated A/B Deployment & Execution on QNX 8** | No (manual capture) | No | Yes (enterprise harness) | No (passive offline `.txt` analyzer) | Partial (CI script invokes test, static check) | **Yes (built-in SSH/SCP orchestrator for any QNX binary)** |
| **Controlled Interference / Fault Injection (`cg_interferer`)** | No | No | Partial | No | No | **Yes (native FIFO CPU contention generator)** |
| **Two-Phase Overhead Control (Clean `ClockCycles()` vs Traced Run)** | Manual | No | N/A | No (single traced run only) | No (single traced run only) | **Yes (measures and gates diagnostic trace overhead %)** |
| **Statistical Regression Gating (Mann-Whitney U + Bootstrap 95% CI + CV Guard)** | No | Threshold rules | WCET bounds | Single-run metric diff (`compare`) | Static TOML thresholds only | **Yes (prevents false regressions on noisy/VM targets)** |
| **3-State Release Gate (`PASS` / `FAIL` / `INCONCLUSIVE`)** | No | `PASS`/`FAIL` | `PASS`/`FAIL` | `PASS`/`FAIL` (`exit 1`) | `PASS`/`FAIL` (JUnit XML) | **Yes (`0`=PASS, `1`=FAIL, `2`=INCONCLUSIVE + JUnit/JSON/MD)** |
| **Per-Job Critical-Path Reconstruction & Zero Double-Counting Diff** | Manual visual inspection | Task timeline | WCET path | Event list / Perfetto export (`blame`) | Summary table | **Yes (exact contiguous state partition + Baseline-vs-Candidate segment diff)** |
