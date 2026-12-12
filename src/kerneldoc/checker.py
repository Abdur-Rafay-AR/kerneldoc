"""Evaluate Python/Jupyter environments against compatibility rules and kernel checks."""

from __future__ import annotations

import json
import re
import shlex
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from .inspector import (
    EnvironmentInfo,
    KernelSpecInfo,
    discover_kernelspecs,
    discover_workspace_envs,
    extract_notebook_imports,
    inspect_python,
    probe_notebook_imports,
    read_notebook_kernel_hint,
    resolve_import_package_name,
)
from .versioning import matches_specifier, normalize_name


@dataclass
class DiagnosticIssue:
    """A single plain-English environment issue with an actionable fix command."""

    id: str
    severity: str  # "error" | "warning"
    category: str  # "package_conflict" | "kernel_mismatch" | "missing_ipykernel" | "broken_dependency" | "stale_kernel"
    title: str
    explanation: str
    symptom: str
    fix_command: Optional[str] = None
    alternative_fix_command: Optional[str] = None
    packages_involved: List[str] = field(default_factory=list)
    reference: Optional[str] = None


@dataclass
class DiagnosticReport:
    """Complete diagnostic result for a Python/Jupyter notebook environment."""

    status: str  # "ok" | "warning" | "error"
    summary: str
    python: Dict[str, Any]
    kernel: Optional[Dict[str, Any]]
    workspace_envs: List[str]
    issues: List[DiagnosticIssue] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "summary": self.summary,
            "python": self.python,
            "kernel": self.kernel,
            "workspace_envs": self.workspace_envs,
            "issues": [asdict(issue) for issue in self.issues],
        }


