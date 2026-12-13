# Mizan Engine — Final Regression & Acceptance Gate Report

> **Integration Branch:** `feat/stitch-workstation-showcase`
> **Rollback Checkpoints:** `checkpoint-pre-stitch-7cf8d7b` (`origin/main` at `7cf8d7b`, green hosted CI run `49096445516`), `backup-local-ci-f282c9d` (`f282c9d`), `backup-dark-workbench-wip` (`4547f1e`)
> **Backend Diff Check:** `git diff checkpoint-pre-stitch-7cf8d7b -- chronoguard/ target/ examples/ tests/` — **0 bytes modified**

---

## 1. Automated Test & Build Results

| Verification Check | Command | Observed Result |
|---|---|---|
| **Python Backend, Causal & Security Suite** | `python3 -m unittest discover -s tests -v` (WSL Python 3.12) | **37 / 37 PASSED** (`2.254s`) |
| **Frontend Integration Tests** | `npm.cmd test` (`node scripts/run-tests.mjs` -> `node:test` + `esbuild` + `react-dom/server`) | **15 / 15 PASSED** (`1.537s`) |
| **TypeScript + Vite Production Build** | `npm.cmd run build` (`tsc && vite build`) | **PASSED** (`4.99s`, 0 errors, lazy-loaded chunks) |
| **GitHub Actions CI Workflow** | `.github/workflows/chronoguard-ci.yml` (`npm ci && npm test && npm run build`) | **UPDATED** (frontend tests wired into `unit-tests` job) |
| **Clean Isolated `venv` Package Install** | `pip install --no-build-isolation --no-deps .` + `chronoguard --help` | **PASSED** (`CLEAN_INSTALL_OK`) |
| **Offline Backend Verdict Parity** | `chronoguard analyze` on `baseline-clean`, `regression-mutex-pi`, `adv-transitive-pi` | **PASSED** (`PASS 0`, `FAIL 1`, `FAIL 1` — exact P95 match `2506.718 us`) |

---

## 2. Live QNX 8.0 Execution via Redesigned UI (`05 · Experiment Studio`)

- **Target:** `127.0.0.1:2222` (`QNX noname 8.0.0 2026/10/30-09:10:05EDT x86pc x86_64`, `procnto-smp-instr`, 2-vCPU QEMU/KVM)
- **Verified Live Scenarios Executed Through UI:**
  1. **Clean Baseline `PASS [0]`** (`cg-baseline-vs-baseline-20261213T112459Z`): `baseline` vs `baseline` (`runs=2, iterations=30, warmup=5, deadline=2500`) -> `PASS [0]`, P95 `898.1 -> 992.0 us` (`+10.4%`), P99 `1085.5 us`, `0 / 60` misses, `0` functional errors.
  2. **Live `INCONCLUSIVE [2]`** (`cg-baseline-vs-baseline-20261213T112551Z`): `runs=1, iterations=15 < 30 min_samples_per_run` -> `INCONCLUSIVE [2]` rendered cleanly on `01 · Release Gate` and `02 · Regression`.
  3. **IPC Regression `FAIL [1]`** (`cg-baseline-vs-ipc_delay-20261213T111144Z`): `FAIL [1]`, `60 / 60` misses, P95 `776.6 -> 3378.0 us` (`+335.0%`), `IPC_SERVICE_DELAY`, `CP:RECONSTRUCTED` (`IPC_WAIT +2685.6 us`, `+99.3%` share).
  4. **Live Transitive Priority Inversion `FAIL [1]`** (`cg-baseline-vs-transitive_pi-20261213T112651Z`): `FAIL [1]`, P95 `878.0 -> 2367.8 us` (`+169.7%`), P99 `2457.2 us`, `1 / 60` misses, `TRANSITIVE_PRIORITY_INVERSION` reconstructed in `03 · Causal Graph` (23 edges, 15 threads).
  5. **Live Exact AB/BA Deadlock `FAIL [1]`** (`cg-baseline-vs-deadlock_ab_ba-20261213T112810Z`): `FAIL [1]`, P95 `841.3 -> 151183.9 us` (`+17869.5%`), `30 / 30` misses, `CONFIRMED_DEADLOCK_CYCLE` banner + antiparallel circular `SYNC_MUTEX_LOCK` wait-for arrows (`6545430:4 <-> 6545430:5`).
  6. **Live Authorized External Custom Binary `FAIL [1]`** (`cg-baseline-vs-mutex_contention-20261213T112930Z`, server launched with `--enable-custom-binaries`):
     - Negative path (`../etc/passwd`): HTTP `400` (`Custom binary paths must reside inside allowed directories (examples/ or target/build/).`).
     - Valid compiled binaries (`examples/external_app/build/ext_sensor_baseline` vs `ext_sensor_candidate`, `runs=2, iterations=35, warmup=5`): `FAIL [1]`, `70 / 70` misses (`100%`), `0 / 70` functional errors, P95 `352.6 -> 2750.1 us` (`+680.1%`), `DEADLINE_VIOLATION` + `EXECUTION_SLOWDOWN`, `CP:RECONSTRUCTED`.
