# Third-Party Open-Source & SDK Notices

Mizan Engine (Python package and CLI: `chronoguard`) is released under the **MIT License** (see `LICENSE`).

## Host Backend & CLI
- **Python 3 Standard Library** — PSF License (zero third-party runtime Python packages required).

## Engineering Dashboard (`dashboard/`)
- **React & ReactDOM** — MIT License (Meta Platforms, Inc.)
- **Recharts** — MIT License
- **Lucide React** — ISC License
- **Vite, esbuild & TypeScript** — MIT / Apache-2.0 Licenses (`esbuild` is installed via Vite and also used by `dashboard/scripts/run-tests.mjs` for TypeScript/JSX test execution)
- **Inter & JetBrains Mono** — SIL Open Font License 1.1 (referenced via standard font stacks / stylesheet)

## Target RTOS & Toolchain (Not Bundled)
- **QNX Software Development Platform (SDP) 8.0** (`qcc`, `tracelogger`, `traceprinter`, `mkqnximage`, `procnto-smp-instr`) is proprietary software provided by BlackBerry QNX under the QNX Development License Agreement (including the free non-commercial QNX Everywhere license). Users install QNX SDP 8.0 independently via QNX Software Center; no proprietary QNX binaries are redistributed in this repository.
