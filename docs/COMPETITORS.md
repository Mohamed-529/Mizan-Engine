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
| **Interactive Causal Diff Dashboard + Live QNX Runner** | Eclipse/VS Code GUI | Desktop GUI | Enterprise web portal | External `ui.perfetto.dev` | GitHub Job Summary | **Yes (integrated React telemetry & critical-path timeline UI)** |
| **Licensing & Cost** | Commercial / Non-Commercial SDP | Commercial | Enterprise Commercial | Open-Source | Open-Source | **MIT Open-Source (zero-dependency Python core)** |

---

## 2. Explicit Differentiation vs. Closest Open-Source QNX 8.0 Tools

### vs. `kevscope` (Independently Verified Against Public Repo Docs)
- **What `kevscope` does well:** Zero-dependency Python conversion of `traceprinter` dumps into Perfetto Trace Event JSON (`ui.perfetto.dev`) with CPU tracks, `trace_logf` user events, message-passing flow arrows (`MsgSend` → server → reply), cross-process mutex/IPC priority-inversion `blame`, and `compare` across captures.
- **Where ChronoGuard genuinely differs:** `kevscope` is an **offline trace analyzer** — it does not orchestrate live A/B builds on QNX 8.0, does not separate clean `ClockCycles()` repeated measurement runs (Phase A) from traced runs (Phase B) or gate on measured trace overhead %, does not perform non-parametric statistical gating (Mann-Whitney U + bootstrap 95% CI + CV flakiness guard returning `INCONCLUSIVE` exit code `2`), and does not embed an integrated live A/B runner + zero-double-counting per-job critical-path diff dashboard.

### vs. `qnx-rtcheck` (Independently Verified Against Public Repo Docs)
- **What `qnx-rtcheck` does well:** Runs QNX 8.0 programs in CI (GitHub Actions + QEMU), captures `tracelogger` traces, reconstructs multi-CPU thread states (`THREADY`, `THRUNNING`, `THSEM`, `THMUTEX`) in pure Python, detects priority inversion and lock waits, and outputs JUnit XML plus `--svg` timelines.
- **Where ChronoGuard genuinely differs:** `qnx-rtcheck` evaluates **single-build static timing budgets on a traced run** rather than statistically controlled **two-phase Baseline-vs-Candidate A/B regression diffs**. It does not separate clean `ClockCycles()` measurements from `tracelogger` overhead, does not emit an `INCONCLUSIVE` (`exit 2`) verdict when VM/host jitter produces non-significant shifts (empirically validated in our repeatability trials), does not inject controlled FIFO interference (`cg_interferer`), and does not provide an interactive synchronized-zoom Baseline-vs-Candidate critical-path segment diff UI.

### vs. QNX System Profiler / Percepio / Rapita RVS
- **QNX System Profiler** is the gold standard for manual, deep GUI forensic debugging inside Momentics/VS Code, but is not an automated headless A/B statistical release gate.
- **Percepio Tracealyzer/Detect** targets FreeRTOS/Zephyr/Linux via `TraceRecorder` rather than QNX Neutrino's native microkernel `procnto-smp-instr` + `MsgSend`/`MsgReply` IPC tracing.
- **Rapita RVS** is an enterprise certification suite (DO-178C / ISO 26262) with high licensing/setup cost; ChronoGuard is a lightweight, MIT-licensed, zero-dependency QNX 8.0 developer tool focused on fast pre-deployment regression gating and causal investigation.
