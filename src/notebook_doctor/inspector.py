"""Inspect Python interpreters, virtual environments, packages, and Jupyter kernelspecs."""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from .versioning import matches_specifier, normalize_name

# Self-contained stdlib probe executed inside any target Python interpreter
# (even environments where notebook-doctor itself is NOT installed).
_PROBE_SCRIPT = r"""
import importlib.metadata as md
import json
import os
import platform
import re
import sys
from pathlib import Path

def norm(name):
    return re.sub(r"[-_.]+", "-", name).lower().strip("-")

def detect_manager(prefix_path, base_prefix_path):
    p = Path(prefix_path)
    parts_lower = [part.lower() for part in p.parts]
    if ".pixi" in parts_lower:
        return "pixi"
    if (p / "conda-meta").is_dir():
        return "conda"
    pyvenv = p / "pyvenv.cfg"
    if pyvenv.is_file():
        try:
            cfg = pyvenv.read_text(encoding="utf-8", errors="ignore").lower()
            if "uv =" in cfg or "uv=" in cfg:
                return "uv"
        except OSError:
            pass
    if os.environ.get("POETRY_ACTIVE") or "pypoetry" in str(p).lower():
        return "poetry"
    if os.environ.get("PIPENV_ACTIVE") or (p / "Pipfile").is_file():
        return "pipenv"
    if str(prefix_path) != str(base_prefix_path):
        return "venv"
    return "global"

packages = {}
raw_names = {}
raw_requires = []

for dist in md.distributions():
    try:
        name = dist.metadata["Name"] if dist.metadata and "Name" in dist.metadata else None
        if not name:
            continue
        n = norm(name)
        packages[n] = dist.version
        raw_names[n] = name
        reqs = dist.requires or []
        if reqs:
            raw_requires.append((name, reqs))
    except Exception:
        continue

manager = detect_manager(sys.prefix, sys.base_prefix)
env_name = "global" if manager == "global" else Path(sys.prefix).name

payload = {
    "executable": sys.executable,
    "resolved_executable": str(Path(sys.executable).resolve()),
    "python_version": platform.python_version(),
    "major_minor": f"{sys.version_info[0]}.{sys.version_info[1]}",
    "prefix": sys.prefix,
    "resolved_prefix": str(Path(sys.prefix).resolve()),
    "base_prefix": sys.base_prefix,
    "in_virtualenv": sys.prefix != sys.base_prefix,
    "env_manager": manager,
    "env_name": env_name,
    "sys_platform": sys.platform,
    "platform_system": platform.system(),
    "packages": packages,
    "raw_names": raw_names,
    "raw_requires": raw_requires,
}
print(json.dumps(payload))
"""

_REQ_LINE_RE = re.compile(
    r"^\s*(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)"
    r"(?:\s*\[[^\]]*\])?"
    r"\s*(?P<spec>[^;@]*)"
    r"(?:;\s*(?P<marker>.*))?$"
)


@dataclass
class MissingDependency:
    """Represents a missing or version-mismatched dependency reported by metadata."""

    required_by: str
    dependency: str
    specifier: str
    installed_version: Optional[str] = None


@dataclass
class EnvironmentInfo:
    """Snapshot of a Python interpreter and its installed packages."""

    executable: str
    resolved_executable: str
    python_version: str
    major_minor: str
    prefix: str
    resolved_prefix: str
    base_prefix: str
    in_virtualenv: bool
    env_manager: str
    env_name: str
    sys_platform: str
    platform_system: str
    packages: Dict[str, str] = field(default_factory=dict)
    raw_names: Dict[str, str] = field(default_factory=dict)
    missing_dependencies: List[MissingDependency] = field(default_factory=list)


@dataclass
class KernelSpecInfo:
    """Represents a discovered Jupyter kernelspec."""

    name: str
    display_name: str
    language: str
    kernel_dir: str
    argv0: Optional[str]
    python_executable: Optional[str]
    resolved_python: Optional[str]
    executable_exists: bool
    source: str


