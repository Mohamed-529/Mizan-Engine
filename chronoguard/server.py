"""
ChronoGuard — Local REST API & Engineering Dashboard Server.

Pure Python stdlib ThreadingHTTPServer (zero external runtime dependencies).
Serves real forensic bundles from `runs/`, triggers live QNX 8.0 experiments,
and hosts the compiled React dashboard from `dashboard/dist/`.
"""

from __future__ import annotations

import json
import math
import mimetypes
import threading
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict

from .models import TimingContract
from .orchestrator import (
    ALLOWED_WORKLOAD_MODES,
    _RE_SAFE_RUN_ID,
    QNXOrchestrator,
    TargetConfig,
    is_path_within,
    sanitize_cli_args,
    validate_elf_binary,
)


def _load_runs_index(runs_dir: Path) -> list[Dict[str, Any]]:
    if not runs_dir.exists():
        return []
    items = []
    for sub in sorted(runs_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if not sub.is_dir():
            continue
        rep = sub / "report.json"
        if not rep.exists():
            continue
        try:
            data = json.loads(rep.read_text(encoding="utf-8"))
            items.append(
                {
                    "run_id": data.get("run_id", sub.name),
                    "status": data.get("status", "INCONCLUSIVE"),
                    "exit_code": data.get("exit_code", 2),
                    "timestamp_utc": data.get("environment", {}).get("timestamp_utc", ""),
                    "p95_base_us": data.get("comparison", {}).get("baseline", {}).get("p95_us", 0.0),
                    "p95_cand_us": data.get("comparison", {}).get("candidate", {}).get("p95_us", 0.0),
                    "p95_delta_pct": data.get("comparison", {}).get("p95_delta_pct", 0.0),
                    "deadline_misses": data.get("comparison", {}).get("candidate", {}).get("deadline_misses", 0),
                    "findings": [f.get("category") for f in data.get("findings", [])],
                }
            )
        except Exception:
            continue
    return items


def make_http_server(
    workspace_root: Path,
    target: TargetConfig,
    host: str = "127.0.0.1",
    port: int = 8080,
    enable_custom_binaries: bool = False,
    allow_remote_bind: bool = False,
) -> ThreadingHTTPServer:
    if host not in ("127.0.0.1", "localhost", "::1") and not allow_remote_bind:
        raise ValueError(
            f"Refusing to bind API to non-loopback address {host!r} without --allow-remote-bind. "
            "ChronoGuard API executes QNX target commands and is loopback-only by default."
        )
    workspace_root = workspace_root.resolve()
    runs_dir = workspace_root / "runs"
    dist_dir = workspace_root / "dashboard" / "dist"
    allowed_bin_dirs = [
        (workspace_root / "examples").resolve(),
        (workspace_root / "target" / "build").resolve(),
    ]
    orch = QNXOrchestrator(target, workspace_root)
    exec_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            print(f"[ChronoGuard API] {self.address_string()} - {fmt % args}")

        def _cors_origin(self) -> str:
            origin = self.headers.get("Origin", "")
            bound_port = self.server.server_address[1]
            allowed_origins = {f"http://127.0.0.1:{bound_port}", f"http://localhost:{bound_port}"}
            return origin if origin in allowed_origins else f"http://127.0.0.1:{bound_port}"

        def _add_security_headers(self, include_cors: bool = True) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            if include_cors:
                self.send_header("Access-Control-Allow-Origin", self._cors_origin())
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

        def _send_json(self, payload: Any, status: int = 200) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self._add_security_headers(include_cors=True)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self) -> None:
            self.send_response(HTTPStatus.NO_CONTENT)
            self._add_security_headers(include_cors=True)
            self.end_headers()

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path

            if path == "/api/health":
                self._send_json(orch.check_health())
                return

            if path == "/api/runs":
                self._send_json({"runs": _load_runs_index(runs_dir)})
                return

            if path.startswith("/api/runs/"):
                parts = [p for p in path.split("/") if p]
                # /api/runs/<run_id>
                if len(parts) == 3:
                    run_id = urllib.parse.unquote(parts[2])
                    if not _RE_SAFE_RUN_ID.match(run_id):
                        self._send_json({"error": "Invalid run_id"}, status=400)
                        return
                    run_path = (runs_dir / run_id).resolve()
                    if not is_path_within(run_path, runs_dir) or not (run_path / "report.json").exists():
                        self._send_json({"error": "Run not found"}, status=404)
                        return
                    report = json.loads((run_path / "report.json").read_text(encoding="utf-8"))
                    samples = {}
                    if (run_path / "samples.json").exists():
                        samples = json.loads((run_path / "samples.json").read_text(encoding="utf-8"))
                    self._send_json({"report": report, "samples": samples})
                    return

                # /api/runs/<run_id>/artifact/<filename>
                if len(parts) == 5 and parts[3] == "artifact":
                    run_id = urllib.parse.unquote(parts[2])
                    fname = urllib.parse.unquote(parts[4])
                    if not _RE_SAFE_RUN_ID.match(run_id):
                        self._send_json({"error": "Invalid run_id"}, status=400)
                        return
                    if fname not in ("report.json", "report.md", "junit.xml"):
                        self._send_json({"error": "Unsupported artifact"}, status=400)
                        return
                    fpath = (runs_dir / run_id / fname).resolve()
                    if not is_path_within(fpath, runs_dir) or not fpath.exists():
                        self._send_json({"error": "Artifact not found"}, status=404)
                        return
                    raw = fpath.read_bytes()
                    ctype = mimetypes.guess_type(fname)[0] or "application/octet-stream"
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self._add_security_headers(include_cors=True)
                    self.send_header("Content-Disposition", f'attachment; filename="{run_id}-{fname}"')
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return

            # Serve built React dashboard static files
            if dist_dir.exists():
                rel = path.lstrip("/") or "index.html"
                candidate = (dist_dir / rel).resolve()
                if not candidate.exists() or not candidate.is_file() or not is_path_within(candidate, dist_dir):
                    candidate = dist_dir / "index.html"
                if candidate.exists():
                    raw = candidate.read_bytes()
                    ctype = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
