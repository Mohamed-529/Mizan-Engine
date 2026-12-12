# ChronoGuard — Technical Validation & Competitor Differentiation

> **Status:** **10/10 Mandatory Technical Feasibility Gate VERIFIED** on real QNX SDP 8.0 (`QNX noname 8.0.0 x86pc x86_64`, `procnto-smp-instr`, KVM hardware acceleration). Zero simulated results.

---

## 1. Mandatory 10-Item Technical Feasibility Gate (`10/10 PASSED`)

| # | Feasibility Check | Status | Verified Evidence (2026-12-13) |
|---|---|---|---|
| 1 | QNX SDP 8.0 installed & licence activated | **VERIFIED** | `com.qnx.qnx800` installed at `/opt/qnx/qnx800` (3.2 GB); non-commercial QNX Everywhere license deployed (`[REDACTED]`); `qcc` 12.2.0, `traceprinter`, `mkqnximage` verified |
| 2 | Actual QNX 8.0 target booted | **VERIFIED** | `mkqnximage --type=qemu --arch=x86_64 --proc=procnto-smp-instr --cpu=2 --ram=1G` booted under `/dev/kvm`; `uname -a`: `QNX noname 8.0.0 2026/10/30-09:10:05EDT x86pc x86_64` |
| 3 | C/C++ application cross-compiled with `qcc` | **VERIFIED** | `qcc -Vgcc_ntox86_64 -O2` compiled `cg_workload` (19 KB ELF x86-64 `ldqnx-64.so.2`) and `cg_interferer` (13 KB ELF) with zero warnings |
| 4 | Remote deployment and execution working | **VERIFIED** | Passwordless SSH/SCP (`ed25519`, port `2222`) deployed and executed binaries on live QNX 8.0 target |
| 5 | Native timing measurements collected | **VERIFIED** | `ClockCycles()` + `SYSPAGE_ENTRY(qtime)->cycles_per_sec` (`2,408,837,315 Hz`) collected baseline (`544-554 us`) and candidate (`2165-3299 us`) samples with `functional_ok=1` |
| 6 | Real `.kev` kernel trace captured | **VERIFIED** | `/system/bin/tracelogger -w -s 2 -f /dev/shmem/cg_test.kev` captured 462 KB real kernel trace with `TraceEvent(_NTO_TRACE_INSERTSUSEREVENT)` job markers |
| 7 | Trace events successfully parsed | **VERIFIED** | `traceprinter` decoded 29,569 lines (1.6 MB); `chronoguard.trace_parser` parsed 12,641 kernel events (`30/30` `USREVENT` jobs, `integrity_ok=True`, 0 drops) |
| 8 | Baseline vs candidate regression detected | **VERIFIED** | `STATUS: FAIL (exit_code=1)` — Baseline P95 `678.1 us` vs Candidate P95 `2685.0 us` (`+296.0%`, 95% CI `[+1740.6, +2633.3] us`, Mann-Whitney `p=5.32e-03`, `3/30` deadline misses) |
| 9 | At least one failure correctly diagnosed using trace evidence | **VERIFIED** | Deterministic causal engine diagnosed `DEADLINE_VIOLATION` + `MUTEX_CONTENTION` (`THMUTEX` max `2189.2 us`, `25` priority-inversion events: `pid=774166 tid=1 prio=30` blocked while `tid=3 prio=15` ran on `CPU:01`) |
| 10 | Equivalent existing competitor workflow ruled out | **VERIFIED** | See Section 2 Differentiation Matrix below |

---

## 2. Competitor & Prior-Art Differentiation Matrix (Gate #10)

| Capability | QNX System Profiler (Momentics / VS Code) | Percepio Tracealyzer / Detect | Rapita RVS (RapiTime / RapiTask) | `kevscope` & `qnx-rtcheck` (Open-Source QNX 8) | **ChronoGuard** |
|---|---|---|---|---|---|
| **QNX 8.0 Native Kernel Tracing (`tracelogger` / `traceprinter` / `TraceEvent`)** | Yes | No (`TraceRecorder` library) | Partial (compiler instrumentation) | Yes | **Yes** |
| **Headless CI/CD Quality Gate (`PASS` / `FAIL` / `INCONCLUSIVE`)** | No (GUI-centric) | Commercial (`Detect`) | Enterprise commercial | Partial (`PASS`/`FAIL` static rules; no `INCONCLUSIVE` flakiness guard) | **Yes (3-state gate + JUnit XML + JSON/MD forensic bundle)** |
| **Automated Live A/B Build Orchestration (Baseline vs Candidate on QNX 8)** | No | No | Yes (enterprise) | No (passive post-processor of pre-captured trace files) | **Yes (deploys & executes both builds on real QNX 8 target)** |
| **Controlled Workload & Interference Injection (CPU / Mutex / IPC)** | No | No | Partial | No | **Yes (native QNX C interferer + reproducible profiles)** |
| **Statistical Regression Engine (Repeated Runs, Warm-Up, Bootstrap CI, Mann-Whitney, Tail P95/P99)** | No | Threshold rules only | WCET tracking | Single-run metric diff / fixed thresholds | **Yes (prevents false regressions on VM/target jitter; returns `INCONCLUSIVE` on high variance)** |
| **Separate Measurement vs Diagnostic Trace Runs (Overhead Control)** | Manual | No | N/A | No (analyzes single traced run) | **Yes (clean `ClockCycles()` measurement pass + instrumented `tracelogger -w` diagnostic pass + measured overhead check)** |
| **Deterministic Causal Attribution Engine (Evidence-Backed 6 Failure Categories)** | Manual visual inspection | Anomaly alerts | Timing hotspots | Flags isolated events (`blame`) | **Yes (correlates `USREVENT` job boundaries with `THREADY`/`THRUNNING`/`THSEND`/`THREPLY`/`THMUTEX` deltas between Baseline & Candidate; outputs `INCONCLUSIVE` if evidence is missing)** |
| **Zero-LLM Deterministic Core + Independently Usable on Any User QNX Binary** | N/A | Commercial | Commercial | Trace-only | **Yes (open-source, MIT, CLI + React forensic dashboard)** |