class _SafeFormatDict(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def load_rules(rules_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Load curated compatibility rules from JSON."""
    path = rules_path or (Path(__file__).resolve().parent / "rules" / "known_bad.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    return list(data.get("rules", []))


def _quote_cmd_arg(arg: str, is_windows: bool) -> str:
    if is_windows:
        if any(c in arg for c in (' ', '\t', '"', '&', '|', '<', '>', '^', '(', ')', ';', '$', "'", '[', ']')):
            return '"' + arg.replace('"', '\\"') + '"'
        return arg
    return shlex.quote(arg)


def build_install_command(
    env: EnvironmentInfo,
    packages: List[str],
    upgrade: bool = True,
    force_reinstall: bool = False,
) -> Optional[str]:
    """Build a copy-pasteable install command targeting `env.executable` specifically."""
    if not packages:
        return None
    is_windows = env.sys_platform == "win32"
    quoted_py = _quote_cmd_arg(env.executable, is_windows)
    quoted_pkgs = " ".join(_quote_cmd_arg(p, is_windows) for p in packages)

    if env.env_manager == "uv" and "pip" not in env.packages:
        flags = ""
        if force_reinstall:
            flags += "--reinstall "
        if upgrade:
            flags += "--upgrade "
        return f"uv pip install --python {quoted_py} {flags}{quoted_pkgs}"

    flags = ""
    if force_reinstall:
        flags += "--force-reinstall "
    if upgrade:
        flags += "--upgrade "
    return f"{quoted_py} -m pip install {flags}{quoted_pkgs}"


def evaluate_rules(
    env: EnvironmentInfo,
    rules: Optional[List[Dict[str, Any]]] = None,
) -> List[DiagnosticIssue]:
    """Evaluate known-bad package/Python combination rules against `env`."""
    loaded_rules = rules if rules is not None else load_rules()
    versions: Dict[str, str] = {"python": env.python_version}
    versions.update(env.packages)

    issues: List[DiagnosticIssue] = []
    for rule in loaded_rules:
        conditions = rule.get("conditions", [])
        if not conditions:
            continue

        matched_versions: Dict[str, str] = {}
        all_matched = True
        for cond in conditions:
            pkg = normalize_name(cond["package"])
            spec = cond["specifier"]
            installed = versions.get(pkg)
            if installed is None or not matches_specifier(installed, spec):
                all_matched = False
                break
            matched_versions[pkg] = installed

        if not all_matched:
            continue

        fmt_ctx = _SafeFormatDict(matched_versions)
        explanation = str(rule.get("explanation", "")).format_map(fmt_ctx)
        fix_pkgs = list(rule.get("fix_packages") or [])
        alt_pkgs = list(rule.get("alternative_fix_packages") or [])

        issues.append(
            DiagnosticIssue(
                id=str(rule["id"]),
                severity=str(rule.get("severity", "error")),
                category="package_conflict",
                title=str(rule["title"]),
                explanation=explanation,
                symptom=str(rule.get("symptom", "")),
                fix_command=build_install_command(env, fix_pkgs, upgrade=True),
                alternative_fix_command=build_install_command(env, alt_pkgs, upgrade=False),
                packages_involved=sorted(matched_versions.keys()),
                reference=rule.get("reference"),
            )
        )

    return issues


def _select_target_env(
    python_executable: Optional[str],
    workspace: Optional[str],
) -> tuple:
    """Resolve the primary Python interpreter to inspect and discovered workspace venvs."""
    ws_envs = discover_workspace_envs(workspace)
    ws_env_strs = [str(p) for p in ws_envs]

    if python_executable:
        return inspect_python(python_executable), ws_env_strs

    if ws_envs:
        return inspect_python(str(ws_envs[0])), ws_env_strs

    return inspect_python(sys.executable), ws_env_strs


def _display_name_matches_env(display_name: Optional[str], env: EnvironmentInfo) -> bool:
    """Return True when a notebook kernel display name clearly identifies `env`."""
    if not display_name or not env.env_name or env.env_name == "global":
        return False
    pattern = re.compile(
        r"(?:^|[\s(:[\]])" + re.escape(env.env_name) + r"(?:$|[\s)\]:])",
        re.IGNORECASE,
    )
    if not pattern.search(display_name):
        return False

    versions_in_label = re.findall(r"\b(\d+\.\d+(?:\.\d+)?)\b", display_name)
    if versions_in_label and not any(env.python_version.startswith(v) for v in versions_in_label):
        return False
    return True


def _looks_like_global_python_label(display_name: Optional[str]) -> bool:
    if not display_name:
        return False
    return bool(
        re.match(r"^\s*python\s+\d+\.\d+(?:\.\d+)?(?:\s|$|\()", display_name, re.IGNORECASE)
    )


def _resolve_notebook_kernel_hint(
    notebook_path: Optional[str],
    kernel_name: Optional[str],
    kernel_display_name: Optional[str],
) -> tuple:
    hint_name = kernel_name.strip() if kernel_name and kernel_name.strip() else None
    hint_display = (
        kernel_display_name.strip()
        if kernel_display_name and kernel_display_name.strip()
        else None
    )
    if notebook_path and (hint_name is None or hint_display is None):
        disk_hint = read_notebook_kernel_hint(notebook_path)
        if hint_name is None:
            hint_name = disk_hint.get("name")
        if hint_display is None:
            hint_display = disk_hint.get("display_name")
    return hint_name, hint_display


def _match_kernelspec_for_notebook(
    hint_name: Optional[str],
    hint_display_name: Optional[str],
    kernelspecs: List[KernelSpecInfo],
) -> Optional[KernelSpecInfo]:
    if hint_name and hint_name != "python3":
        for spec in kernelspecs:
            if spec.name == hint_name:
                return spec

    if hint_display_name:
        for spec in kernelspecs:
            if spec.display_name == hint_display_name and (
                not hint_name or spec.name == hint_name
            ):
                return spec
        for spec in kernelspecs:
            if spec.display_name == hint_display_name:
                return spec

    if hint_name == "python3" or (hint_name is None and not hint_display_name):
        py3_specs = [spec for spec in kernelspecs if spec.name == "python3"]
        if _looks_like_global_python_label(hint_display_name):
            for spec in py3_specs:
                if spec.source in ("user", "system"):
                    return spec
        if py3_specs:
            return py3_specs[0]

    return None


def _check_notebook_imports(
    notebook_path: str,
    workspace: Optional[str],
    check_env: EnvironmentInfo,
    already_flagged_pkgs: set,
) -> List[DiagnosticIssue]:
    """Check that packages imported by `notebook_path` exist and import cleanly."""
    modules = extract_notebook_imports(notebook_path, workspace=workspace)
    if not modules:
        return []

    probe_result = probe_notebook_imports(check_env.executable, modules)
    missing_mods: List[str] = list(probe_result.get("missing") or [])
    failed_imports: List[Dict[str, Any]] = list(probe_result.get("failed") or [])
    issues: List[DiagnosticIssue] = []

    if missing_mods:
        missing_pkgs: List[str] = []
        seen_pkgs = set()
        for mod in missing_mods:
            pkg = resolve_import_package_name(mod)
            pkg_norm = normalize_name(pkg)
            if pkg_norm not in seen_pkgs:
                seen_pkgs.add(pkg_norm)
                missing_pkgs.append(pkg)

        mod_list = ", ".join(f"'{m}'" for m in missing_mods)
        issues.append(
            DiagnosticIssue(
                id="missing-notebook-packages",
                severity="error",
                category="missing_package",
                title=f"Notebook imports {len(missing_mods)} package(s) missing from '{check_env.env_name}'",
                explanation=(
                    f"This notebook imports {mod_list}, which "
                    f"{'is' if len(missing_mods) == 1 else 'are'} not installed in "
                    f"'{check_env.executable}' ({check_env.env_name})."
                ),
                symptom=f"ModuleNotFoundError: No module named '{missing_mods[0]}'",
                fix_command=build_install_command(check_env, missing_pkgs, upgrade=False),
                packages_involved=sorted(seen_pkgs),
            )
        )

    for fail in failed_imports:
        mod_name = str(fail.get("module") or "")
        if not mod_name:
            continue
        pkg_name = resolve_import_package_name(mod_name, fail.get("distribution"))
        pkg_norm = normalize_name(pkg_name)
        err_type = str(fail.get("error_type") or "ImportError")
        err_msg = str(fail.get("error_message") or "").strip()

        is_app_control = (
            "application control policy has blocked this file" in err_msg.lower()
            or "winerror 4551" in err_msg.lower()
        )
        if is_app_control:
            pandas_ver = check_env.packages.get("pandas")
            is_pandas3 = (
                pkg_norm == "pandas"
                and pandas_ver is not None
                and matches_specifier(pandas_ver, ">=3.0")
            )
            if is_pandas3:
                fix_cmd = build_install_command(
                    check_env, ["pandas>=2.2.2,<3.0"], upgrade=False
                )
                extra_hint = (
                    f" pandas {pandas_ver} ships newer .pyd binaries that often trigger "
                    "Windows Smart App Control; try an established pandas 2.x release, use WSL, "
                    "or check Windows Security -> App & browser control -> Smart App Control."
                )
            else:
                fix_cmd = build_install_command(
                    check_env, [pkg_name], upgrade=False, force_reinstall=True
                )
                extra_hint = (
                    " Try reinstalling the package, running inside WSL, or checking "
                    "Windows Security -> App & browser control -> Smart App Control."
                )

            issues.append(
                DiagnosticIssue(
                    id=f"app-control-blocked-{pkg_norm}",
                    severity="error",
                    category="blocked_dll",
                    title=f"Windows Application Control blocked '{pkg_name}'",
                    explanation=(
                        f"Importing '{mod_name}' in '{check_env.env_name}' failed because "
                        f"Windows blocked a compiled binary (.pyd/.dll) in '{pkg_name}'."
                        + extra_hint
                    ),
                    symptom=f"{err_type}: {err_msg}",
                    fix_command=fix_cmd,
                    packages_involved=[pkg_norm],
                )
            )
            continue

        if pkg_norm in already_flagged_pkgs:
            continue

        issues.append(
            DiagnosticIssue(
                id=f"broken-import-{pkg_norm}",
                severity="error",
                category="broken_import",
                title=f"Importing '{mod_name}' failed in '{check_env.env_name}'",
                explanation=(
                    f"Importing '{mod_name}' raised {err_type}: {err_msg}. "
                    f"This usually means '{pkg_name}' is partially overwritten or corrupted on disk "
                    "(for example after upgrading/downgrading while a kernel was running). "
                    "Reinstall it cleanly and restart your notebook kernel."
                ),
                symptom=f"{err_type}: {err_msg}",
                fix_command=build_install_command(
                    check_env, [pkg_name], upgrade=False, force_reinstall=True
                ),
                packages_involved=[pkg_norm],
            )
        )

    return issues


def diagnose_environment(
    python_executable: Optional[str] = None,
    kernel_python: Optional[str] = None,
    notebook_path: Optional[str] = None,
    workspace: Optional[str] = None,
    rules: Optional[List[Dict[str, Any]]] = None,
    kernel_name: Optional[str] = None,
    kernel_display_name: Optional[str] = None,
) -> DiagnosticReport:
    """Run all compatibility, kernel, and dependency checks and build a report."""
    env, ws_env_strs = _select_target_env(python_executable, workspace)
    kernelspecs = discover_kernelspecs(workspace=workspace, extra_prefixes=[env.prefix])

    hint_name, hint_display_name = _resolve_notebook_kernel_hint(
        notebook_path, kernel_name, kernel_display_name
    )

    matched_spec: Optional[KernelSpecInfo] = None
    effective_kernel_py = kernel_python

    if not effective_kernel_py and hint_display_name:
        if _display_name_matches_env(hint_display_name, env):
            effective_kernel_py = env.executable
        else:
            for ws_py in ws_env_strs:
                ws_prefix = Path(ws_py).parent.parent
                ws_name = ws_prefix.name
                if ws_name and ws_name.lower() in hint_display_name.lower():
                    try:
                        candidate_env = inspect_python(ws_py)
                        if _display_name_matches_env(hint_display_name, candidate_env):
                            effective_kernel_py = candidate_env.executable
                            break
                    except Exception:
                        pass

    if not effective_kernel_py:
        matched_spec = _match_kernelspec_for_notebook(
            hint_name, hint_display_name, kernelspecs
        )
        if matched_spec and matched_spec.executable_exists:
            effective_kernel_py = matched_spec.resolved_python
        elif (
            matched_spec is None
            and _looks_like_global_python_label(hint_display_name)
        ):
            # Notebook explicitly selected a bare "Python X.Y.Z" (global/system) kernel
            # that didn't match our venv; inspect default python3 kernelspec if any.
            for spec in kernelspecs:
                if spec.name == "python3" and spec.source in ("user", "system") and spec.executable_exists:
                    matched_spec = spec
                    effective_kernel_py = spec.resolved_python
                    break

    kernel_env: Optional[EnvironmentInfo] = None
    kernel_meta: Optional[Dict[str, Any]] = None
    issues: List[DiagnosticIssue] = []

    if matched_spec and not matched_spec.executable_exists and not kernel_python:
        issues.append(
            DiagnosticIssue(
                id="stale-kernelspec",
                severity="warning",
                category="stale_kernel",
                title=f"Notebook kernelspec '{matched_spec.display_name}' points to a missing Python",
                explanation=(
                    f"The Jupyter kernelspec '{matched_spec.name}' expects Python at "
                    f"'{matched_spec.argv0}', which no longer exists on this machine."
                ),
                symptom="Jupyter fails to start kernel or falls back to an unexpected Python.",
                fix_command=build_install_command(env, ["ipykernel"], upgrade=False),
                packages_involved=["ipykernel"],
            )
        )

    if effective_kernel_py:
        try:
            kernel_env = (
                env
                if effective_kernel_py == env.executable
                else inspect_python(effective_kernel_py)
            )
            kernel_meta = {
                "executable": kernel_env.executable,
                "python_version": kernel_env.python_version,
                "env_manager": kernel_env.env_manager,
                "env_name": kernel_env.env_name,
                "spec_name": (
                    matched_spec.name
                    if matched_spec and not kernel_python
                    else (hint_name if not kernel_python else None)
                ),
            }
        except Exception as exc:
            issues.append(
                DiagnosticIssue(
                    id="unreadable-kernel-python",
                    severity="error",
                    category="stale_kernel",
                    title="Selected notebook kernel Python could not be inspected",
                    explanation=f"Could not run diagnostic probe on kernel '{effective_kernel_py}': {exc}",
                    symptom="Kernel fails to start or crashes immediately.",
                    fix_command=None,
                )
            )

    # Check if the notebook kernel and the project/target interpreter are different environments
    check_env = env
    if kernel_env is not None and kernel_env.resolved_prefix != env.resolved_prefix:
        is_windows = env.sys_platform == "win32"
        quoted_py = _quote_cmd_arg(env.executable, is_windows)
        if "ipykernel" not in env.packages:
            fix_cmd = build_install_command(env, ["ipykernel"], upgrade=False)
            extra_note = " Then select your project environment in VSCode's 'Select Kernel' menu."
        else:
            fix_cmd = f"{quoted_py} -m ipykernel install --user --name {_quote_cmd_arg(env.env_name, is_windows)}"
            extra_note = " Or select your project environment directly in VSCode's 'Select Kernel' menu."

        issues.append(
            DiagnosticIssue(
                id="kernel-interpreter-mismatch",
                severity="error",
                category="kernel_mismatch",
                title="Notebook kernel uses a different Python than your project environment",
                explanation=(
                    f"Your notebook kernel is running '{kernel_env.executable}' ({kernel_env.env_name}), "
                    f"but your active/workspace environment is '{env.executable}' ({env.env_name}). "
                    "Packages installed in one will not be available in the other." + extra_note
                ),
                symptom="ModuleNotFoundError right after running pip install in your terminal",
                fix_command=fix_cmd,
                packages_involved=["ipykernel"],
            )
        )
        # Also evaluate package compatibility on the kernel actually running cells!
        check_env = kernel_env

    # Check for missing ipykernel in the active/target environment
    if "ipykernel" not in env.packages:
        severity = "error" if (notebook_path or env.in_virtualenv) else "warning"
        issues.append(
            DiagnosticIssue(
                id="missing-ipykernel",
                severity=severity,
                category="missing_ipykernel",
                title=f"ipykernel is not installed in '{env.env_name}'",
                explanation=(
                    f"Your Python environment '{env.executable}' does not have ipykernel installed. "
                    "Without ipykernel, VSCode cannot run Jupyter notebook cells in this environment "
                    "and may silently fall back to a global Python."
                ),
                symptom="VSCode asks to install ipykernel or uses the wrong Python kernel",
                fix_command=build_install_command(env, ["ipykernel"], upgrade=False),
                packages_involved=["ipykernel"],
            )
        )

    # Evaluate curated known-bad combination rules
    rule_issues = evaluate_rules(check_env, rules=rules)
    issues.extend(rule_issues)

    # Check broken metadata dependencies (skip packages already flagged by rules)
    flagged_pkgs = {pkg for issue in rule_issues for pkg in issue.packages_involved}
    core_notebook_pkgs = {"ipykernel", "ipython", "jupyter-client", "numpy", "pandas", "traitlets", "pyzmq"}
    for dep in check_env.missing_dependencies:
        dep_norm = normalize_name(dep.dependency)
        parent_norm = normalize_name(dep.required_by)
        if dep_norm in flagged_pkgs and parent_norm in flagged_pkgs:
            continue
        is_core = dep_norm in core_notebook_pkgs or parent_norm in core_notebook_pkgs
        if dep.installed_version is None:
            title = f"{dep.required_by} is missing required dependency '{dep.dependency}'"
            detail = (
                f"{dep.required_by} requires {dep.dependency}"
                f"{(' ' + dep.specifier) if dep.specifier else ''}, which is not installed in '{check_env.env_name}'."
            )
        else:
            title = f"{dep.required_by} conflicts with {dep.dependency} {dep.installed_version}"
            detail = (
                f"{dep.required_by} requires {dep.dependency} {dep.specifier}, "
                f"but {dep.installed_version} is installed in '{check_env.env_name}'."
            )
        pkg_spec = f"{dep.dependency}{dep.specifier}" if dep.specifier else dep.dependency
        issues.append(
            DiagnosticIssue(
                id=f"broken-dep-{parent_norm}-{dep_norm}",
                severity="error" if is_core else "warning",
                category="broken_dependency",
                title=title,
                explanation=detail,
                symptom=f"ImportError or DistributionNotFound when using {dep.required_by}",
                fix_command=build_install_command(check_env, [pkg_spec], upgrade=True),
                packages_involved=[parent_norm, dep_norm],
            )
        )
        flagged_pkgs.update([parent_norm, dep_norm])

    if notebook_path:
        issues.extend(
            _check_notebook_imports(
                notebook_path=notebook_path,
                workspace=workspace,
                check_env=check_env,
                already_flagged_pkgs=flagged_pkgs,
            )
        )

    has_error = any(i.severity == "error" for i in issues)
    has_warning = any(i.severity == "warning" for i in issues)
    if has_error:
        status = "error"
    elif has_warning:
        status = "warning"
    else:
        status = "ok"

    if not issues:
        summary = f"Environment '{env.env_name}' (Python {env.python_version}) looks healthy."
    else:
        err_count = sum(1 for i in issues if i.severity == "error")
        warn_count = sum(1 for i in issues if i.severity == "warning")
        summary = (
            f"Found {err_count} error(s) and {warn_count} warning(s) "
            f"in '{check_env.env_name}' (Python {check_env.python_version})."
        )

    return DiagnosticReport(
        status=status,
        summary=summary,
        python={
            "executable": env.executable,
            "python_version": env.python_version,
            "env_manager": env.env_manager,
            "env_name": env.env_name,
            "in_virtualenv": env.in_virtualenv,
            "package_count": len(env.packages),
        },
        kernel=kernel_meta,
        workspace_envs=ws_env_strs,
        issues=issues,
    )


def run_demo_check() -> DiagnosticReport:
    """Return a realistic simulated diagnostic report for onboarding and testing."""
    demo_env = EnvironmentInfo(
        executable=r"C:\projects\data-101\.venv\Scripts\python.exe",
        resolved_executable=r"C:\projects\data-101\.venv\Scripts\python.exe",
        python_version="3.12.4",
        major_minor="3.12",
        prefix=r"C:\projects\data-101\.venv",
        resolved_prefix=r"C:\projects\data-101\.venv",
        base_prefix=r"C:\Python312",
        in_virtualenv=True,
        env_manager="venv",
        env_name=".venv",
        sys_platform="win32",
        platform_system="Windows",
        packages={
            "numpy": "2.1.0",
            "pandas": "2.0.3",
            "ipykernel": "6.24.0",
            "pip": "24.0",
        },
        raw_names={
            "numpy": "numpy",
            "pandas": "pandas",
            "ipykernel": "ipykernel",
            "pip": "pip",
        },
    )
    issues = evaluate_rules(demo_env)
    return DiagnosticReport(
        status="error",
        summary=(
            f"Found {len(issues)} error(s) and 0 warning(s) "
            "in '.venv' (Python 3.12.4) [SIMULATED DEMO]."
        ),
        python={
            "executable": demo_env.executable,
            "python_version": demo_env.python_version,
            "env_manager": demo_env.env_manager,
            "env_name": demo_env.env_name,
            "in_virtualenv": demo_env.in_virtualenv,
            "package_count": len(demo_env.packages),
        },
        kernel=None,
        workspace_envs=[demo_env.executable],
        issues=issues,
    )
