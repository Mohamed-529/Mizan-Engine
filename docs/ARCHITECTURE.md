# ChronoGuard — System Architecture & Application Integration Contract

## 1. Architectural Overview

ChronoGuard is architected as a **deterministic, zero-LLM real-time verification pipeline** connecting a host-side Python orchestration & analysis engine to a live **QNX Neutrino 8.0** target running the instrumented microkernel (`procnto-smp-instr`).

```mermaid
flowchart LR
    subgraph Host["ChronoGuard Host Engine (Python 3.10+ · Zero External Runtime Deps)"]
        CLI["CLI / CI Gate<br/>(chronoguard/cli.py)"]
        API["REST API + Static UI<br/>(chronoguard/server.py)"]
        ORCH["QNX Orchestrator<br/>(chronoguard/orchestrator.py)"]
        STATS["Statistical Regression Engine<br/>(chronoguard/stats_engine.py)"]
        TP["QNX traceprinter Parser<br/>(chronoguard/trace_parser.py)"]
        CP["Per-Job Critical-Path Engine<br/>(chronoguard/critical_path.py)"]
        CAUSAL["Deterministic Causal Engine<br/>(chronoguard/causal_engine.py)"]
        GATE["3-State Release Gate<br/>(PASS / FAIL / INCONCLUSIVE)"]
    end

    subgraph Target["Live QNX 8.0 Target (procnto-smp-instr)"]
        BIN_A["Baseline Binary<br/>(ClockCycles + TraceEvent)"]
        BIN_B["Candidate Binary<br/>(ClockCycles + TraceEvent)"]
        INTF["Controlled Interferer<br/>(cg_interferer)"]
        TL["/system/bin/tracelogger -w"]
    end

    CLI --> ORCH
    API --> ORCH
    ORCH -->|SSH/SCP Phase A Clean| BIN_A
    ORCH -->|SSH/SCP Phase A Clean| BIN_B
    ORCH -->|Optional Contention| INTF
    ORCH -->|SSH/SCP Phase B Traced| TL
    TL -->|.kev via SCP + traceprinter| TP
    TP --> CP
    ORCH --> STATS
    STATS --> GATE
    TP --> CAUSAL
    CP --> GATE
    CAUSAL --> GATE
    GATE -->|"report.json / report.md / junit.xml"| API
```

---

## 2. Two-Phase Overhead-Controlled Measurement Protocol

Measuring latency while kernel tracing is active introduces instrumentation bias. ChronoGuard strictly separates measurement from diagnosis:

1. **Phase A — Clean Timing Measurement (No `tracelogger`):**
   - Deploys Baseline and Candidate ELF binaries to `/tmp/chronoguard/` on QNX 8.0.
   - Executes $N$ repeated trials (default `runs=2..3`) with explicit warm-up iterations (`warmup=10`) discarded before recording.
   - Collects per-job native `ClockCycles()` intervals converted via `SYSPAGE_ENTRY(qtime)->cycles_per_sec`.
2. **Phase B — Diagnostic Kernel Trace Capture (`tracelogger -w`):**
   - Runs `/system/bin/tracelogger -w -s <sec> -f /dev/shmem/cg_<label>.kev` alongside the target binary.
   - Pulls binary `.kev` over SCP and decodes it on the host using official QNX SDP 8.0 `traceprinter`.
   - Computes **Measured Trace Overhead (%)** by comparing Phase B median latency against Phase A median latency; if overhead exceeds `contract.max_trace_overhead_pct`, the gate returns `INCONCLUSIVE` rather than issuing a misleading verdict.

---