- **Artifact Verification (`cg-baseline-vs-mutex_contention-20261213T112930Z`):** `report.json` (`21,667 B`) and `report.md` (`4,298 B`) downloaded `200 OK`; `junit.xml` returned `Content-Type: application/xml` (`Content-Disposition: ...-junit.xml`); `candidate.kev` rejected with HTTP `400` (`Unsupported artifact`).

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
| **G8** | New frontend integration tests pass | **PASS** | `15 / 15` tests in `dashboard/tests/workstation.integration.test.tsx` pass (`npm.cmd test`), wired into `.github/workflows/chronoguard-ci.yml` |
| **G9** | All five Stitch workspaces visually verified | **PASS** | Verified at `1440x900`, `1280x720`, and `900x800` in browser (`0` console errors); screenshots captured for all 5 workspaces |
| **G10** | Genuine QNX execution verified through the new UI | **PASS** | Executed live `PASS [0]`, `INCONCLUSIVE [2]`, `ipc_delay FAIL [1]`, `transitive_pi FAIL [1]`, `deadlock_ab_ba CONFIRMED_DEADLOCK_CYCLE FAIL [1]`, and live `Custom QNX Binary` `FAIL [1]` |
| **G11** | External application workflow preserved | **PASS** | Live `ext_sensor_baseline` vs `ext_sensor_candidate` run `FAIL [1]` (`70/70` misses, `0` func err) + `../etc/passwd` `400` guard + `403` default-disabled guard |
| **G12** | Supported forensic exports verified | **PASS** | `report.json` (`21,667 B`) and `report.md` (`4,298 B`) downloaded `200 OK`; `junit.xml` returned `application/xml`; `.kev` rejected (`400`); `test_report_exporters` verifies XML body |
| **G13** | Accessibility and performance checked | **PASS** | Keyboard focus, `Escape` handlers, `aria-*` roles, `prefers-reduced-motion`, and lazy-loaded Vite chunks (`212.95 kB` entry) verified |
| **G14** | Competitive claims bounded by actual evidence | **PASS** | Fair comparison with `kevscope`, `qnx-rtcheck`, QNX System Profiler, Percepio, and Rapita RVS in `01 · Release Gate` |
| **G15** | Clean production build and release readiness | **PASS** | `tsc && vite build` passed (`4.99s`), `37/37` Python + `15/15` frontend tests pass, `CLEAN_INSTALL_OK` |

---

## 4. Remaining Limitations (Honestly Disclosed)
1. **Virtualized QNX 8.0 Target Only:** Live execution is verified on `x86_64` QNX 8.0 (`procnto-smp-instr`) under QEMU/KVM; physical ARM64/x86 hardware execution remains an external hardware blocker (`aarch64le` cross-compilation is verified).
2. **Endurance Timebox:** Continuous live soak is verified for `5m 43s` (`30,000` jobs); `30`-minute and `60`-minute endurance campaigns were not executed due to hackathon timeboxing.
3. **Hosted CI Scope:** GitHub-hosted `ubuntu-latest` CI runs unit tests, package install, and frontend build (`run 49096445516`); automated native QNX target CI requires a self-hosted runner attached to an authorized QNX 8.0 target.
4. **Raw `.kev` / `*_trace.txt` Downloads:** Retained on local target host (`runs/<run_id>/`) and intentionally not exposed via HTTP `/api/runs/:id/artifact/`.
5. **Unpushed Integration Branch:** All new Stitch UI and documentation deliverables reside on local branch `feat/stitch-workstation-showcase` awaiting explicit user authorization before merging/pushing to `origin/main`.
