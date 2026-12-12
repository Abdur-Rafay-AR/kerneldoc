"""Inspect Python interpreters, virtual environments, packages, and Jupyter kernelspecs."""

from __future__ import annotations

import ast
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
# (even environments where kerneldoc itself is NOT installed).
_PROBE_SCRIPT = r"""
import importlib.metadata as md
import ast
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
    """Return `(path, source_label, env_prefix)` tuples for Jupyter kernelspec dirs."""
    dirs: List[tuple] = []

    jupyter_path = os.environ.get("JUPYTER_PATH", "")
    if jupyter_path:
        for entry in jupyter_path.split(os.pathsep):
            if entry:
                dirs.append((Path(entry) / "kernels", "jupyter_path", None))

    for prefix in extra_prefixes or []:
        if prefix:
            prefix_path = Path(prefix)
            dirs.append((prefix_path / "share" / "jupyter" / "kernels", "env", prefix_path))

    system = platform.system().lower()
    home = Path.home()
    if system == "windows":
        appdata = os.environ.get("APPDATA")
        if appdata:
            dirs.append((Path(appdata) / "jupyter" / "kernels", "user", None))
        progdata = os.environ.get("PROGRAMDATA")
        if progdata:
            dirs.append((Path(progdata) / "jupyter" / "kernels", "system", None))
    elif system == "darwin":
        dirs.append((home / "Library" / "Jupyter" / "kernels", "user", None))
        dirs.append((Path("/usr/local/share/jupyter/kernels"), "system", None))
        dirs.append((Path("/usr/share/jupyter/kernels"), "system", None))
    else:
        xdg_data = os.environ.get("XDG_DATA_HOME")
        data_home = Path(xdg_data) if xdg_data else (home / ".local" / "share")
        dirs.append((data_home / "jupyter" / "kernels", "user", None))
        dirs.append((Path("/usr/local/share/jupyter/kernels"), "system", None))
        dirs.append((Path("/usr/share/jupyter/kernels"), "system", None))

    return dirs


def _resolve_executable_path(
    cmd: Optional[str],
    env_prefix: Optional[Path] = None,
    metadata_interpreter: Optional[str] = None,
) -> tuple:
    if not cmd:
        return None, False
    p = Path(cmd)
    is_bare_command = os.sep not in cmd and (not os.altsep or os.altsep not in cmd)

    if not is_bare_command:
        try:
            if p.is_file():
                return str(p.resolve()), True
        except OSError:
            pass

    # An env-local kernelspec (e.g. .venv/share/jupyter/kernels/python3/kernel.json)
    # often sets argv[0] to bare "python"; resolve it against that env first.
    if is_bare_command and env_prefix is not None:
        env_py = _python_in_env_dir(env_prefix)
        if env_py is not None:
            try:
                return str(env_py.resolve()), True
            except OSError:
                return str(env_py), True

    if is_bare_command and metadata_interpreter:
        interp = Path(metadata_interpreter)
        try:
            if interp.is_file():
                return str(interp.resolve()), True
        except OSError:
            pass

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

    for kernel_root, source, env_prefix in _jupyter_kernel_search_dirs(prefixes):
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
            metadata_interp = (
                (data.get("metadata") or {}).get("interpreter") or {}
            ).get("path")
            is_python = language.lower() == "python" or (
                argv0 is not None and "python" in Path(argv0).name.lower()
            )
            resolved_py, exists = (
                _resolve_executable_path(argv0, env_prefix=env_prefix, metadata_interpreter=metadata_interp)
                if is_python
                else (None, False)
            )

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


_IMPORT_TO_PYPI: Dict[str, str] = {
    "bs4": "beautifulsoup4",
    "cv2": "opencv-python",
    "dateutil": "python-dateutil",
    "docx": "python-docx",
    "dotenv": "python-dotenv",
    "fitz": "pymupdf",
    "IPython": "ipython",
    "mpl_toolkits": "matplotlib",
    "PIL": "pillow",
    "pptx": "python-pptx",
    "skimage": "scikit-image",
    "sklearn": "scikit-learn",
    "yaml": "pyyaml",
    "zmq": "pyzmq",
}

_IMPORT_PROBE_SCRIPT = r"""
import importlib
import importlib.metadata as md
import importlib.util
import json
import sys
import sysconfig

modules = json.loads(sys.argv[1])
if "" in sys.path:
    sys.path.remove("")
stdlib_names = set(getattr(sys, "stdlib_module_names", ()))
stdlib_dir = sysconfig.get_path("stdlib") or ""
pkg_dists = {}
if hasattr(md, "packages_distributions"):
    try:
        pkg_dists = md.packages_distributions()
    except Exception:
        pkg_dists = {}

missing = []
failed = []