def _eval_simple_marker(marker: str, env_data: Dict[str, Any]) -> Optional[bool]:
    """Conservatively evaluate common PEP 508 environment markers.

    Returns None when a marker is too complex to evaluate safely, so callers
    can skip uncertain requirements rather than emit false positives.
    """
    m = marker.strip()
    if not m:
        return True
    if "extra" in m:
        return False

    # Support simple single-clause or `and`-joined clauses for common keys
    clauses = [c.strip() for c in m.split(" and ")]
    if any(" or " in c for c in clauses):
        return None

    context = {
        "python_version": env_data.get("major_minor", ""),
        "python_full_version": env_data.get("python_version", ""),
        "sys_platform": env_data.get("sys_platform", ""),
        "platform_system": env_data.get("platform_system", ""),
        "os_name": "nt" if env_data.get("sys_platform") == "win32" else "posix",
    }

    clause_re = re.compile(
        r"^\(?\s*(?P<key>[a-z_]+)\s*(?P<op>==|!=|>=|<=|>|<)\s*['\"](?P<val>[^'\"]+)['\"]\s*\)?$"
    )
    for clause in clauses:
        match = clause_re.match(clause)
        if not match:
            return None
        key = match.group("key")
        op = match.group("op")
        val = match.group("val")
        if key not in context:
            return None
        actual = context[key]
        if key in ("python_version", "python_full_version"):
            ok = matches_specifier(actual, f"{op}{val}")
        elif op == "==":
            ok = actual == val
        elif op == "!=":
            ok = actual != val
        else:
            return None
        if not ok:
            return False
    return True


def _extract_missing_deps(env_data: Dict[str, Any]) -> List[MissingDependency]:
    packages: Dict[str, str] = env_data.get("packages", {})
    raw_requires = env_data.get("raw_requires", [])
    issues: List[MissingDependency] = []
    seen = set()

    for parent_name, req_lines in raw_requires:
        for req_line in req_lines:
            match = _REQ_LINE_RE.match(req_line.strip())
            if not match:
                continue
            marker = (match.group("marker") or "").strip()
            if marker:
                evaluated = _eval_simple_marker(marker, env_data)
                if evaluated is not True:
                    continue

            dep_raw = match.group("name")
            dep_norm = normalize_name(dep_raw)
            spec = (match.group("spec") or "").strip()
            installed = packages.get(dep_norm)

            key = (normalize_name(parent_name), dep_norm, spec)
            if key in seen:
                continue

            if installed is None:
                seen.add(key)
                issues.append(
                    MissingDependency(
                        required_by=parent_name,
                        dependency=dep_raw,
                        specifier=spec,
                        installed_version=None,
                    )
                )
            elif spec and not matches_specifier(installed, spec):
                seen.add(key)
                issues.append(
                    MissingDependency(
                        required_by=parent_name,
                        dependency=dep_raw,
                        specifier=spec,
                        installed_version=installed,
                    )
                )

    return issues


def inspect_python(python_executable: Optional[str] = None, timeout: int = 15) -> EnvironmentInfo:
    """Inspect the given Python executable (or current sys.executable if None)."""
    target = python_executable or sys.executable
    target_path = Path(target)
    if os.sep in target or (os.altsep and os.altsep in target) or target_path.is_file():
        if not target_path.exists():
            raise FileNotFoundError(f"Python executable not found: {target}")

    proc = subprocess.run(
        [target, "-c", _PROBE_SCRIPT],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"Failed to inspect Python at {target}: {err}")

    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Unexpected output inspecting {target}: {exc}") from exc

    missing_deps = _extract_missing_deps(data)

    return EnvironmentInfo(
        executable=data["executable"],
        resolved_executable=data["resolved_executable"],
        python_version=data["python_version"],
        major_minor=data["major_minor"],
        prefix=data["prefix"],
        resolved_prefix=data["resolved_prefix"],
        base_prefix=data["base_prefix"],
        in_virtualenv=bool(data["in_virtualenv"]),
        env_manager=data["env_manager"],
        env_name=data["env_name"],
        sys_platform=data["sys_platform"],
        platform_system=data["platform_system"],
        packages=data.get("packages", {}),
        raw_names=data.get("raw_names", {}),
        missing_dependencies=missing_deps,
    )


def _python_in_env_dir(env_dir: Path) -> Optional[Path]:
    candidates = [
        env_dir / "Scripts" / "python.exe",
        env_dir / "bin" / "python",
        env_dir / "bin" / "python3",
        env_dir / "python.exe",
    ]
    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def discover_workspace_envs(workspace: Optional[str] = None) -> List[Path]:
    """Find virtual environment Python executables in the workspace or active env."""
    found: List[Path] = []
    seen_resolved = set()

    def _add(py_path: Optional[Path]) -> None:
        if py_path is None:
            return
        try:
            if not py_path.is_file():
                return
            resolved = str(py_path.resolve())
        except OSError:
            return
        if resolved not in seen_resolved:
            seen_resolved.add(resolved)
            found.append(py_path)

    root = Path(workspace) if workspace else Path.cwd()
    for folder in (".venv", "venv", ".conda", "env", ".pixi/envs/default"):
        _add(_python_in_env_dir(root / folder))

    for env_var in ("VIRTUAL_ENV", "CONDA_PREFIX"):
        val = os.environ.get(env_var)
        if val:
            _add(_python_in_env_dir(Path(val)))

    return found


