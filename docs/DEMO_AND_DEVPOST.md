# ChronoGuard — 3-Minute Demo Script & Devpost Submission

---

## Part 1: 3-Minute Live Demo Script

### 0:00 – 0:30 | The Problem ("Correct Output Is Not Enough")
- **Say:** *"In safety-critical QNX automotive, robotics, and medical systems, a build can pass 100% of functional tests and still miss a hard real-time deadline due to a dropped `PTHREAD_PRIO_INHERIT` flag, a slow `MsgSend`/`MsgReply` IPC server, memory-manager churn, or SMP CPU contention."*
- **Show:** `chronoguard health` connected live to `QNX noname 8.0.0 x86pc x86_64` (`procnto-smp-instr`, 2-core KVM).

### 0:30 – 1:15 | Live QNX 8.0 A/B Execution, 3-State Gate & Fair Competitor Proof
- **Show:** ChronoGuard Dashboard (`http://127.0.0.1:8080`) showing **QNX 8.0 Target Online** and verified real QNX 8.0 runs (`baseline-clean` = `PASS`, injected regressions + independent external C sensor app = `FAIL`).
- **Highlight:**
  - `Functional Failures: 0` across every failing build.
  - **Two-phase overhead-controlled protocol** (clean `ClockCycles()` Phase A vs `tracelogger -w` Phase B; mean trace overhead `1.41%`).
  - **3-state `PASS` / `FAIL` / `INCONCLUSIVE` gate:** Across 10 identical-build repeatability trials (1,800 samples), ChronoGuard had **0/10 false-positive `FAIL`s** — catching non-significant QEMU jitter (`+15.77%`, `p=0.530`) as `INCONCLUSIVE (exit 2)` instead of breaking CI.
  - **Empirical competitor validation:** Side-by-side execution against `kevscope` and `qnx-rtcheck` on identical QNX 8.0 traces demonstrates why integrated live A/B statistical gating + causal diffing goes beyond offline trace viewers and static single-run rules.

### 1:15 – 2:25 | Core Innovation: Zero-Double-Counting Critical-Path Timeline & Multi-Hop Causal Graph
- **Show:** Interactive Baseline vs. Candidate Critical-Path Timeline (`Partition invariant: VERIFIED`, `accounting_error <= 0.01 us`). Click a Candidate blocking segment to reveal exact QNX `traceprinter` timestamps, CPU, event (`THMUTEX` / `THREPLY`), and `PID:TID`.
- **Show:** Multi-hop **Cross-Thread Causal Dependency Reconstruction** (`adv-transitive-pi`): instead of stopping at *"IPC delay"*, ChronoGuard traces **through** the QNX IPC server (`tid=2`) to the underlying low-priority mutex owner (`tid=3, prio=15`), emitting a `DIRECTLY_OBSERVED` `TRANSITIVE_PRIORITY_INVERSION` chain.

### 2:25 – 3:00 | Independent Usability, Portability & Multi-RTOS Future Vision
- **Show:** Custom external QNX C binary (`ext_sensor_baseline` vs `ext_sensor_candidate`), verified `aarch64le` ARM64 cross-compilation for Raspberry Pi 4 / embedded targets, and `.github/workflows/chronoguard-ci.yml`.
- **Close:** *"ChronoGuard is MIT-licensed, zero-dependency Python, verified on real QNX 8.0 today — and its modular trace-adapter architecture is designed to expand cleanly to **Linux RT (`PREEMPT_RT` / `ftrace`)**, **FreeRTOS (`TraceRecorder`)**, and **Zephyr (`CTF` tracing)**, bringing deterministic real-time regression gating to the entire embedded ecosystem."*

---

## Part 2: Devpost Submission Draft

### Tagline
**Correct output is not enough. Correct timing matters.**

### Inspiration
Functional tests verify *what* a real-time system computes, not *when* it finishes. On QNX Neutrino, a single priority-inversion chain across an IPC server, an unpinned SMP contender, or hot-loop `mmap` pressure can silently violate hard deadlines while every functional assertion still passes. Manual GUI profiling cannot gate pull requests, and single-run threshold checks flake on virtualized CI targets.

### What It Does
**ChronoGuard** is a QNX-8.0-native real-time regression and causal intelligence engine:
1. **Live A/B Orchestration on QNX 8.0:** Deploys and executes Baseline vs. Candidate binaries (built-in or any user QNX C/C++ binary) over SSH/SCP with optional controlled FIFO interference (`cg_interferer`).
2. **Two-Phase Overhead-Controlled Measurement:** Separates clean repeated `ClockCycles()` timing (Phase A) from `/system/bin/tracelogger -w` + `TraceEvent()` kernel tracing (Phase B), measuring and gating diagnostic trace overhead.
3. **3-State Statistical Release Gate (`PASS` / `FAIL` / `INCONCLUSIVE`):** Uses Mann-Whitney U, seeded bootstrap 95% CIs, and CV flakiness guards so noisy targets return `INCONCLUSIVE (exit 2)` rather than false CI failures.
4. **Per-Job Critical-Path Diff & Cross-Thread Causal Dependency Graph:** Partitions every job into mutually exclusive kernel states (`ON_CPU`, `READY`, `MUTEX_WAIT`, `IPC_WAIT`) with **zero double-counting** (`accounting_error <= 0.1 us`) and reconstructs multi-hop cross-thread causal chains (`DIRECTLY_OBSERVED` vs `INFERRED` vs `UNKNOWN`), including transitive priority inversion (`Control -> IPC Server -> Mutex -> Low-Prio Owner`) and simultaneous deadlock clusters — with zero LLM dependency in the decision core.

### Empirical Validation Highlights
- **Real QNX 8.0 Execution (`procnto-smp-instr`, 2-core KVM):** 14-category detection matrix verified across controlled QNX 8.0 workloads and an independent external QNX C sensor-fusion binary.
- **10-Trial Repeatability Benchmark (1,800 Real Samples):** `0/10` false-positive `FAIL` rate (`9 PASS`, `1 INCONCLUSIVE` on non-significant `p=0.530` jitter), `1.41%` mean trace overhead, `10/10` zero double-counting verified.
- **Empirical Competitor Validation:** Side-by-side execution against `kevscope` and `qnx-rtcheck` on identical QNX 8.0 captures.
- **Portability & Security:** Cross-compiled for both `x86_64` and `aarch64le` (ARM64), loopback-only API by default, remote command-injection & path-traversal hardened, `26/26` automated tests passing.

### What's Next (Multi-RTOS Expansion Vision)
Because ChronoGuard separates its **target trace adapter** (`traceprinter` → normalized kernel events) from its **statistical gate**, **critical-path reconstructor**, and **causal dependency graph**, the exact same deterministic engine will expand to:
- **Linux RT (`PREEMPT_RT`)** via `ftrace` / `perf sched` adapters
- **Zephyr RTOS** via Common Trace Format (`CTF`) adapters
- **FreeRTOS** via `TraceRecorder` / Percepio-compatible stream adapters
- **Physical HIL (Hardware-in-the-Loop) Farms** on Raspberry Pi 4 (`aarch64le`) and automotive SoC boards.
