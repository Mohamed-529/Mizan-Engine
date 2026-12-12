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
