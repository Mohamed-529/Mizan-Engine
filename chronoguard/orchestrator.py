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
            f"-o ConnectTimeout=8 -o LogLevel=ERROR -i {shlex.quote(self.target.ssh_key)}"
        )

    def ssh_exec(self, remote_cmd: str, timeout: int = 90) -> subprocess.CompletedProcess:
        script = (
            f"ssh {self._ssh_opts()} -p {int(self.target.port)} -- "
            f"{shlex.quote(self.target.user)}@{shlex.quote(self.target.host)} "
            f"{shlex.quote(remote_cmd)}"
        )
        return self._run_host_bash(script, timeout=timeout)

    def scp_push(self, local_path: Path, remote_path: str, timeout: int = 60) -> subprocess.CompletedProcess:
        wsl_src = _win_to_wsl_path(local_path)
        script = (
            f"scp {self._ssh_opts()} -P {self.target.port} "
            f"{shlex.quote(wsl_src)} "
            f"{shlex.quote(self.target.user)}@{shlex.quote(self.target.host)}:{shlex.quote(remote_path)}"
        )
        return self._run_host_bash(script, timeout=timeout)

    def scp_pull(self, remote_path: str, local_path: Path, timeout: int = 60) -> subprocess.CompletedProcess:
        local_path.parent.mkdir(parents=True, exist_ok=True)
        wsl_dst = _win_to_wsl_path(local_path)
        script = (
            f"scp {self._ssh_opts()} -P {self.target.port} "
            f"{shlex.quote(self.target.user)}@{shlex.quote(self.target.host)}:{shlex.quote(remote_path)} "
            f"{shlex.quote(wsl_dst)}"
        )
        return self._run_host_bash(script, timeout=timeout)

    def check_health(self) -> Dict[str, object]:
        res = self.ssh_exec("uname -a && pidin info | head -n 5 && which tracelogger", timeout=15)
        if res.returncode != 0:
            return {
                "connected": False,
                "error": (res.stderr or res.stdout or "SSH connection failed").strip(),
                "host": f"{self.target.host}:{self.target.port}",
            }
        lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
        uname = lines[0] if lines else "QNX 8.0"
        return {
            "connected": True,
            "host": f"{self.target.host}:{self.target.port}",
            "uname": uname,
            "info": lines[1:],
        }

    def ensure_reference_binaries_built(self) -> Tuple[Path, Path]:
        workload = self.target_bin_dir / "cg_workload"
        interferer = self.target_bin_dir / "cg_interferer"
        if not workload.exists() or not interferer.exists():
            wsl_target = _win_to_wsl_path(self.workspace_root / "target")
            res = self._run_host_bash(
                f"set -e; source {shlex.quote(self.target.qnx_sdp_env)}; cd {shlex.quote(wsl_target)}; make",
                timeout=90,
            )
            if res.returncode != 0:
                raise RuntimeError(f"Failed to cross-compile target agent with qcc:\n{res.stderr}\n{res.stdout}")
        return workload, interferer

    def deploy_binary(self, local_bin: Path, remote_name: str) -> str:
        self.ssh_exec(f"mkdir -p {shlex.quote(self.target.remote_dir)}", timeout=15)
        remote_path = f"{self.target.remote_dir}/{remote_name}"
        res = self.scp_push(local_bin, remote_path)
        if res.returncode != 0:
            raise RuntimeError(f"SCP push failed for {local_bin}: {res.stderr}")
        self.ssh_exec(f"chmod +x {shlex.quote(remote_path)}", timeout=15)
        return remote_path

    def parse_jsonl_output(self, text: str) -> Tuple[Dict[str, object], List[SampleRecord]]:
        meta: Dict[str, object] = {}
        samples: List[SampleRecord] = []
        for line in text.splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("type") == "meta":
                meta = row
            elif row.get("type") == "sample":
                samples.append(
                    SampleRecord(
                        job_id=int(row.get("job_id", len(samples))),
                        total_us=float(row["total_us"]),
                        mutex_wait_us=float(row.get("mutex_wait_us", 0.0)),
                        ipc_us=float(row.get("ipc_us", 0.0)),
                        compute_us=float(row.get("compute_us", 0.0)),
                        deadline_us=float(row.get("deadline_us", 0.0)),
                        deadline_missed=bool(row.get("deadline_missed", 0)),
                        functional_ok=bool(row.get("functional_ok", 1)),
                        release_jitter_us=float(row.get("release_jitter_us", 0.0)),
                    )
                )
        return meta, samples

    def cleanup_target_processes(self) -> None:
        """Best-effort cleanup of stray ChronoGuard workloads or tracelogger on QNX 8.0 target."""
        try:
            self.ssh_exec(
                "slay -f cg_baseline cg_candidate cg_interferer tracelogger 2>/dev/null || true",
                timeout=10,
            )
        except Exception:
            pass

    def _run_clean_pass(
        self,
        remote_cmd: str,
        runs: int,
        interferer_cmd: Optional[str] = None,
        cmd_timeout: int = 90,
    ) -> Tuple[Dict[str, object], List[SampleRecord], List[str]]:
        all_samples: List[SampleRecord] = []
        raw_lines: List[str] = []
        last_meta: Dict[str, object] = {}
        for r in range(runs):
            if interferer_cmd:
                cmd = f"({interferer_cmd}) & IPID=$!; {remote_cmd}; wait $IPID 2>/dev/null || true"
            else:
                cmd = remote_cmd
            try:
                res = self.ssh_exec(cmd, timeout=cmd_timeout)
            except subprocess.TimeoutExpired as exc:
                self.cleanup_target_processes()
                raise TimeoutError(
                    f"QNX target execution timed out after {cmd_timeout}s (run {r+1}/{runs}); remote processes cleaned up."
                ) from exc
            if res.returncode != 0:
                self.cleanup_target_processes()
                raise RuntimeError(f"QNX target execution failed (run {r+1}/{runs}): {res.stderr}")
            raw_lines.append(res.stdout)
            meta, samples = self.parse_jsonl_output(res.stdout)
            if meta:
                last_meta = meta
            # Assign monotonically increasing job_id across repeated runs so variable-length runs never collide
            for s in samples:
                s.job_id = len(all_samples)
                all_samples.append(s)
        return last_meta, all_samples, raw_lines

    def _run_traced_pass(
        self,
        remote_cmd: str,
        label: str,
        run_dir: Path,
        trace_seconds: int = 2,
        interferer_cmd: Optional[str] = None,
    ) -> Tuple[Dict[str, object], List[SampleRecord], TraceSummary]:
        if not _RE_SAFE_RUN_ID.match(label):
            raise ValueError(f"Invalid trace label: {label!r}")
        remote_kev = f"/dev/shmem/cg_{label}.kev"
        remote_out = f"{self.target.remote_dir}/{label}_traced.jsonl"
        if interferer_cmd:
            inner = f"({interferer_cmd}) & IPID=$!; {remote_cmd} > {shlex.quote(remote_out)}; wait $IPID 2>/dev/null || true"
        else:
            inner = f"{remote_cmd} > {shlex.quote(remote_out)}"

        q_kev = shlex.quote(remote_kev)
        q_out = shlex.quote(remote_out)
        trace_script = (
            f"rm -f {q_kev} {q_out}; "
            f"/system/bin/tracelogger -w -s {int(trace_seconds)} -f {q_kev} & "
            f"TLPID=$!; sleep 0.15; {inner}; wait $TLPID 2>/dev/null || true; "
            f"ls -l {q_kev}"
        )
        res = self.ssh_exec(trace_script, timeout=90)
        if res.returncode != 0:
            return (
                {},
                [],
                TraceSummary(
                    trace_file=str(run_dir / f"{label}.txt"),
                    total_events=0,
                    duration_us=0.0,
                    cycles_per_sec=1_000_000_000,
                    target_pid=None,
                    integrity_ok=False,
                    integrity_warnings=[f"tracelogger capture failed: {res.stderr.strip()}"],
                ),
            )

        local_kev = run_dir / f"{label}.kev"