def _jupyter_kernel_search_dirs(extra_prefixes: Optional[List[str]] = None) -> List[tuple]:
    """Return `(path, source_label)` pairs for standard Jupyter kernelspec dirs."""
    dirs: List[tuple] = []

    jupyter_path = os.environ.get("JUPYTER_PATH", "")
    if jupyter_path:
        for entry in jupyter_path.split(os.pathsep):
            if entry:
                dirs.append((Path(entry) / "kernels", "jupyter_path"))

    for prefix in extra_prefixes or []:
        if prefix:
            dirs.append((Path(prefix) / "share" / "jupyter" / "kernels", "env"))

    system = platform.system().lower()
    home = Path.home()
    if system == "windows":
        appdata = os.environ.get("APPDATA")
        if appdata:
            dirs.append((Path(appdata) / "jupyter" / "kernels", "user"))
        progdata = os.environ.get("PROGRAMDATA")
        if progdata:
            dirs.append((Path(progdata) / "jupyter" / "kernels", "system"))
    elif system == "darwin":
        dirs.append((home / "Library" / "Jupyter" / "kernels", "user"))
        dirs.append((Path("/usr/local/share/jupyter/kernels"), "system"))
        dirs.append((Path("/usr/share/jupyter/kernels"), "system"))
    else:
        xdg_data = os.environ.get("XDG_DATA_HOME")
        data_home = Path(xdg_data) if xdg_data else (home / ".local" / "share")
        dirs.append((data_home / "jupyter" / "kernels", "user"))
        dirs.append((Path("/usr/local/share/jupyter/kernels"), "system"))
        dirs.append((Path("/usr/share/jupyter/kernels"), "system"))

    return dirs


def _resolve_executable_path(cmd: Optional[str]) -> tuple:
    if not cmd:
        return None, False
    p = Path(cmd)
    try:
        if p.is_file():
            return str(p.resolve()), True
    except OSError:
        pass
    which = shutil.which(cmd)
    if which:
        try:
            return str(Path(which).resolve()), True
        except OSError:
            return which, True
    return None, False


def discover_kernelspecs(
    workspace: Optional[str] = None,
    extra_prefixes: Optional[List[str]] = None,
) -> List[KernelSpecInfo]:
    """Discover installed Jupyter kernelspecs on this machine & workspace."""
    prefixes = list(extra_prefixes) if extra_prefixes is not None else [sys.prefix]
    for py_path in discover_workspace_envs(workspace):
        # parent of Scripts/ or bin/ is env prefix
        prefixes.append(str(py_path.parent.parent))

    specs: List[KernelSpecInfo] = []
    seen_dirs = set()

    for kernel_root, source in _jupyter_kernel_search_dirs(prefixes):
        try:
            if not kernel_root.is_dir():
                continue
            entries = sorted(kernel_root.iterdir())
        except OSError:
            continue
        for entry in entries:
            try:
                kernel_json = entry / "kernel.json"
                if not kernel_json.is_file():
                    continue
                resolved_dir = str(entry.resolve())
            except OSError:
                continue
            if resolved_dir in seen_dirs:
                continue
            seen_dirs.add(resolved_dir)

            try:
                data = json.loads(kernel_json.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue

            argv = data.get("argv") or []
            argv0 = str(argv[0]) if argv else None
            language = str(data.get("language") or "")
            display_name = str(data.get("display_name") or entry.name)
            is_python = language.lower() == "python" or (
                argv0 is not None and "python" in Path(argv0).name.lower()
            )
            resolved_py, exists = _resolve_executable_path(argv0) if is_python else (None, False)

            specs.append(
                KernelSpecInfo(
                    name=entry.name,
                    display_name=display_name,
                    language=language or "unknown",
                    kernel_dir=resolved_dir,
                    argv0=argv0,
                    python_executable=argv0 if is_python else None,
                    resolved_python=resolved_py,
                    executable_exists=exists,
                    source=source,
                )
            )

    return specs


def read_notebook_kernel_hint(notebook_path: str) -> Dict[str, Optional[str]]:
    """Read kernelspec metadata from an `.ipynb` file if present."""
    p = Path(notebook_path)
    if not p.is_file():
        return {"name": None, "display_name": None}
    try:
        nb = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"name": None, "display_name": None}
    ks = (nb.get("metadata") or {}).get("kernelspec") or {}
    return {
        "name": ks.get("name"),
        "display_name": ks.get("display_name"),
    }
