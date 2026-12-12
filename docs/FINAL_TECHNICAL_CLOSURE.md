# ChronoGuard — Final Technical Closure Report

> **Date:** 2026-12-13 | **Checkpoints Preserved:** `v1.0-stable-rc` (`962823d`), `60119fd`, `8bbd810` | **UI/UX Isolation:** `0` files modified in `dashboard/`
> **Target Verified:** Real QNX SDP 8.0 (`QNX noname 8.0.0 2026/10/30-09:10:05EDT x86pc x86_64`, `procnto-smp-instr`, 2-core KVM, `2.409 GHz`).

---

## 1. Task 1 — Exact Circular Wait-For Deadlock Reconstruction (`SOLVED & LIVE VERIFIED`)

- **Native QNX 8.0 Kernel Mechanism Discovered:** `tracelogger -w` + `traceprinter` emits `KER_CALL :SYNC_MUTEX_LOCK/80` with exact `sync_p` (mutex pointer) and `owner` (`_NTO_SYNC_OWNER`, low 16 bits = owning `tid`) immediately preceding `THREAD :THMUTEX`.
- **Implementation (`chronoguard/causal_graph.py`):** Builds a live active wait-for graph of currently-blocked threads (eliminating time-collapsed false positives), runs DFS cycle detection, and classifies outcomes cleanly into:
  - `CONFIRMED_DEADLOCK_CYCLE` (`DIRECTLY_OBSERVED` circular wait-for cycle with exact `sync_p`, `timestamp_us`, `cpu`)
  - `SUSPECTED_DEADLOCK` (`INFERRED` simultaneous `THMUTEX >= 80 ms` cluster without `sync_p`/`owner` metadata)
  - `PROLONGED_CONTENTION` (acyclic `>= 80 ms` mutex wait — explicitly NOT a deadlock)
  - `NONE`
- **Raw Live QNX 8.0 Verification Evidence (`adv-deadlock-ab-ba`):**
  ```text
  [adv-deadlock-ab-ba] classification=CONFIRMED_DEADLOCK_CYCLE | detected=True
  Edge 1: 25440278:4 --(mutex 0x0000002591637010 @ t=179454.91us CPU:01)--> 25440278:5 [DIRECTLY_OBSERVED]
  Edge 2: 25440278:5 --(mutex 0x0000002591637018 @ t=180122.79us CPU:00)--> 25440278:4 [DIRECTLY_OBSERVED]
  [regression-mutex-pi] classification=NONE | detected=False
  [baseline-clean]      classification=NONE | detected=False
  ```
- **Automated Tests:** `test_confirmed_circular_wait_for_deadlock_via_sync_mutex_lock`, `test_prolonged_acyclic_contention_is_not_deadlock`, `test_suspected_deadlock_without_sync_owner_metadata` — **ALL PASSED**.

---

## 2. Task 2 — Genuine Interrupt Interference Validation (`SOLVED & LIVE VERIFIED`)

- **Native QNX 8.0 Kernel Mechanism:** On QNX Neutrino, `THREAD :THINTR` marks an Interrupt Service Thread (IST) completing IRQ service and returning to wait-for-interrupt. Measuring `(t_THINTR - t_THRUNNING_of_same_IST)` captures exact IST execution time, distinguishing kernel clock/IPI (`pid == 1`) from device-driver ISTs (`pid > 1`, e.g., `devb-eide` QEMU IDE IRQ).
- **Controlled QNX 8.0 Experiment:** Executed two concurrent `dd if=/dev/hd0 of=/dev/null bs=4k count=4000` IDE device-interrupt streams alongside `cg_workload --mode baseline` under `tracelogger -w -s 2`.
- **Raw Observed Results (Zero Threshold Lowering, Zero Fabricated Events):**
  ```text
  BASELINE   IST: total=793  (43,913.8 us), device_IST=7   (0.0 us)
  INTR_STORM IST: total=2116 (45,607.6 us), device_IST=258 (4,879.2 us)
  Positive Finding: INTERRUPT_INTERFERENCE (total IST +1,693.8 us, device IST +251 activations / +4,879.2 us)
  Negative Control: []
