"""
ChronoGuard CLI — Headless CI/CD Release Gate, Offline Analyzer, and Dashboard Server.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .causal_graph import build_causal_graph
from .critical_path import compute_critical_path_diff
from .gate import (
    evaluate_release_gate,
    write_json_report,
    write_junit_xml,
    write_markdown_report,
)
from .models import EnvironmentFingerprint, TimingContract
from .orchestrator import QNXOrchestrator, TargetConfig
from .stats_engine import compare_distributions
from .trace_parser import parse_traceprinter_file


def _load_contract(path: str | None, args: argparse.Namespace) -> TimingContract:
    data = {}
    if path:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    contract = TimingContract.from_dict(data)
    if getattr(args, "deadline_us", None) is not None:
        contract.deadline_us = float(args.deadline_us)
    if getattr(args, "runs", None) is not None:
        contract.runs = int(args.runs)
    if getattr(args, "iterations", None) is not None:
        contract.iterations = int(args.iterations)
    return contract


def _build_target(args: argparse.Namespace) -> TargetConfig:
    return TargetConfig(
        host=args.host,
        port=args.port,
        user=args.user,
        ssh_key=args.ssh_key,
    )


def cmd_health(args: argparse.Namespace) -> int:
    orch = QNXOrchestrator(_build_target(args), Path.cwd())
    info = orch.check_health()
    print(json.dumps(info, indent=2))
    return 0 if info.get("connected") else 1


def cmd_check(args: argparse.Namespace) -> int:
    orch = QNXOrchestrator(_build_target(args), Path.cwd())
    contract = _load_contract(args.contract, args)
    verdict, run_dir = orch.execute_ab_experiment(
        contract=contract,
        baseline_mode=args.baseline_mode,
        candidate_mode=args.candidate_mode,
        baseline_binary=Path(args.baseline_binary) if args.baseline_binary else None,
        candidate_binary=Path(args.candidate_binary) if args.candidate_binary else None,
        baseline_extra_args=args.baseline_args or "",
        candidate_extra_args=args.candidate_args or "",
        inject_interferer=args.inject_interferer,
        interferer_prio=args.interferer_prio,
        run_id=args.run_id,
    )
    print(f"\n[ChronoGuard] Run ID: {verdict.run_id}")
    print(f"[ChronoGuard] Verdict: {verdict.status.value} (exit code {verdict.exit_code})")
    print(
        f"[ChronoGuard] Baseline P95={verdict.comparison.baseline.p95_us:.1f} us -> "
        f"Candidate P95={verdict.comparison.candidate.p95_us:.1f} us "
        f"({verdict.comparison.p95_delta_us:+.1f} us / {verdict.comparison.p95_delta_pct:+.1f}%, "
        f"p={verdict.comparison.p_value:.2e})"
    )
    for r in verdict.reasons:
        print(f"  - {r}")
    if verdict.findings:
        print("[ChronoGuard] Causal Findings:")
        for f in verdict.findings:
            print(f"  * [{f.category.value}] ({f.severity}, conf={f.confidence:.2f}) {f.summary}")
    print(f"[ChronoGuard] Forensic bundle saved to: {run_dir}")
    return verdict.exit_code


def cmd_suite(args: argparse.Namespace) -> int:
    """Run all 5 live QNX 8.0 scenarios (1 clean PASS + 4 distinct failure categories)."""
    orch = QNXOrchestrator(_build_target(args), Path.cwd())
    contract = _load_contract(args.contract, args)
    scenarios = [
        ("baseline-clean", "baseline", "baseline", False),
        ("regression-mutex-pi", "baseline", "mutex_contention", False),
        ("regression-ipc-delay", "baseline", "ipc_delay", False),
        ("regression-exec-slowdown", "baseline", "exec_slowdown", False),
        ("regression-cpu-contention", "baseline", "cpu_contention", False),
    ]
    results = []
    for name, b_mode, c_mode, intf in scenarios:
        print(f"\n=== Executing live QNX 8.0 scenario: {name} ===")
        verdict, run_dir = orch.execute_ab_experiment(
            contract=contract,
            baseline_mode=b_mode,
            candidate_mode=c_mode,
            inject_interferer=intf,
            run_id=name,
        )
        cats = [f.category.value for f in verdict.findings]
        print(
            f"  -> {verdict.status.value} | P95: {verdict.comparison.baseline.p95_us:.1f} -> "
            f"{verdict.comparison.candidate.p95_us:.1f} us | Findings: {cats} | Bundle: {run_dir.name}"
        )
        results.append(
            {
                "scenario": name,
                "status": verdict.status.value,
                "p95_base_us": verdict.comparison.baseline.p95_us,
                "p95_cand_us": verdict.comparison.candidate.p95_us,
                "findings": cats,
            }
        )
    print("\n=== SUITE SUMMARY ===")
    print(json.dumps(results, indent=2))
    return 0


def cmd_analyze(args: argparse.Namespace) -> int:
    """Re-evaluate an existing forensic run directory offline (no QNX target connection required)."""
    run_dir = Path(args.run_dir).resolve()
    b_jsonl = run_dir / "baseline_samples.jsonl"
    c_jsonl = run_dir / "candidate_samples.jsonl"
    if not b_jsonl.exists() or not c_jsonl.exists():
        print(f"[ChronoGuard] Missing baseline_samples.jsonl or candidate_samples.jsonl in {run_dir}", file=sys.stderr)
        return 2

    contract = _load_contract(args.contract, args)
    orch = QNXOrchestrator(TargetConfig(), Path.cwd())
    b_meta, b_samples = orch.parse_jsonl_output(b_jsonl.read_text(encoding="utf-8", errors="replace"))
    c_meta, c_samples = orch.parse_jsonl_output(c_jsonl.read_text(encoding="utf-8", errors="replace"))

    cps = int(c_meta.get("cycles_per_sec") or b_meta.get("cycles_per_sec") or 1_000_000_000)
    b_txt = run_dir / "baseline_trace.txt"
    c_txt = run_dir / "candidate_trace.txt"
    b_trace = parse_traceprinter_file(b_txt, target_pid=b_meta.get("pid"), fallback_cps=cps) if b_txt.exists() else None
    c_trace = parse_traceprinter_file(c_txt, target_pid=c_meta.get("pid"), fallback_cps=cps) if c_txt.exists() else None

    cp_diff = (
        compute_critical_path_diff(b_txt, c_txt, b_trace.target_pid if b_trace else None, c_trace.target_pid if c_trace else None, cps).to_dict()
        if b_txt.exists() and c_txt.exists()
        else None
    )
    b_graph = build_causal_graph(b_txt, b_trace.target_pid, fallback_cps=cps).to_dict() if b_txt.exists() and b_trace else None
    c_graph = build_causal_graph(c_txt, c_trace.target_pid, fallback_cps=cps).to_dict() if c_txt.exists() and c_trace else None

    env = EnvironmentFingerprint(
        target_host="offline-bundle",
        target_uname="QNX 8.0 (offline)",
        qnx_version="8.0.0",
        cycles_per_sec=cps,
        cpu_count=2,
        is_virtualized=True,
        timestamp_utc="offline",
    )
    verdict = evaluate_release_gate(
        run_id=run_dir.name,
        contract=contract,
        environment=env,
        comparison=compare_distributions(b_samples, c_samples, alpha=contract.alpha),
        baseline_trace=b_trace,
        candidate_trace=c_trace,
        critical_path_diff=cp_diff,
        baseline_graph=b_graph,
        candidate_graph=c_graph,
    )
    write_json_report(verdict, run_dir / "report.json")
    write_markdown_report(verdict, run_dir / "report.md")
    write_junit_xml(verdict, run_dir / "junit.xml")
    print(f"[ChronoGuard] Offline analysis complete: {verdict.status.value} (exit code {verdict.exit_code})")
    return verdict.exit_code


def cmd_serve(args: argparse.Namespace) -> int:
    from .server import serve_dashboard

    serve_dashboard(
        workspace_root=Path.cwd(),
        target=_build_target(args),
        host=args.bind,
        port=args.listen_port,
        enable_custom_binaries=args.enable_custom_binaries,
        allow_remote_bind=args.allow_remote_bind,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="chronoguard",
        description="ChronoGuard — QNX 8.0 Real-Time Regression & Causal Intelligence Engine",
    )
    parser.add_argument("--host", default="127.0.0.1", help="QNX 8.0 target SSH host")
    parser.add_argument("--port", type=int, default=2222, help="QNX 8.0 target SSH port")
    parser.add_argument("--user", default="root", help="QNX 8.0 target SSH user")
    parser.add_argument("--ssh-key", default="/root/.ssh/id_qnx", help="SSH private key path")

    sub = parser.add_subparsers(dest="command", required=True)

    p_health = sub.add_parser("health", help="Verify connectivity to live QNX 8.0 target")
    p_health.set_defaults(func=cmd_health)

    p_check = sub.add_parser("check", help="Run Baseline vs Candidate A/B release gate on QNX 8.0")
    p_check.add_argument("--contract", help="Path to timing contract JSON file")
    p_check.add_argument("--baseline-mode", default="baseline")
    p_check.add_argument("--candidate-mode", default="mutex_contention")
    p_check.add_argument("--baseline-binary", help="Path to custom user QNX x86_64 baseline binary")
    p_check.add_argument("--candidate-binary", help="Path to custom user QNX x86_64 candidate binary")
    p_check.add_argument("--baseline-args", default="")
    p_check.add_argument("--candidate-args", default="")
    p_check.add_argument("--inject-interferer", action="store_true")
    p_check.add_argument("--interferer-prio", type=int, default=35)
    p_check.add_argument("--deadline-us", type=float)
    p_check.add_argument("--runs", type=int)
    p_check.add_argument("--iterations", type=int)
    p_check.add_argument("--run-id")
    p_check.set_defaults(func=cmd_check)

    p_suite = sub.add_parser("suite", help="Run full 5-scenario live QNX 8.0 verification suite")
    p_suite.add_argument("--contract", help="Path to timing contract JSON file")
    p_suite.add_argument("--deadline-us", type=float)
    p_suite.add_argument("--runs", type=int, default=2)
    p_suite.add_argument("--iterations", type=int, default=45)
    p_suite.set_defaults(func=cmd_suite)

    p_analyze = sub.add_parser("analyze", help="Re-analyze an existing forensic run directory offline")
    p_analyze.add_argument("--run-dir", required=True, help="Path to existing runs/<run_id> directory")
    p_analyze.add_argument("--contract", help="Optional path to timing contract JSON file")
    p_analyze.set_defaults(func=cmd_analyze)

    p_serve = sub.add_parser("serve", help="Start ChronoGuard REST API and Engineering Dashboard")
    p_serve.add_argument("--bind", default="127.0.0.1", help="Bind address (loopback-only by default)")
    p_serve.add_argument("--listen-port", type=int, default=8080)
    p_serve.add_argument(
        "--enable-custom-binaries",
        action="store_true",
        help="Opt-in: allow custom QNX binary execution from examples/ and target/build/ via HTTP API",
    )
    p_serve.add_argument(
        "--allow-remote-bind",
        action="store_true",
        help="Opt-in: permit binding API to a non-loopback address (not recommended on untrusted networks)",
    )
    p_serve.set_defaults(func=cmd_serve)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
