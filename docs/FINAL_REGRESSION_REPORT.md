# Mizan Engine — Final Regression & Acceptance Gate Report

> **Integration Branch:** `feat/stitch-workstation-showcase`
> **Rollback Checkpoints:** `checkpoint-pre-stitch-7cf8d7b` (`origin/main` at `7cf8d7b`, green hosted CI run `49096445516`), `backup-local-ci-f282c9d` (`f282c9d`), `backup-dark-workbench-wip` (`4547f1e`)
> **Backend Diff Check:** `git diff checkpoint-pre-stitch-7cf8d7b -- chronoguard/ target/ examples/ tests/` — **0 bytes modified**

---

## 1. Automated Test & Build Results

| Verification Check | Command | Observed Result |
|---|---|---|
| **Python Backend, Causal & Security Suite** | `python3 -m unittest discover -s tests -v` (WSL Python 3.12) | **37 / 37 PASSED** (`2.254s`) |
| **Frontend Integration Tests** | `npm.cmd test` (`node scripts/run-tests.mjs` -> `node:test` + `esbuild` + `react-dom/server`) | **7 / 7 PASSED** (`1.201s`) |
| **TypeScript + Vite Production Build** | `npm.cmd run build` (`tsc && vite build`) | **PASSED** (`7.27s`, 0 errors, lazy-loaded chunks) |
| **Clean Isolated `venv` Package Install** | `pip install --no-build-isolation --no-deps .` + `chronoguard --help` | **PASSED** (`CLEAN_INSTALL_OK`) |
| **Offline Backend Verdict Parity** | `chronoguard analyze` on `baseline-clean`, `regression-mutex-pi`, `adv-transitive-pi` | **PASSED** (`PASS 0`, `FAIL 1`, `FAIL 1` — exact P95 match `2506.718 us`) |

---

## 2. Live QNX 8.0 Execution via Redesigned UI (`05 · Experiment Studio`)

- **Target:** `127.0.0.1:2222` (`QNX noname 8.0.0 2026/10/30-09:10:05EDT x86pc x86_64`, `procnto-smp-instr`, 2-vCPU QEMU/KVM)
- **Configuration Submitted from UI:** `execution_type="reference"`, `baseline_mode="baseline"`, `candidate_mode="ipc_delay"`, `runs=2`, `iterations=30`, `warmup=5`, `deadline_us=2500`
- **Generated Run ID:** `cg-baseline-vs-ipc_delay-20261213T111144Z`
- **Observed Result:**
  - **Gate Verdict:** `FAIL [1]` (`exit_code = 1`, `60 / 60` deadline misses `> 2500 us`, `0` functional failures)
  - **P95 Latency:** Baseline `776.6 us` → Candidate `3378.0 us` (`+2601.4 us` / `+335.0%`, 95% CI `[2547.4, 2645.6] us`, `p=0.00e+00`)
  - **Findings:** `DEADLINE_VIOLATION` (`CRITICAL`, `100%`), `IPC_SERVICE_DELAY` (`HIGH`, `94%`), `THROUGHPUT_REGRESSION` (`HIGH`, `90%`)
  - **Critical-Path Diff:** `RECONSTRUCTED` (`IPC_WAIT` `+2685.60 us`, `+99.3%` share of regression)
- **Security Negative Test (UI):** Submitting `Custom QNX Binary` against default server returned HTTP `403` and displayed the disabled-by-default authorization boundary message in `05 · Experiment Studio`.
- **External Binary Verification:** Loaded `external-sensor-app-regression` in `01 · Release Gate` (`FAIL [1]`, P95 `447.4 -> 2750.1 us`, `+514.7%`, `90/90` misses, `CP:RECONSTRUCTED`).

---

## 3. Final Acceptance Gate Matrix (`G1`–`G15`)

