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

## 3. Per-Job Critical-Path Reconstruction (Zero Double-Counting Invariant)

Inside `chronoguard/critical_path.py`, each job window $[t_{\text{start}}, t_{\text{end}}]$ bracketed by QNX `TraceEvent(_NTO_TRACE_INSERTSUSEREVENT, 100/101, job_id, ...)` is partitioned into contiguous, mutually exclusive kernel states for `(target_pid, main_tid)`:

- `ON_CPU` (`THRUNNING`)
- `READY` (`THREADY` — scheduler ready-queue wait / preemption)
- `MUTEX_WAIT` (`THMUTEX`, `THSEM`, `THCONDVAR`)
- `IPC_WAIT` (`THSEND`, `THREPLY`, `THRECEIVE`)
- `SLEEP_WAIT` (`THNANOSLEEP`, `THSIGWAITINFO`, `THWAITTHREAD`)
- `OTHER_BLOCKED` (other `TH*` blocking states)

**Mathematical Partition Invariant:**
$$\sum_{i=0}^{k-1} \text{duration}(s_i) = t_{\text{end}} - t_{\text{start}} \quad (\text{accounting error} \le 0.1\,\mu\text{s})$$

- **Multicore Handling:** Tracks CPU ID per segment and increments `cpu_migrations` when `THRUNNING` resumes on a different core.
- **Priority Inversion Attachment:** While `(target_pid, main_tid)` is in `MUTEX_WAIT` at priority $P_{\text{high}}$, if any non-idle thread runs at $0 < P_{\text{other}} < P_{\text{high}}$, ChronoGuard attaches exact blocker identity `(pid, tid, prio, cpu)` and sets `priority_inversion=True`.
- **Incomplete / Missing Intervals:** Unclosed `EVENT:100` windows are counted in `incomplete_jobs` and excluded from complete-job diffing; absent markers yield `CriticalPathDiff.status = "INCONCLUSIVE"`.

---

## 4. Supported Application Integration Contract (For Any Developer's QNX 8.0 Binary)

Any QNX 8.0 C/C++ application can be tested independently by ChronoGuard (`--baseline-binary` / `--candidate-binary` via CLI or Dashboard) by adhering to this lightweight contract:

1. **Output one metadata JSON line on stdout:**
   ```json
   {"type":"meta","pid":12345,"cycles_per_sec":2408837315,"deadline_us":2500}
   ```
2. **Output one sample JSON line per measured job on stdout:**
   ```json
   {"type":"sample","job_id":0,"total_us":412.5,"mutex_wait_us":0.4,"ipc_us":120.2,"compute_us":291.9,"deadline_us":2500,"deadline_missed":0,"functional_ok":1}
   ```
   *(If sub-phase fields `mutex_wait_us`, `ipc_us`, `compute_us` are omitted, they default to `0.0` and ChronoGuard relies on kernel trace attribution.)*
3. **Optional (Recommended for Per-Job Critical-Path Diff):** Emit native QNX user events at job boundaries:
   ```c
   TraceEvent(_NTO_TRACE_INSERTSUSEREVENT, 100, job_id, 0); // Job start
   // ... real-time job body ...
   TraceEvent(_NTO_TRACE_INSERTSUSEREVENT, 101, job_id, elapsed_us); // Job end
   ```

See the complete standalone example in [examples/external_app/src/ext_sensor_node.c](../examples/external_app/src/ext_sensor_node.c).

---

## 5. 3-State Release Quality Gate & Exit Codes

| Gate Status | CI Exit Code | Trigger Condition |
|---|---:|---|
| `PASS` | `0` | All hard contracts satisfied, no statistically significant regression, low baseline noise, valid trace overhead |
| `FAIL` | `1` | Functional failure, deadline miss rate > contract, P95/P99/jitter > contract, OR statistically significant regression (Mann-Whitney $p < \alpha$ + bootstrap 95% CI strictly $> 0$ + delta $\ge$ `min_effect_us`) |
| `INCONCLUSIVE` | `2` | Insufficient samples, baseline CV > `max_baseline_cv`, non-significant shift above threshold, or diagnostic trace overhead > `max_trace_overhead_pct` |

---

## 6. Security & Operational Boundaries

- **No arbitrary shell injection from dashboard:** Reference modes are allow-listed; custom binary paths are verified to exist on disk; concurrent live runs are serialized via a non-blocking execution lock (`409 Conflict` on contention).
- **Process cleanup on timeout/failure:** If an SSH execution times out or fails, `orchestrator.cleanup_target_processes()` executes `slay -f cg_baseline cg_candidate cg_interferer tracelogger` on the QNX target so no orphan real-time FIFO threads remain.
- **No physical hardware guarantees claimed from QEMU:** Virtualized QEMU/KVM results validate relative regressions, kernel scheduling mechanics, and CI gates; physical hardware certification timing requires running ChronoGuard against physical target hardware over SSH (supported identically via `--host` / `--port`).
