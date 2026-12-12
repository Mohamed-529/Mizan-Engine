# ChronoGuard — Adversarial Verification & Hardening Report

## Summary of Verification Coverage

| # | Mandatory Verification Area | Verification Method | Observed Result |
|---|---|---|---|
| 1 | **External QNX C/C++ Application Integration** | Cross-compiled standalone `examples/external_app/src/ext_sensor_node.c` (`ext_sensor_baseline` vs `ext_sensor_candidate`), executed live on QNX 8.0 via `--baseline-binary` / `--candidate-binary` | **PASS** — Detected `+671.4%` P95 regression (`356.5 -> 2750.1 us`, `90/90` deadline misses, `0` functional errors), attributed `DEADLINE_VIOLATION` + `EXECUTION_SLOWDOWN` |
| 2 | **Identical-Build Repeatability** | 5 consecutive `baseline` vs `baseline` live QNX 8.0 trials (900 total samples) | **PASS** — `4 PASS`, `1 INCONCLUSIVE` (`p=0.530` non-significant jitter), `0 FAIL` (**0.0% false-positive rate**) |
| 3 | **Known Regression Detection** | 5 injected regression builds (mutex PI, IPC delay, exec slowdown, SMP CPU contention, external sensor app) | **PASS** — `5 / 5` (`100%`) detected with `FAIL` (`exit 1`) and accurate root-cause category |
| 4 | **False-Positive / False-Negative Evaluation** | Combined 5 identical-build + 5 regression-build trials | **PASS** — `0%` false-positive `FAIL` rate, `0%` false-negative rate |
| 5 | **Target Disconnection & Reconnection** | `TestCriticalPathAndHardening.test_unreachable_qnx_target_returns_disconnected_cleanly` (`port=19999`) + live `port=2222` health check | **PASS** — Clean `{connected: false, error: ...}` response with zero crash; live target reconnects cleanly |
| 6 | **Corrupt, Incomplete & Missing Traces** | `test_empty_trace_marks_integrity_false`, `test_dropped_trace_buffers_marks_integrity_false`, `test_incomplete_job_window_is_tracked_not_corrupted`, `test_missing_markers_returns_inconclusive_critical_path` | **PASS** — `integrity_ok=False` set, incomplete windows tracked separately, `INCONCLUSIVE` emitted instead of guessing |
| 7 | **High-Variance `INCONCLUSIVE` Results** | `test_inconclusive_on_high_baseline_variance` + live Repeatability Trial 4 (`p=0.530`) | **PASS** — Returns `GateStatus.INCONCLUSIVE` (`exit 2`) |
| 8 | **Invalid Configurations** | Adversarial HTTP `POST /api/runs/execute` with `deadline_us=-50`, missing custom binary paths, and unknown run ID | **PASS** — Clean `400 Bad Request` / `404 Not Found` JSON errors |
| 9 | **Concurrent Experiment Protection** | Non-blocking `threading.Lock` in `chronoguard/server.py` | **PASS** — Serializes live QNX target access, returns `409 Conflict` when busy |
| 10 | **Timeout, Cancellation & Cleanup** | `orchestrator.cleanup_target_processes()` (`slay -f cg_baseline cg_candidate cg_interferer tracelogger`) on `TimeoutExpired` / non-zero exit | **PASS** — No orphan FIFO threads left on QNX 8.0 target |
| 11 | **Instrumentation & Trace Overhead** | Phase A vs Phase B median comparison across 5 live trials | **PASS** — Measured `0.00% – 3.39%` (mean `1.28%`); `test_excessive_trace_overhead_returns_inconclusive` guards `> 25%` |
| 12 | **Clean Installation & Reproducible Execution** | Fresh `python3 -m venv` + `pip install -e .` + `chronoguard --help` + `unittest` (15/15) | **PASS** — Zero external Python runtime dependencies |

---

## Known Limitations & Honest Engineering Scope
1. **Virtualization Noise:** QEMU/KVM introduces host scheduling jitter compared to bare-metal hardware; ChronoGuard mitigates this via repeated runs, warm-up, Mann-Whitney U, and `INCONCLUSIVE` gating, but bare-metal target hardware is still required for safety certification.
2. **Application Contract:** Arbitrary uninstrumented third-party QNX binaries without stdout JSONL timing or `TraceEvent(100/101)` markers can still be traced at the kernel level, but per-job critical-path reconstruction requires the lightweight 4-line ChronoGuard integration contract documented in `docs/ARCHITECTURE.md`.
3. **Target Architecture:** Verified on `x86_64` QNX 8.0 (`gcc_ntox86_64`). `aarch64le` (e.g., Raspberry Pi 4) is supported by QNX SDP 8.0 `qcc -Vgcc_ntoaarch64le` and ChronoGuard's SSH orchestrator, but has not been executed on physical ARM hardware in this test environment.