for mod in modules:
    if mod in stdlib_names or mod.startswith("_"):
        continue
    try:
        spec = importlib.util.find_spec(mod)
    except Exception:
        spec = None
    if spec is None:
        missing.append(mod)
        continue
    origin = getattr(spec, "origin", None) or ""
    if (
        origin == "built-in"
        or origin == "frozen"
        or (stdlib_dir and origin.startswith(stdlib_dir) and "site-packages" not in origin and "dist-packages" not in origin)
    ):
        continue
    try:
        importlib.import_module(mod)
    except BaseException as exc:
        dists = pkg_dists.get(mod) or []
        failed.append({
            "module": mod,
            "distribution": dists[0] if dists else None,
            "error_type": type(exc).__name__,
            "error_message": str(exc),
        })

print(json.dumps({"missing": missing, "failed": failed}))
"""

_LINE_IMPORT_RE = re.compile(r"^\s*(?:import|from)\s+([A-Za-z_][A-Za-z0-9_]*)")


def resolve_import_package_name(module_name: str, distribution: Optional[str] = None) -> str:
    """Map a Python import module name to its likely PyPI package name."""
    if distribution:
        return distribution
    return _IMPORT_TO_PYPI.get(module_name, module_name)


def _is_local_module(module_name: str, search_dirs: List[Path]) -> bool:
    for base in search_dirs:
        try:
            if (base / f"{module_name}.py").is_file():
                return True
            if (base / module_name / "__init__.py").is_file():
                return True
        except OSError:
            continue
    return False


def _clean_cell_source_for_ast(raw_source: str) -> str:
    cleaned: List[str] = []
    for line in raw_source.splitlines():
        stripped = line.lstrip()
        if stripped.startswith(("%", "!")):
            continue
        if stripped.endswith("?") and not stripped.startswith("#"):
            continue
        cleaned.append(line)
    return "\n".join(cleaned)


def extract_notebook_imports(
    notebook_path: str,
    workspace: Optional[str] = None,
    limit: int = 25,
) -> List[str]:
    """Extract unique top-level non-local module names imported in a `.ipynb` notebook."""
    nb_file = Path(notebook_path)
    if not nb_file.is_file():
        return []
    try:
        nb = json.loads(nb_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []

    local_dirs: List[Path] = [nb_file.parent]
    if workspace:
        ws = Path(workspace)
        local_dirs.extend([ws, ws / "src"])

    seen = set()
    imports: List[str] = []

    def _add_mod(name: str) -> None:
        top = name.split(".")[0].strip()
        if not top or top in seen or top.startswith("_"):
            return
        if _is_local_module(top, local_dirs):
            return
        seen.add(top)
        imports.append(top)

    for cell in nb.get("cells") or []:
        if cell.get("cell_type") != "code":
            continue
        src_val = cell.get("source") or ""
        raw_source = "".join(src_val) if isinstance(src_val, list) else str(src_val)
        cleaned = _clean_cell_source_for_ast(raw_source)
        if not cleaned.strip():
            continue
        try:
            tree = ast.parse(cleaned)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        _add_mod(alias.name)
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    _add_mod(node.module)
        except SyntaxError:
            for line in cleaned.splitlines():
                m = _LINE_IMPORT_RE.match(line)
                if m:
                    _add_mod(m.group(1))

        if len(imports) >= limit:
            break

    return imports[:limit]


def probe_notebook_imports(
    python_executable: str,
    modules: List[str],
    timeout: int = 15,
) -> Dict[str, Any]:
    """Check whether `modules` exist and import cleanly in `python_executable`."""
    if not modules:
        return {"missing": [], "failed": []}

    env = os.environ.copy()
    env.setdefault("MPLBACKEND", "Agg")
    env.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")

    try:
        proc = subprocess.run(
            [python_executable, "-c", _IMPORT_PROBE_SCRIPT, json.dumps(modules)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {"missing": [], "failed": []}

    if proc.returncode == 0:
        try:
            data = json.loads(proc.stdout)
            return {
                "missing": list(data.get("missing") or []),
                "failed": list(data.get("failed") or []),
            }
        except json.JSONDecodeError:
            return {"missing": [], "failed": []}

    # If a C-extension crashed the subprocess (e.g. segfault), probe one-by-one if small
    if len(modules) > 1 and len(modules) <= 10:
        agg_missing: List[str] = []
        agg_failed: List[Dict[str, Any]] = []
        for mod in modules:
            single = probe_notebook_imports(python_executable, [mod], timeout=min(timeout, 8))
            agg_missing.extend(single.get("missing") or [])
            agg_failed.extend(single.get("failed") or [])
        return {"missing": agg_missing, "failed": agg_failed}

    if len(modules) == 1:
        err_text = (proc.stderr or proc.stdout or f"Process exited with code {proc.returncode}").strip()
        return {
            "missing": [],
            "failed": [
                {
                    "module": modules[0],
                    "distribution": None,
                    "error_type": "CrashError",
                    "error_message": err_text[:300],
                }
            ],
        }

    return {"missing": [], "failed": []}
