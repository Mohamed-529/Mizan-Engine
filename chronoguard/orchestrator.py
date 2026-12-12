"""
ChronoGuard — Real QNX 8.0 Target Orchestrator (SSH/SCP + tracelogger + traceprinter).

Executes the two-phase overhead-controlled protocol against a real QNX 8.0 target:
  Phase A: Clean repeated measurement runs (ClockCycles() without tracelogger)
  Phase B: Instrumented diagnostic capture runs (tracelogger -w + TraceEvent() -> traceprinter)

Supports BOTH:
  - Built-in ChronoGuard QNX 8.0 reference workloads (baseline, mutex_contention,
    ipc_delay, cpu_contention, exec_slowdown)
  - Any user-supplied QNX 8.0 binary (baseline_binary / candidate_binary + args)
    with optional controlled interference (cg_interferer).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

_RE_SAFE_RUN_ID = re.compile(r"^[a-zA-Z0-9._-]{1,80}$")
_RE_SAFE_HOST_USER = re.compile(r"^[a-zA-Z0-9._][a-zA-Z0-9._-]{0,127}$")

ALLOWED_WORKLOAD_MODES = frozenset(
    {
        "baseline",
        "exec_slowdown",
        "ipc_delay",
        "mutex_contention",
        "cpu_contention",
        "transitive_pi",
        "tail_spike",
        "memory_pressure",
        "soak_drift",
        "deadlock_ab_ba",
        "combined_fault",
    }
)


def is_path_within(child: Path, parent: Path) -> bool:
    """Return True iff `child` resolves inside `parent` (prevents sibling-prefix traversal)."""
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def validate_target_config(target: "TargetConfig") -> None:
    """Validate SSH host, user, and port to prevent SSH option injection (CWE-88)."""
    if not _RE_SAFE_HOST_USER.match(target.host):
        raise ValueError(f"Invalid target host (disallowed characters or leading '-'): {target.host!r}")
    if not _RE_SAFE_HOST_USER.match(target.user):
        raise ValueError(f"Invalid target user (disallowed characters or leading '-'): {target.user!r}")
    if not (1 <= int(target.port) <= 65535):
        raise ValueError(f"Invalid SSH port (must be 1..65535): {target.port!r}")


def sanitize_cli_args(raw_args: str) -> str:
    """Safely tokenize and shell-quote user CLI arguments to prevent remote command injection."""
    if not raw_args or not raw_args.strip():
        return ""
    tokens = shlex.split(raw_args)
    for tok in tokens:
        if any(ch in tok for ch in (";", "&", "|", "`", "$(", "\n", "\r")):
            raise ValueError(f"Disallowed shell metacharacter in argument token: {tok!r}")
    return " ".join(shlex.quote(tok) for tok in tokens)


def validate_elf_binary(path: Path, max_bytes: int = 10 * 1024 * 1024) -> None:
    """Verify that a custom user binary is a bounded-size x86_64/aarch64 ELF executable."""
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Binary not found: {path}")
    size = path.stat().st_size
    if size < 64 or size > max_bytes:
        raise ValueError(f"Binary size {size} bytes outside safe bounds (64..{max_bytes}): {path}")
    with path.open("rb") as fh:
        hdr = fh.read(20)
    if len(hdr) < 20 or hdr[:4] != b"\x7fELF":
        raise ValueError(f"File is not a valid ELF executable: {path}")
    # ELF64 (class=2), little-endian (data=1), e_machine at bytes 18..20: 62=x86_64, 183=aarch64
    e_class = hdr[4]
    e_data = hdr[5]
    if e_class != 2 or e_data != 1:
        raise ValueError(f"Only 64-bit little-endian ELF binaries are supported (class={e_class}, data={e_data}).")
    e_machine = int.from_bytes(hdr[18:20], "little")
    if e_machine not in (62, 183):
        raise ValueError(f"Unsupported ELF architecture e_machine={e_machine} (expected x86_64=62 or aarch64=183).")

from .causal_graph import build_causal_graph
from .critical_path import compute_critical_path_diff
from .gate import (
    evaluate_release_gate,
    write_json_report,
    write_junit_xml,
    write_markdown_report,
)
from .models import (
    EnvironmentFingerprint,
    GateVerdict,
    SampleRecord,
    TimingContract,
    TraceSummary,
)
from .stats_engine import compare_distributions, summarize_samples
from .trace_parser import parse_traceprinter_file


@dataclass
class TargetConfig:
    host: str = "127.0.0.1"
    port: int = 2222
    user: str = "root"
    ssh_key: str = "/root/.ssh/id_qnx"
    qnx_sdp_env: str = "/opt/qnx/qnx800/qnxsdp-env.sh"
    remote_dir: str = "/tmp/chronoguard"
    use_wsl: bool = os.name == "nt"
    wsl_distro: str = "Ubuntu-24.04"
    wsl_user: str = "root"


def _win_to_wsl_path(p: str | Path) -> str:
    raw = str(Path(p).resolve())
    if os.name != "nt":
        return raw
    if len(raw) >= 2 and raw[1] == ":":
        drive = raw[0].lower()
        rest = raw[2:].replace("\\", "/")
        return f"/mnt/{drive}{rest}"
    return raw.replace("\\", "/")


def _sha256_file(path: Path) -> str:
    if not path.exists():
        return ""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class QNXOrchestrator:
    def __init__(self, target: TargetConfig, workspace_root: Path):
        validate_target_config(target)
        self.target = target
        self.workspace_root = workspace_root.resolve()
        self.target_bin_dir = self.workspace_root / "target" / "build" / "gcc_ntox86_64"

    def _run_host_bash(self, script: str, timeout: int = 120) -> subprocess.CompletedProcess:
        if self.target.use_wsl:
            cmd = [
                "wsl",
                "-d",
                self.target.wsl_distro,
                "-u",
                self.target.wsl_user,
                "--",
                "bash",
                "-lc",
                script,
            ]
        else:
            cmd = ["bash", "-lc", script]
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )

    def _ssh_opts(self) -> str:
        return (
            f"-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null "
