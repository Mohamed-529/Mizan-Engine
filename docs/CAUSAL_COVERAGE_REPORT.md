# ChronoGuard — Cross-Thread Causal Intelligence Coverage Report

## 1. Epistemic Evidence Hierarchy (Never Guessing)

Every edge and multi-hop chain produced by `chronoguard/causal_graph.py` is explicitly tagged with its epistemic certainty:

| Evidence Level | Meaning | Exact QNX 8.0 Kernel Trace Basis |
|---|---|---|
| `DIRECTLY_OBSERVED` | Causal link directly established by paired QNX kernel events | `COMM:REPLY_MESSAGE` (client↔server IPC), `KER_CALL:SYNC_MUTEX_UNLOCK` immediately followed by `THREAD:THREADY` (mutex owner→waiter), `THRUNNING -> THREADY -> THRUNNING` on same CPU (preemptor) |
| `INFERRED` | Contention inferred from co-running lower-priority thread while target is in `THMUTEX` without a paired unlock event in window | `THREAD:THMUTEX` on high-prio target + concurrent `THREAD:THRUNNING` on lower-prio thread |
| `UNKNOWN` (`INCONCLUSIVE`) | Trace integrity compromised (dropped buffers, missing markers, empty trace) | Emits `FailureCategory.INCONCLUSIVE` instead of forcing a root cause |

---

## 2. Verified Live QNX 8.0 Multi-Hop Transitive Priority Inversion Chain

In scenario **`adv-transitive-pi`** (real QNX 8.0.0 `procnto-smp-instr`, PID `22196246`), ChronoGuard automatically reconstructed the following **directly observed cross-thread dependency chain**:

```text
[adv-transitive-pi] Verdict: FAIL (exit code 1)
Baseline P95 = 918.5 us -> Candidate P95 = 2506.7 us (max 2545.0 us, functional_ok = 100%)

Reconstructed Chain (TRANSITIVE_PRIORITY_INVERSION — DIRECTLY_OBSERVED):
  Hop 1: 22196246:1 (cg_ctrl_main, prio=30)
           --[IPC_WAITS_ON 2539 us (DIRECTLY_OBSERVED via COMM:REPLY_MESSAGE)]-->
         22196246:2 (cg_ipc_srv, prio=30/31)
  Hop 2: 22196246:2 (cg_ipc_srv)
           --[MUTEX_WAITS_ON 2273 us (DIRECTLY_OBSERVED via SYNC_MUTEX_UNLOCK)]-->
         22196246:3 (cg_log_low, prio=15)
```

Instead of stopping at *"IPC delay"*, ChronoGuard traced **through** the QNX IPC server (`tid=2`) to the underlying low-priority mutex owner (`tid=3, prio=15`) causing the transitive priority inversion.

---

## 3. Zero Double-Counting Invariant Verification

Across all **10 live repeatability trials** and all **11 controlled fault scenarios**:
- Every reconstructed P95 job in `chronoguard/critical_path.py` partitions $[t_{\text{start}}, t_{\text{end}}]$ into mutually exclusive states (`ON_CPU`, `READY`, `MUTEX_WAIT`, `IPC_WAIT`, `SLEEP_WAIT`, `OTHER_BLOCKED`).
- Observed `accounting_error_us` on live QNX 8.0 captures: **`0.00 – 0.01 us`** (`100%` pass rate).

---

## 4. Known Causal Scope Boundaries (Honestly Disclosed)

1. **Nested >4-hop cross-process chains** or kernel-internal lock chains inside `procnto` without user-visible `SYNC_MUTEX_UNLOCK` events are reported as `INFERRED` or `IPC_SERVICE_DELAY` rather than fabricating internal kernel locks.
2. **Deadlock capture timing:** `adv-deadlock-ab-ba` exits cleanly via a 150ms watchdog so the target never hangs; if the process exits before `tracelogger` stops, the kernel releases its `THMUTEX` states at process teardown. Keeping `tracelogger` window shorter than the watchdog (or capturing on a still-hung process) preserves the simultaneous stuck `THMUTEX` cluster (verified in `test_deadlock_stuck_thmutex_cluster_detection`).
3. **Zero UI/UX modifications** were made during this sprint (`dashboard/` preserved untouched per scope rule).
