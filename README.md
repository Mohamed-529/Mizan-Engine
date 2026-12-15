# Mizan Engine

**Real-Time Regression & Causal Intelligence Engine for QNX 8.0**

> Correct output is not enough. Correct timing matters.

**Measure · Explain · Verify**

[![CI](https://github.com/Mohamed-529/Mizan-Engine/actions/workflows/chronoguard-ci.yml/badge.svg)](https://github.com/Mohamed-529/Mizan-Engine/actions/workflows/chronoguard-ci.yml) [![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Mizan Engine is an open-source developer tool that compares baseline and candidate software on a real QNX 8.0 target, detects timing regressions, investigates their causes using native kernel evidence, and returns a machine-readable release decision. Its decision core is deterministic and has no LLM dependency.

[**Watch the walkthrough**](https://youtu.be/U6SyXdHs9Os) · [**Engineering evidence**](docs/FINAL_TECHNICAL_CLOSURE.md) · [**Benchmarks**](docs/BENCHMARKS.md) · [**Quickstart**](#quickstart)

![Mizan Engine release gate workstation](docs/screenshots/01-release-gate.png)

## The 60-second case

A functionally correct release can still violate real-time deadlines. Mizan Engine turns native QNX measurements and kernel traces into an explainable release decision, with no LLM dependency.

| Controlled evidence | Reported result |
| --- | ---: |
| Injected regressions detected | 5/5 |
| Clean endurance campaign | 30,000 jobs |
| Functional and deadline failures during endurance | 0 each |
| Mean diagnostic instrumentation overhead | 1.41% |
| Backend and frontend automated tests | 52 |

### One regression, explained in numbers

The external sensor application remained functionally correct but its P95 latency rose from **356.5 µs to 2,750.1 µs**.

- Latency increase = (2,750.1 − 356.5) / 356.5 × 100 ≈ **671.4%**.
- Candidate deadline misses: **90/90**.
- Release decision: **FAIL**.

These are controlled, repository-reported QNX 8.0 virtual-target measurements, not physical hardware certification or universal accuracy guarantees.

[Capabilities](#capabilities) · [Architecture](#architecture) · [Evidence](#measured-results) · [Quickstart](#quickstart) · [CI](#ci-and-release-gating) · [Limitations](#limitations) · [Documentation](#documentation)

## Why timing correctness matters

A controller can produce the right output and still miss its deadline. A software update that increases IPC latency, introduces lock contention or delays scheduling can compromise a timing-sensitive workflow even when functional tests pass.

Mizan Engine brings measurement, diagnosis and release evaluation into one reproducible workflow for embedded developers, QNX engineers, performance engineers and release teams. It complements functional tests and native profiling tools; it is not a safety certification system.

## How it works

| Stage | Engineering outcome |
| --- | --- |
| Connect | Verify access to an instrumented QNX 8.0 target |
| Configure | Select baseline, candidate, workload, interference and timing contract |
| Execute | Collect repeated clean measurements and separate diagnostic traces |
| Detect | Compare latency distributions, jitter, deadlines and practical regression thresholds |
| Investigate | Inspect critical paths, causal dependencies and supporting kernel events |
| Decide | Evaluate the contract as PASS, FAIL or INCONCLUSIVE |
| Export | Produce forensic reports and machine-readable CI results |

## Capabilities

- **Native A/B orchestration:** cross-compile reference workloads with qcc, deploy over SSH/SCP, execute compatible external binaries and apply controlled interference.
- **Statistical intelligence:** P50/P95/P99, maximum latency, jitter, deadline misses, throughput, Mann–Whitney U testing, seeded bootstrap confidence intervals and practical effect thresholds.
- **Causal intelligence:** per-job critical-path reconstruction, cross-thread dependencies, direct and transitive priority inversion, mutex ownership and evidence-supported deadlock cycles.
- **Kernel evidence:** native QNX scheduling, IPC, mutex and interrupt events; trace integrity and measured instrumentation overhead.
- **Developer experience:** React dashboard, experiment configuration, run history, baseline/candidate timelines, causal findings, evidence inspection and offline CLI analysis.
- **Release engineering:** three-state performance contracts, JSON/Markdown/JUnit exports and CI-compatible exit codes.

### Detection coverage

The [capability matrix](docs/CAPABILITY_GAP_MATRIX.md) and [technical closure report](docs/FINAL_TECHNICAL_CLOSURE.md) document positive and negative controls across fourteen areas. These include statistical checks, causal findings and overlapping diagnostic capabilities—not fourteen independent causal algorithms.

| Area | Evidence or measurement |
| --- | --- |
| Deadline violations | Native job duration versus configured deadline |
| Latency regression | Percentiles, distribution tests and effect thresholds |
| Jitter | Tail spread and release timing variation |
| Priority inversion | Mutex waits, priorities and dependency chains |
| Starvation / scheduling delay | THREADY to THRUNNING waits and preemptions |
| IPC bottlenecks | THSEND, THREPLY and message dependencies |
| Mutex contention | THMUTEX and available ownership evidence |
| Deadlocks | Active wait-for graph and DFS cycle detection |
| Memory pressure | Memory-manager IPC counts and wait durations |
| Interrupt interference | Interrupt service thread activity and duration |
| Rare latency spikes | Tail outliers relative to median and deadline |
| Multicore interference | CPU migration and scheduling evidence |
| Soak degradation | Chronological latency trends |
| Throughput regression | Completed jobs per second |

## Architecture

```mermaid
flowchart TD
    U["Developer / CLI / React dashboard"] --> O["Experiment orchestrator"]
    O --> Q["QNX 8.0 instrumented target"]
    Q --> A["Phase A: clean ClockCycles measurements"]
    Q --> B["Phase B: native tracelogger capture"]
    A --> S["Statistical regression engine"]
    B --> T["traceprinter parser and integrity checks"]
    T --> P["Critical-path reconstruction"]
    T --> C["Causal engine and dependency graph"]
    S --> G["Three-state release gate"]
    P --> G
    C --> G
    G --> R["JSON / Markdown / JUnit forensic reports"]
    G --> CI["CI exit code"]
    R --> U
```

| Layer | Implementation |
| --- | --- |
| Host orchestration | Python 3.10+, standard-library runtime; `chronoguard/orchestrator.py` |
| Statistics | `chronoguard/stats_engine.py` |
| Trace decoding | `chronoguard/trace_parser.py` |
| Critical paths | `chronoguard/critical_path.py` |
| Causal analysis | `chronoguard/causal_engine.py`, `chronoguard/causal_graph.py` |
| Release gate | `chronoguard/gate.py`, `chronoguard/cli.py` |
| API and UI | `chronoguard/server.py`, React / TypeScript / Vite / Recharts in `dashboard/` |
| Native target | C workloads in `target/`; standalone example in `examples/external_app/` |

### Native QNX integration

Mizan Engine uses QNX SDP 8.0, qcc, the instrumented kernel (`procnto-smp-instr`), ClockCycles(), SYSPAGE_ENTRY(qtime), TraceEvent(), tracelogger and traceprinter. Native message passing and thread-state events provide diagnostic evidence rather than simulated scheduling data.

**Phase A — measurement:** repeated runs with warm-up and native cycle-counter timing, without diagnostic kernel tracing.

**Phase B — diagnosis:** separate tracelogger captures, decoded using traceprinter. Trace integrity and measured overhead are checked rather than assuming instrumentation is free.

Per-job trace windows are partitioned into mutually exclusive execution and waiting states: ON_CPU, READY, MUTEX_WAIT, IPC_WAIT, SLEEP_WAIT and OTHER_BLOCKED. Incomplete windows are excluded from complete-job comparisons.

### Evidence before explanation

Causal relationships distinguish directly observed, inferred and unknown evidence where available. Missing ownership metadata does not establish a confirmed deadlock. Missing job markers limit per-job reconstruction.

For example, the documented AB/BA experiment captured two active mutex waits: thread 4 waiting on thread 5 at 179454.91 µs and thread 5 waiting on thread 4 at 180122.79 µs. Native SYNC_MUTEX_LOCK ownership metadata and THMUTEX events supported a confirmed circular wait; clean and non-deadlock mutex controls did not produce that classification.

See [architecture and application contract](docs/ARCHITECTURE.md) and [native evidence](docs/FINAL_TECHNICAL_CLOSURE.md).

## Measured results

The following are repository-reported measurements from genuine QNX 8.0 x86_64 execution under two-vCPU QEMU/KVM, not physical hardware certification results.

| Controlled experiment | Baseline P95 (µs) | Candidate P95 (µs) | Verdict |
| --- | ---: | ---: | --- |
| Clean reference | 700.1 | 737.8 | PASS |
| Mutex contention | 754.7 | 2812.4 | FAIL |
| IPC delay | 752.6 | 3345.9 | FAIL |
| Execution slowdown | 952.7 | 2978.8 | FAIL |
| CPU contention | 739.9 | 4032.4 | FAIL |
| External sensor application | 356.5 | 2750.1 | FAIL |

The six-scenario suite used 90 clean measured jobs per build per scenario, plus separate diagnostic captures. All six reported functional correctness of 100%; the external application missed 90/90 candidate deadlines. Five of five injected regressions were detected in this limited suite.

### Repeatability and measurement integrity

| Evaluation | Reported result |
| --- | --- |
| Identical-build trials | 10 trials, 1,800 samples |
| Verdicts | 9 PASS, 1 INCONCLUSIVE, 0 FAIL |
| Observed false FAIL rate | 0/10; Wilson 95% interval 0–27.75% |
| Diagnostic overhead | Mean 1.41%; range 0–7.03% |
| Critical-path accounting | 10/10 trials within 0.1 µs |
| Clean endurance campaign | 30,000 jobs over 5m43s wall-clock |
| Endurance deadline / functional failures | 0 / 30,000 each |
| Endurance P50 / P95 / P99 / max | 613.35 / 770.29 / 910.85 / 2426.52 µs |
| Endurance trace snapshots | 3/3 integrity checks passed; zero dropped buffers |

Additional experiments cover transitive priority inversion, tail spikes, memory pressure, soak drift, exact deadlock, virtual device interrupts and combined interference. See [benchmarks](docs/BENCHMARKS.md), [coverage matrix](docs/CAPABILITY_GAP_MATRIX.md) and [technical closure](docs/FINAL_TECHNICAL_CLOSURE.md) for provenance and scope. Small controlled samples do not establish universal detection accuracy or a zero false-positive rate.

## What differentiates Mizan Engine

QNX native tools provide valuable debugging and profiling capabilities. Mizan Engine builds a complementary experiment-to-release workflow around native evidence.

| Tool | Strength / observed role |
| --- | --- |
| QNX System Profiler and native tracing | Kernel visibility and interactive performance investigation |
| kevscope | Direct .kev parsing, IPC/mutex summaries and Perfetto export |
| qnx-rtcheck | Lightweight trace rules, CI integration and static timeline output |
| Mizan Engine | Live A/B orchestration, separate measurement and tracing, statistical release contracts and integrated causal investigation |

The repository's [side-by-side evaluation](docs/COMPETITIVE_VALIDATION.md) reports that kevscope accurately measured mutex waits in the tested capture, while Mizan Engine identified a statistically significant A/B regression and returned FAIL. This is a bounded comparison, not a claim that other tools cannot support equivalent workflows through configuration or extensions.

## Product experience

Mizan Engine ships a complete **5-workspace Sage Olive & Forest Clay engineering workstation** (`dashboard/`, built with React 18, TypeScript, Vite, and Recharts) connected to the live `chronoguard serve` HTTP API:

| Workspace | Purpose | Screenshot |
| --- | --- | --- |
| **01 · Release Gate** | Target connectivity, release verdict (`PASS [0]` / `FAIL [1]` / `INCONCLUSIVE [2]`), contract checks, verification matrix, and engineering validation summary | ![01 Release Gate](docs/screenshots/01-release-gate.png) |
| **02 · Regression** | Phase A `ClockCycles()` distribution histogram, per-job execution sequence, phase breakdown, Mann–Whitney U test, bootstrap CIs, and tail-spike windows | ![02 Statistical Regression](docs/screenshots/02-statistical-regression.png) |
| **03 · Causal Graph** | Deterministic multi-hop causal attribution, `DIRECTLY_OBSERVED` / `INFERRED` / `UNKNOWN` dependency topology, confirmed AB/BA deadlock cycles, and evidence inspector | ![03 Causal Graph](docs/screenshots/03-causal-graph.png) |
| **04 · Trace & Forensics** | Aligned baseline vs. candidate representative-job critical-path timelines, kernel-state filtering, zero-double-count partition invariants, and forensic report exports | ![04 Trace & Forensics](docs/screenshots/04-trace-forensics.png) |
| **05 · Experiment Studio** | Orchestrate all 11 reference workload modes or authorized custom QNX binaries, configure timing contracts, and launch live A/B QNX 8.0 runs | ![05 Experiment Studio](docs/screenshots/05-experiment-studio.png) |

## Quickstart

### A. Host-only evaluation

Requires Python 3.10+ and Git. No QNX target is required for the automated host tests.

```bash
git clone https://github.com/Mohamed-529/Mizan-Engine.git
cd Mizan-Engine
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
chronoguard --help
python -m unittest discover -s tests -v
```

The public product is named Mizan Engine; the existing Python package and CLI remain `chronoguard` for compatibility. Standard build isolation installs the declared setuptools build requirement.

To re-analyze an existing compatible forensic bundle:

```bash
chronoguard analyze --run-dir /path/to/existing/run \
  --contract chronoguard.example.json
```

Supply your own authorized captured bundle. Raw run directories and native trace artifacts are not assumed to be included in the clone.

### B. Live QNX execution

Install QNX SDP 8.0 through authorized channels and prepare an instrumented QNX target with SSH and tracelogger. Follow the [installation guide](docs/INSTALLATION_AND_TROUBLESHOOTING.md) for WSL2/QEMU setup.

```bash
source /opt/qnx/qnx800/qnxsdp-env.sh
make -C target

python3 -m chronoguard --host 127.0.0.1 --port 2222 health

python3 -m chronoguard check \
  --contract chronoguard.example.json \
  --baseline-mode baseline \
  --candidate-mode mutex_contention
```

Adjust SSH host, port, user and key to your authorized target. The mutex scenario deliberately introduces a regression and is expected to return a nonzero gate verdict.

Run the built-in verification suite:

```bash
python3 -m chronoguard suite --contract chronoguard.example.json
```

### C. Dashboard

Requires Node.js 20+ (matching CI).

```bash
cd dashboard
npm ci
npm test
npm run build
cd ..
python3 -m chronoguard serve --bind 127.0.0.1 --listen-port 8080
```

Open http://127.0.0.1:8080. The server binds to loopback (`127.0.0.1`) by default and keeps HTTP custom binary execution disabled (`403`) unless `--enable-custom-binaries` is explicitly passed in a trusted local environment.

### D. Bring your own application

```bash
make -C examples/external_app

python3 -m chronoguard check \
  --contract chronoguard.example.json \
  --baseline-binary /path/to/baseline_qnx_bin \
  --candidate-binary /path/to/candidate_qnx_bin
```

Compatible binaries must provide the documented JSONL metadata and per-job timing samples. Native TraceEvent markers 100/101 enable per-job critical-path reconstruction. Uninstrumented binaries do not automatically receive full job-level causal analysis.

See the [integration contract](docs/ARCHITECTURE.md#4-supported-application-integration-contract-for-any-developers-qnx-80-binary) and [external C example](examples/external_app/src/ext_sensor_node.c).

## CI and release gating

| Verdict | Exit code | Meaning |
| --- | ---: | --- |
| PASS | 0 | Configured requirements satisfied |
| FAIL | 1 | Functional or timing requirement violated, or supported significant regression |
| INCONCLUSIVE | 2 | Insufficient or unreliable evidence for a confident decision |

The [example contract](chronoguard.example.json) defines performance requirements. CI consumers must enforce the exit code; an inconclusive result should not silently become a pass.

Forensic outputs include report.json, report.md, junit.xml, samples.json and, when captured, native .kev and decoded trace files.

The [GitHub Actions workflow](.github/workflows/chronoguard-ci.yml) executes all `37` Python backend/security unit tests, clean editable package installation (`python3 -m pip install --no-deps -e .`) + `chronoguard --help`, all `15` frontend integration tests (`npm test`), and the production React/Vite build (`npm run build`). An earlier historical run ([49082655221](https://github.com/Mohamed-529/Mizan-Engine/actions/runs/49082655221)) failed on `--no-build-isolation` with missing `setuptools`; that packaging fix was verified green on GitHub-hosted CI in run [49096445516](https://github.com/Mohamed-529/Mizan-Engine/actions/runs/49096445516) (`7cf8d7bc`). The optional `qnx8-realtime-gate` job is strictly gated to `push` on `main` when an authorized self-hosted QNX 8.0 runner is configured, is blocked from running on public pull requests, and is skipped on standard GitHub-hosted runners.

## Security and operational boundaries

The documented safeguards include allow-listed workload modes, SSH argument validation, workspace path restrictions, ELF validation, custom HTTP binary execution opt-in, request-size limits, serialized execution, loopback binding, CORS restrictions, timeout cleanup and credential hygiene tests. See the [release audit](docs/RELEASE_AUDIT.md).

Use a trusted local or isolated engineering environment. Do not expose the execution API or a privileged QNX target to untrusted users. Repository audit reports are not independent security certification.

## Business potential and future vision

**Target users:** embedded software developers, performance engineers and release teams in automotive, robotics and industrial automation.

**Proposed business model:** MIT-licensed core with optional paid enterprise CI integration, centralized regression history and engineering support. Validate willingness to pay through pilots measuring investigation time, reproducibility and prevented timing regressions. These are commercial hypotheses, not existing customers or revenue.

Mizan Engine complements native QNX profiling rather than replacing it. Future adapters for Linux PREEMPT_RT, FreeRTOS and Zephyr are roadmap opportunities, not supported platforms today.

## Limitations

- Live validation is documented on QNX 8.0 x86_64 under QEMU/KVM; physical board timing and WCET guarantees have not been established.
- ARM64 cross-compilation is documented; physical ARM64 execution remains unverified.
- Full job-level analysis requires compatible timing output and trace markers.
- Causal conclusions depend on available native evidence; unsupported relationships must remain uncertain.
- Statistical results depend on workload, sample size, baseline variability and instrumentation quality.
- The documented endurance campaign covers 5m43s wall-clock; 30- and 60-minute campaigns are not established by the cited closure report.
- Hosted GitHub Actions verifies Python tests, clean package installation, frontend integration tests, and production frontend builds; automated native QNX execution on hosted CI is not enabled without an authorized self-hosted QNX 8.0 runner.
- This tool is not a substitute for hardware validation, safety engineering or certification.

## Documentation

| Document | Purpose |
| --- | --- |
| [Architecture](docs/ARCHITECTURE.md) | Pipeline and integration contract |
| [Installation](docs/INSTALLATION_AND_TROUBLESHOOTING.md) | Environment setup and troubleshooting |
| [Benchmarks](docs/BENCHMARKS.md) | Controlled experiments and repeatability |
| [Capability matrix](docs/CAPABILITY_GAP_MATRIX.md) | Detection coverage |
| [Causal coverage](docs/CAUSAL_COVERAGE_REPORT.md) | Diagnostic mechanisms |
| [Technical closure](docs/FINAL_TECHNICAL_CLOSURE.md) | Deadlock, interrupts and endurance evidence |
| [Competitive validation](docs/COMPETITIVE_VALIDATION.md) | Bounded side-by-side evaluation |
| [Hardware validation](docs/HARDWARE_VALIDATION.md) | Architecture and physical deployment boundaries |
| [Verification](docs/VERIFICATION_REPORT.md) | Engineering verification |
| [Engineering showcase matrix](docs/ENGINEERING_SHOWCASE_MATRIX.md) | Capability-to-UI discoverability matrix |
| [UI functionality parity](docs/UI_FUNCTIONALITY_PARITY.md) | Pre/post Stitch UI functionality parity |
| [UI implementation report](docs/UI_IMPLEMENTATION_REPORT.md) | Stitch 5-workspace integration report |
| [Final regression report](docs/FINAL_REGRESSION_REPORT.md) | G1–G15 acceptance gates and live QNX runs |
| [Boolean gates](docs/BOOLEAN_GATE_REPORT.md) | Hackathon feasibility assessment |
| [Release audit](docs/RELEASE_AUDIT.md) | Release and security checks |
| [Third-party notices](docs/THIRD_PARTY_NOTICES.md) | Dependency attribution |

## License and acknowledgments

Mizan Engine is released under the [MIT License](LICENSE). See [third-party notices](docs/THIRD_PARTY_NOTICES.md) for dependency attribution.

QNX SDK components, licensed target images and proprietary tools must be obtained separately through authorized QNX channels. Mizan Engine is an independent project and does not imply QNX endorsement.

---

**Mizan Engine — making timing correctness a release requirement, not an afterthought.**
