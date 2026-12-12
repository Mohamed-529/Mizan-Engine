# ChronoGuard — QNX 8.0 Real-Time Regression & Causal Intelligence Engine

> **Correct output is not enough. Correct timing matters.**

ChronoGuard is an open-source, QNX-native developer tool and CI/CD release quality gate that automatically detects, investigates, and blocks real-time timing regressions on **QNX SDP 8.0** before deployment.

Unlike passive trace viewers or simulated benchmarks, ChronoGuard orchestrates **real Baseline vs. Candidate execution on live QNX 8.0 targets**, separates clean `ClockCycles()` measurements from instrumented `tracelogger -w` diagnostic captures, applies non-parametric statistical gating (`PASS` / `FAIL` / `INCONCLUSIVE`), and performs **deterministic, trace-backed causal attribution** across six QNX real-time failure categories — with zero LLM dependency in the decision core.

---

## Core Capabilities

- **Automated Live A/B Orchestration on QNX 8.0:** Cross-compiles (`qcc`), deploys over SSH/SCP, and executes both Baseline and Candidate binaries (either built-in workloads or any user-supplied QNX 8.0 binary) under repeatable conditions and optional controlled interference (`cg_interferer`).
- **Two-Phase Overhead-Controlled Measurement:**
  - **Phase A (Clean Measurement):** Repeated runs with warm-up using native QNX `ClockCycles()` and `SYSPAGE_ENTRY(qtime)->cycles_per_sec` — zero trace distortion.
  - **Phase B (Diagnostic Kernel Trace):** Dedicated `/system/bin/tracelogger -w` + `TraceEvent(_NTO_TRACE_INSERTSUSEREVENT)` capture decoded with official QNX SDP 8.0 `traceprinter`, with explicit trace-integrity validation and measured trace-overhead reporting.
- **Statistically Sound 3-State Release Gate:**
  - `PASS` (exit code `0`): All hard timing contracts and relative A/B regression bounds satisfied.
  - `FAIL` (exit code `1`): Hard deadline/percentile/jitter violation or statistically significant regression (Mann-Whitney U + seeded bootstrap 95% CI + practical effect threshold).
  - `INCONCLUSIVE` (exit code `2`): High baseline noise (CV), dropped trace buffers, insufficient samples, or excessive tracing overhead — refuses to guess PASS or FAIL.
- **Deterministic Causal Attribution (6 Supported Failure Categories):**
  1. `DEADLINE_VIOLATION`
  2. `MUTEX_CONTENTION` (including priority inversion detection on `THMUTEX`)
  3. `IPC_SERVICE_DELAY` (`MsgSend` / `MsgReceive` / `MsgReply` / `THSEND` / `THREPLY`)
  4. `CPU_CONTENTION` (involuntary preemptions)
  5. `SCHEDULING_DELAY` (`THREADY` → `THRUNNING` ready-queue latency)
  6. `EXECUTION_SLOWDOWN` (on-CPU compute growth without blocking growth)
  - Plus explicit `INCONCLUSIVE` whenever required kernel trace evidence is missing.
- **Reproducible Engineering Artifacts & Dashboard:** Every run writes an immutable forensic bundle (`report.json`, `report.md`, `junit.xml`, `samples.json`, `baseline.kev`, `candidate.kev`, `*_trace.txt`) and can be inspected or triggered live from the React Engineering Dashboard.

---

## Architecture

```text
ChronoGuard Host Engine (Python 3.10+ · Zero External Runtime Dependencies)
├── chronoguard/orchestrator.py   # SSH/SCP deploy, Phase A clean + Phase B tracelogger/traceprinter
├── chronoguard/stats_engine.py   # P50/P95/P99, jitter, CV, Mann-Whitney U, bootstrap 95% CI
├── chronoguard/trace_parser.py   # Native QNX 8.0 traceprinter decoder + integrity validator
├── chronoguard/causal_engine.py  # Deterministic 6-category rule engine (zero LLM dependency)
├── chronoguard/gate.py           # PASS/FAIL/INCONCLUSIVE gate + JSON/Markdown/JUnit exporters
├── chronoguard/cli.py            # Headless CLI & CI/CD entrypoint
└── chronoguard/server.py         # REST API + static host for React dashboard

QNX 8.0 Native Target Suite (C / qcc -Vgcc_ntox86_64)
├── target/src/cg_workload.c      # Periodic FIFO control loop, MsgSend/Reply IPC, mutex, ClockCycles, TraceEvent
└── target/src/cg_interferer.c    # Controlled real-time CPU contention generator

React Engineering Dashboard (Vite + React + TypeScript + Recharts)
└── dashboard/                    # Live QNX 8.0 runner, latency timelines, phase breakdown, kernel trace evidence
```

---

## Quick Start

### 1. Prerequisites
- **QNX SDP 8.0** installed (`source /opt/qnx/qnx800/qnxsdp-env.sh`)
- A reachable **QNX 8.0 target** running the instrumented kernel (`procnto-smp-instr`) with `sshd` and `tracelogger` (e.g., QEMU x86_64 via `mkqnximage --type=qemu --arch=x86_64 --proc=procnto-smp-instr`)
- **Python 3.10+** (standard library only for the entire backend/CLI!)
- **Node.js 18+** (only for building the optional React dashboard)

### 2. Cross-Compile the QNX 8.0 Target Binaries
```bash
source /opt/qnx/qnx800/qnxsdp-env.sh
make -C target
```

### 3. Verify Live QNX 8.0 Target Connectivity
```bash
python3 -m chronoguard --host 127.0.0.1 --port 2222 health
```

### 4. Run a Release Quality Gate Check (CLI / CI)
```bash
# Built-in reference scenario
python3 -m chronoguard check \
  --contract chronoguard.example.json \
  --baseline-mode baseline \
  --candidate-mode mutex_contention

# Or against YOUR OWN QNX 8.0 binaries:
python3 -m chronoguard check \
  --contract chronoguard.example.json \
  --baseline-binary ./path/to/baseline_qnx_bin \
  --candidate-binary ./path/to/candidate_qnx_bin \
  --inject-interferer
```

### 5. Run the Full 5-Scenario Live QNX 8.0 Suite
```bash
python3 -m chronoguard suite --contract chronoguard.example.json
```

### 6. Launch the Engineering Dashboard
```bash
cd dashboard && npm install && npm run build && cd ..
python3 -m chronoguard serve --listen-port 8080
# Open http://127.0.0.1:8080
```

### 7. Run Automated Unit Tests
```bash
python3 -m unittest discover -s tests -v
```

---

## Documentation & Verification Evidence

- [Technical Validation & 10/10 Feasibility Gate Record](docs/TECHNICAL_VALIDATION.md)
- [CI/CD GitHub Actions Workflow](.github/workflows/chronoguard-ci.yml)
- [Example Timing Contract](chronoguard.example.json)

---

## License

MIT License — see [LICENSE](LICENSE).
