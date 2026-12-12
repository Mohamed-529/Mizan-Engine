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
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self._add_security_headers(include_cors=False)
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return

            self._send_json({"error": "Not found"}, status=404)

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != "/api/runs/execute":
                self._send_json({"error": "Not found"}, status=404)
                return

            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json({"error": "Invalid Content-Length header."}, status=400)
                return
            if length < 0:
                self._send_json({"error": "Negative Content-Length header rejected."}, status=400)
                return
            if length > 65536:
                self._send_json({"error": "Request body exceeds 64 KB safety limit."}, status=413)
                return
            raw_body = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except json.JSONDecodeError:
                self._send_json({"error": "Invalid JSON body"}, status=400)
                return
            if not isinstance(payload, dict):
                self._send_json({"error": "JSON payload must be an object."}, status=400)
                return

            exec_type = str(payload.get("execution_type", "reference"))
            b_mode = str(payload.get("baseline_mode", "baseline"))
            c_mode = str(payload.get("candidate_mode", "mutex_contention"))
            b_bin_path = None
            c_bin_path = None
            b_extra = str(payload.get("baseline_args", "")).strip()
            c_extra = str(payload.get("candidate_args", "")).strip()

            if exec_type == "custom_binary":
                if not enable_custom_binaries:
                    self._send_json(
                        {
                            "error": "Custom binary execution over HTTP API is disabled by default. "
                            "Restart server with --enable-custom-binaries for trusted local developer use."
                        },
                        status=403,
                    )
                    return
                raw_b = str(payload.get("baseline_binary", "")).strip()
                raw_c = str(payload.get("candidate_binary", "")).strip()
                if not raw_b or not raw_c:
                    self._send_json({"error": "Both baseline_binary and candidate_binary paths are required."}, status=400)
                    return
                b_bin_path = (workspace_root / raw_b).resolve() if not Path(raw_b).is_absolute() else Path(raw_b).resolve()
                c_bin_path = (workspace_root / raw_c).resolve() if not Path(raw_c).is_absolute() else Path(raw_c).resolve()
                if not any(is_path_within(b_bin_path, d) for d in allowed_bin_dirs) or not any(
                    is_path_within(c_bin_path, d) for d in allowed_bin_dirs
                ):
                    self._send_json(
                        {"error": "Custom binary paths must reside inside allowed directories (examples/ or target/build/)."},
                        status=400,
                    )
                    return
                try:
                    validate_elf_binary(b_bin_path)
                    validate_elf_binary(c_bin_path)
                except (FileNotFoundError, ValueError) as exc:
                    self._send_json({"error": str(exc)}, status=400)
                    return
            elif exec_type == "reference":
                if b_mode not in ALLOWED_WORKLOAD_MODES or c_mode not in ALLOWED_WORKLOAD_MODES:
                    self._send_json({"error": f"Mode must be one of {sorted(ALLOWED_WORKLOAD_MODES)}"}, status=400)
                    return
            else:
                self._send_json({"error": "execution_type must be 'reference' or 'custom_binary'"}, status=400)
                return

            try:
                sanitize_cli_args(b_extra)
                sanitize_cli_args(c_extra)
            except ValueError as exc:
                self._send_json({"error": f"Unsafe CLI arguments rejected: {exc}"}, status=400)
                return

            try:
                deadline_val = float(payload.get("deadline_us", 2500.0))
                max_p95_val = float(payload.get("max_p95_us", max(2000.0, deadline_val * 0.8)))
                max_p99_val = float(payload.get("max_p99_us", max(2400.0, deadline_val * 0.96)))
                runs_val = int(payload.get("runs", 2))
                iters_val = int(payload.get("iterations", 45))
                warmup_val = int(payload.get("warmup", 10))
            except (TypeError, ValueError):
                self._send_json({"error": "Invalid numeric contract parameter."}, status=400)
                return

            if (
                not math.isfinite(deadline_val)
                or not math.isfinite(max_p95_val)
                or not math.isfinite(max_p99_val)
                or deadline_val <= 0
                or max_p95_val <= 0
                or max_p99_val <= 0
                or runs_val < 1
                or runs_val > 10
                or iters_val < 10
                or iters_val > 500
                or warmup_val < 0
            ):
                self._send_json(
                    {"error": "Invalid contract bounds: finite positive thresholds, 1<=runs<=10, 10<=iterations<=500, warmup>=0."},
                    status=400,
                )
                return

            contract = TimingContract(
                name=str(payload.get("name", f"{b_mode}-vs-{c_mode}")),
                deadline_us=deadline_val,
                max_p95_us=max_p95_val,
                max_p99_us=max_p99_val,
                runs=runs_val,
                iterations=iters_val,
                warmup=warmup_val,
            )
            inject_intf = bool(payload.get("inject_interferer", False))

            if not exec_lock.acquire(blocking=False):
                self._send_json(
                    {"error": "Another live QNX 8.0 experiment is currently running. Wait for it to finish."},
                    status=409,
                )
                return

            try:
                verdict, run_dir = orch.execute_ab_experiment(
                    contract=contract,
                    baseline_mode=b_mode,
                    candidate_mode=c_mode,
                    baseline_binary=b_bin_path,
                    candidate_binary=c_bin_path,
                    baseline_extra_args=b_extra,
                    candidate_extra_args=c_extra,
                    inject_interferer=inject_intf,
                )
                samples = json.loads((run_dir / "samples.json").read_text(encoding="utf-8"))
                self._send_json({"report": verdict.to_dict(), "samples": samples}, status=200)
            except Exception as exc:
                print(f"[ChronoGuard API ERROR] {type(exc).__name__}: {exc}")
                self._send_json({"error": "Experiment execution failed; check server logs for details."}, status=500)
            finally:
                exec_lock.release()

    return ThreadingHTTPServer((host, port), Handler)


def serve_dashboard(
    workspace_root: Path,
    target: TargetConfig,
    host: str = "127.0.0.1",
    port: int = 8080,
    enable_custom_binaries: bool = False,
    allow_remote_bind: bool = False,
) -> None:
    server = make_http_server(
        workspace_root=workspace_root,
        target=target,
        host=host,
        port=port,
        enable_custom_binaries=enable_custom_binaries,
        allow_remote_bind=allow_remote_bind,
    )
    print(f"[ChronoGuard] Dashboard & API listening on http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
