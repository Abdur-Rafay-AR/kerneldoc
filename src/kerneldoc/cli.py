"""Command-line interface for KernelDoc."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from dataclasses import asdict
from typing import List, Optional

from . import __version__
from .checker import DiagnosticReport, diagnose_environment, load_rules, run_demo_check
from .inspector import discover_kernelspecs


def _supports_color() -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    return hasattr(sys.stdout, "isatty") and sys.stdout.isatty()


def _paint(text: str, code: str, use_color: bool) -> str:
    if not use_color:
        return text
    return f"\033[{code}m{text}\033[0m"


def _safe_print(text: str = "") -> None:
    try:
        print(text)
    except UnicodeEncodeError:
        enc = sys.stdout.encoding or "ascii"
        print(text.encode(enc, errors="replace").decode(enc))


def format_report(report: DiagnosticReport, use_color: bool = False) -> str:
    """Format a DiagnosticReport in plain, junior-dev-friendly English."""
    lines: List[str] = []
    py = report.python

    header = f"KernelDoc v{__version__}"
    lines.append(_paint(header, "1;36", use_color))
    lines.append("-" * len(header))
    lines.append(
        f"Python:  {py['python_version']} ({py['env_manager']}: {py['env_name']})"
    )
    lines.append(f"Path:    {py['executable']}")
    if report.kernel:
        k = report.kernel
        spec_tag = f" [kernelspec: {k['spec_name']}]" if k.get("spec_name") else ""
        lines.append(
            f"Kernel:  {k['executable']} (Python {k['python_version']}, {k['env_name']}){spec_tag}"
        )
    lines.append("")

    if not report.issues:
        lines.append(_paint("[OK] " + report.summary, "1;32", use_color))
        lines.append("Your Python interpreter, kernel, and checked packages look compatible.")
        return "\n".join(lines)

    status_color = "1;31" if report.status == "error" else "1;33"
    lines.append(_paint(report.summary, status_color, use_color))
    lines.append("")

    for idx, issue in enumerate(report.issues, start=1):
        tag = "[ERROR]" if issue.severity == "error" else "[WARN]"
        tag_color = "1;31" if issue.severity == "error" else "1;33"
        lines.append(f"{idx}. {_paint(tag, tag_color, use_color)} {issue.title}")
        lines.append(f"   Why:  {issue.explanation}")
        if issue.symptom:
            lines.append(f"   Sign: {issue.symptom}")
        if issue.fix_command:
            lines.append(
                f"   Fix:  {_paint(issue.fix_command, '1;32', use_color)}"
            )
        if issue.alternative_fix_command:
            lines.append(f"   Alt:  {issue.alternative_fix_command}")
        lines.append("")

    return "\n".join(lines).rstrip()


def _prompt_and_apply_fixes(report: DiagnosticReport, use_color: bool) -> int:
    fixable = [i for i in report.issues if i.fix_command]
    if not fixable:
        _safe_print("No automated fix commands to run.")
        return 0

    _safe_print("")
    _safe_print(_paint("Interactive Fix Mode", "1;36", use_color))
    _safe_print("Each command will be shown before running. Nothing runs without your confirmation.")

    ran_any = False
    for idx, issue in enumerate(fixable, start=1):
        cmd = issue.fix_command
        assert cmd is not None
        _safe_print("")
        _safe_print(f"[{idx}/{len(fixable)}] {issue.title}")
        _safe_print(f"Command: {cmd}")
        try:
            answer = input("Run this command now? [y/N]: ").strip().lower()
        except EOFError:
            answer = "n"

        if answer not in ("y", "yes"):
            _safe_print("Skipped.")
            continue

        ran_any = True
        args = shlex.split(cmd, posix=(sys.platform != "win32"))
        # On Windows shlex with posix=False keeps quotes around arguments
        if sys.platform == "win32":
            args = [a[1:-1] if len(a) >= 2 and a[0] == '"' and a[-1] == '"' else a for a in args]

        proc = subprocess.run(args)
        if proc.returncode != 0:
            _safe_print(_paint(f"Command exited with code {proc.returncode}.", "1;31", use_color))
            return proc.returncode
        _safe_print(_paint("Done! Restart your notebook kernel if one is already running.", "1;32", use_color))

    if not ran_any:
        _safe_print("No fixes were executed.")
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    use_color = _supports_color() and not args.json
    try:
        report = diagnose_environment(
            python_executable=args.python,
            kernel_python=args.kernel_python,
            notebook_path=args.notebook,
            workspace=args.workspace,
            kernel_name=args.kernel_name,
            kernel_display_name=args.kernel_display_name,
        )
    except (FileNotFoundError, RuntimeError) as exc:
        if args.json:
            print(json.dumps({"status": "error", "error": str(exc)}, indent=2))
        else:
            _safe_print(_paint(f"[ERROR] {exc}", "1;31", use_color))
        return 2

    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    elif not (args.quiet and report.status == "ok"):
        _safe_print(format_report(report, use_color=use_color))

    if args.fix and not args.json and report.issues:
        fix_rc = _prompt_and_apply_fixes(report, use_color=use_color)
        if fix_rc != 0:
            return fix_rc

    if report.status == "error":
        return 1
    if args.strict and report.status == "warning":
        return 1
    return 0


def _cmd_kernels(args: argparse.Namespace) -> int:
    specs = discover_kernelspecs(workspace=args.workspace)
    if args.json:
        print(json.dumps([asdict(s) for s in specs], indent=2))
        return 0

    if not specs:
        _safe_print("No Jupyter kernelspecs found on this system.")
        return 0

    use_color = _supports_color()
    _safe_print(_paint(f"Discovered {len(specs)} Jupyter kernelspec(s):", "1;36", use_color))
    for spec in specs:
        if spec.python_executable:
            state = _paint("OK", "1;32", use_color) if spec.executable_exists else _paint("MISSING PYTHON", "1;31", use_color)
            target = spec.resolved_python or spec.python_executable
        else:
            state = spec.language
            target = spec.argv0 or "(unknown)"
        _safe_print(f"- {spec.name} ({spec.display_name}) [{spec.source}] -> {target} [{state}]")
    return 0


def _cmd_rules(args: argparse.Namespace) -> int:
    rules = load_rules()
    if args.json:
        print(json.dumps(rules, indent=2))
        return 0

    use_color = _supports_color()
    _safe_print(_paint(f"Loaded {len(rules)} compatibility rule(s):", "1;36", use_color))
    for r in rules:
        conds = ", ".join(f"{c['package']} {c['specifier']}" for c in r.get("conditions", []))
        sev = r.get("severity", "error").upper()
        _safe_print(f"- [{sev}] {r['id']}: {r['title']} ({conds})")
    return 0


def _cmd_demo(args: argparse.Namespace) -> int:
    report = run_demo_check()
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
        return 0
    use_color = _supports_color()
    _safe_print(format_report(report, use_color=use_color))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kerneldoc",
        description="Check Python & Jupyter notebook environments for mismatches in plain English.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    subparsers = parser.add_subparsers(dest="command")

    # check subcommand
    check_p = subparsers.add_parser("check", help="Check a Python/Jupyter environment (default)")
    check_p.add_argument("--python", help="Path to the Python interpreter to inspect")
    check_p.add_argument("--kernel-python", help="Path to the selected Jupyter kernel Python")
    check_p.add_argument("--kernel-name", help="Selected Jupyter kernelspec name")
    check_p.add_argument("--kernel-display-name", help="Selected Jupyter kernel display name")
    check_p.add_argument("--notebook", help="Path to a .ipynb notebook file")
    check_p.add_argument("--workspace", help="Workspace folder to scan for .venv/venv")
    check_p.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    check_p.add_argument("--fix", action="store_true", help="Interactively offer to run suggested fixes")
    check_p.add_argument("--strict", action="store_true", help="Exit with code 1 on warnings too")
    check_p.add_argument("--quiet", action="store_true", help="Only print output when issues are found")
    check_p.set_defaults(func=_cmd_check)

    # kernels subcommand
    kernels_p = subparsers.add_parser("kernels", help="List discovered Jupyter kernelspecs")
    kernels_p.add_argument("--workspace", help="Workspace folder to scan for local env kernels")
    kernels_p.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    kernels_p.set_defaults(func=_cmd_kernels)

    # rules subcommand
    rules_p = subparsers.add_parser("rules", help="Show curated compatibility rules")
    rules_p.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    rules_p.set_defaults(func=_cmd_rules)

    # demo subcommand
    demo_p = subparsers.add_parser("demo", help="Preview a simulated broken environment diagnosis")
    demo_p.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    demo_p.set_defaults(func=_cmd_demo)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    known_cmds = {"check", "kernels", "rules", "demo", "-h", "--help", "--version"}
    if not args_list or (args_list[0] not in known_cmds and args_list[0].startswith("-")):
        args_list = ["check"] + args_list

    parser = build_parser()
    args = parser.parse_args(args_list)
    if not hasattr(args, "func"):
        parser.print_help()
        return 0
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
