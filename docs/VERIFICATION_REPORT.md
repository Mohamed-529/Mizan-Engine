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