| Gate | Requirement | Status | Supporting Evidence |
|---|---|---|---|
| **G1** | Every existing user functionality preserved | **PASS** | `docs/UI_FUNCTIONALITY_PARITY.md`; all endpoints, exports, 11 modes, custom binaries, charts, and timeline controls verified |
| **G2** | Every verified engineering capability has a discoverable UI location | **PASS** | `docs/ENGINEERING_SHOWCASE_MATRIX.md`; all 14 detection areas, 18 enums, 11 modes, soak/repeatability, competitive validation, and RTOS roadmap discoverable |
| **G3** | No fabricated metrics, findings, evidence or execution | **PASS** | All data bound to `/api/runs`, `/api/health`, `showcaseCatalog.ts` documented numbers, and `Evidence-Only` / `Unavailable` fallbacks |
| **G4** | Existing security protections preserved | **PASS** | `tests/test_security.py` + `tests/test_bug_hunter_fixes.py` pass; live UI confirmed `403` on custom binary by default |
| **G5** | Existing backend and CLI compatibility preserved | **PASS** | `0` bytes changed in `chronoguard/`, `target/`, `examples/`, `tests/`; `CLEAN_INSTALL_OK` |
| **G6** | Statistical and causal semantics unchanged | **PASS** | Offline `chronoguard analyze` parity verified on `baseline-clean`, `regression-mutex-pi`, and `adv-transitive-pi` |
| **G7** | All existing tests pass | **PASS** | `37 / 37` Python unit, causal graph, hardening, and security tests pass |
| **G8** | New frontend integration tests pass | **PASS** | `7 / 7` tests in `dashboard/tests/workstation.integration.test.tsx` pass (`npm.cmd test`) |
| **G9** | All five Stitch workspaces visually verified | **PASS** | Verified at `1440x900`, `1280x720`, and `900x800` in browser (`0` console errors); screenshots captured for all 5 workspaces |
| **G10** | Genuine QNX execution verified through the new UI | **PASS** | Live QNX 8.0 run `cg-baseline-vs-ipc_delay-20261213T111144Z` executed and inspected end-to-end |
| **G11** | External application workflow preserved | **PASS** | `Custom QNX Binary` configurator + `external-sensor-app-regression` verified in UI |
| **G12** | Supported forensic exports verified | **PASS** | `report.json` (`41,009 B`) and `report.md` (`4,300 B`) downloaded `200 OK` in browser; `junit.xml` verified via `test_report_exporters` and `cli_analyze` (browser sandbox blocks `.xml` file download dialog) |
| **G13** | Accessibility and performance checked | **PASS** | Keyboard focus, `Escape` handlers, `aria-*` roles, `prefers-reduced-motion`, and lazy-loaded Vite chunks (`211.58 kB` entry) verified |
| **G14** | Competitive claims bounded by actual evidence | **PASS** | Fair comparison with `kevscope`, `qnx-rtcheck`, QNX System Profiler, Percepio, and Rapita RVS in `01 · Release Gate` |
| **G15** | Clean production build and release readiness | **PASS** | `tsc && vite build` passed (`7.27s`), `37/37` Python + `7/7` frontend tests pass; hosted CI green on `7cf8d7bc` (`49096445516`) |

---

## 4. Remaining Limitations (Honestly Disclosed)
1. **Virtualized QNX 8.0 Target Only:** Live execution is verified on `x86_64` QNX 8.0 (`procnto-smp-instr`) under QEMU/KVM; physical ARM64/x86 hardware execution remains an external hardware blocker (`aarch64le` cross-compilation is verified).
2. **Endurance Timebox:** Continuous live soak is verified for `5m 43s` (`30,000` jobs); `30`-minute and `60`-minute endurance campaigns were not executed due to hackathon timeboxing.
3. **Hosted CI Scope:** GitHub-hosted `ubuntu-latest` CI runs unit tests, package install, and frontend build (`run 49096445516`); automated native QNX target CI requires a self-hosted runner attached to an authorized QNX 8.0 target.
4. **Raw `.kev` / `*_trace.txt` Downloads:** Retained on local target host (`runs/<run_id>/`) and intentionally not exposed via HTTP `/api/runs/:id/artifact/`.
5. **Unpushed Integration Branch:** All new Stitch UI and documentation deliverables reside on local branch `feat/stitch-workstation-showcase` awaiting explicit user authorization before merging/pushing to `origin/main`.
