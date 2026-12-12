"""Tests for rule evaluation, kernel mismatch detection, and diagnostics."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from kerneldoc.checker import (
    build_install_command,
    diagnose_environment,
    evaluate_rules,
    load_rules,
)
from kerneldoc.inspector import (
    EnvironmentInfo,
    KernelSpecInfo,
    MissingDependency,
    discover_kernelspecs,
    extract_notebook_imports,
    inspect_python,
    probe_notebook_imports,
    read_notebook_kernel_hint,
)


def _make_env(
    *,
    executable: str = r"C:\proj\.venv\Scripts\python.exe",
    prefix: str = r"C:\proj\.venv",
    python_version: str = "3.12.4",
    in_virtualenv: bool = True,
    env_manager: str = "venv",
    env_name: str = ".venv",
    sys_platform: str = "win32",
    packages: dict | None = None,
    missing_dependencies: list | None = None,
) -> EnvironmentInfo:
    pkgs = dict(packages or {})
    return EnvironmentInfo(
        executable=executable,
        resolved_executable=executable,
        python_version=python_version,
        major_minor=".".join(python_version.split(".")[:2]),
        prefix=prefix,
        resolved_prefix=prefix,
        base_prefix=r"C:\Python312",
        in_virtualenv=in_virtualenv,
        env_manager=env_manager,
        env_name=env_name,
        sys_platform=sys_platform,
        platform_system="Windows" if sys_platform == "win32" else "Linux",
        packages=pkgs,
        raw_names={k: k for k in pkgs},
        missing_dependencies=list(missing_dependencies or []),
    )


class TestRulesAndChecker(unittest.TestCase):
    def test_known_bad_rules_schema_is_valid(self) -> None:
        rules = load_rules()
        self.assertGreaterEqual(len(rules), 10)
        seen_ids = set()
        for rule in rules:
            self.assertIn("id", rule)
            self.assertNotIn(rule["id"], seen_ids)
            seen_ids.add(rule["id"])
            self.assertIn(rule["severity"], ("error", "warning"))
            self.assertTrue(rule["conditions"])
            self.assertTrue(rule["title"])
            self.assertTrue(rule["explanation"])

    def test_numpy2_pandas_old_triggers_and_fixed_version_passes(self) -> None:
        bad_env = _make_env(packages={"numpy": "2.1.0", "pandas": "2.0.3", "ipykernel": "6.29.5"})
        issues = evaluate_rules(bad_env)
        ids = {i.id for i in issues}
        self.assertIn("numpy2-pandas-old", ids)
        self.assertNotIn("py312-ipykernel-old", ids)

        good_env = _make_env(packages={"numpy": "2.1.0", "pandas": "2.2.3", "ipykernel": "6.29.5"})
        self.assertEqual(evaluate_rules(good_env), [])

    def test_build_install_command_uv_without_pip(self) -> None:
        uv_env = _make_env(
            executable="/app/.venv/bin/python",
            prefix="/app/.venv",
            env_manager="uv",
            sys_platform="linux",
            packages={"numpy": "2.1.0"},
        )
        cmd = build_install_command(uv_env, ["pandas>=2.2.2"], upgrade=True)
        self.assertEqual(cmd, "uv pip install --python /app/.venv/bin/python --upgrade 'pandas>=2.2.2'")

    def test_kernel_mismatch_and_missing_ipykernel(self) -> None:
        ws_env = _make_env(
            executable=r"C:\proj\.venv\Scripts\python.exe",
            prefix=r"C:\proj\.venv",
            packages={"pip": "24.0"},
        )
        global_kernel = _make_env(
            executable=r"C:\Python312\python.exe",
            prefix=r"C:\Python312",
            in_virtualenv=False,
            env_manager="global",
            env_name="global",
            packages={"ipykernel": "6.29.5", "numpy": "2.1.0", "pandas": "2.0.3"},
        )

        def fake_inspect(path: str):
            if "Python312" in path:
                return global_kernel
            return ws_env

        with patch("kerneldoc.checker.discover_workspace_envs", return_value=[Path(ws_env.executable)]), \
             patch("kerneldoc.checker.discover_kernelspecs", return_value=[]), \
             patch("kerneldoc.checker.inspect_python", side_effect=fake_inspect):
            report = diagnose_environment(kernel_python=global_kernel.executable)

        self.assertEqual(report.status, "error")
        ids = {i.id for i in report.issues}
        self.assertIn("kernel-interpreter-mismatch", ids)
        self.assertIn("missing-ipykernel", ids)
        self.assertIn("numpy2-pandas-old", ids)

    def test_build_install_command_windows_spaces_and_parens(self) -> None:
        win_env = _make_env(
            executable=r"C:\Projects\my project\.venv\Scripts\python.exe",
            prefix=r"C:\Projects\my project\.venv",
            sys_platform="win32",
            packages={"numpy": "2.1.0"},
        )
        cmd = build_install_command(win_env, ["pandas>=2.2.2", "pkg[extra]"], upgrade=True)
        self.assertEqual(
            cmd,
            r'"C:\Projects\my project\.venv\Scripts\python.exe" -m pip install --upgrade "pandas>=2.2.2" "pkg[extra]"',
        )

    def test_broken_dependency_reported(self) -> None:
        env = _make_env(
            packages={"ipykernel": "6.29.5", "pandas": "2.2.3"},
            missing_dependencies=[
                MissingDependency(required_by="pandas", dependency="numpy", specifier=">=1.26.0")
            ],
        )
        with patch("kerneldoc.checker.discover_workspace_envs", return_value=[Path(env.executable)]), \
             patch("kerneldoc.checker.discover_kernelspecs", return_value=[]), \
             patch("kerneldoc.checker.inspect_python", return_value=env):
            report = diagnose_environment()

        self.assertEqual(report.status, "error")
        self.assertTrue(any(i.id == "broken-dep-pandas-numpy" for i in report.issues))

    def test_real_python_inspect_and_notebook_kernelspec(self) -> None:
        import sys

        info = inspect_python(sys.executable)
        self.assertTrue(info.python_version)
        self.assertIsInstance(info.packages, dict)

        with tempfile.TemporaryDirectory() as tmp:
            nb_path = Path(tmp) / "lesson.ipynb"
            nb_path.write_text(
                json.dumps({"metadata": {"kernelspec": {"name": "custom-py", "display_name": "Custom Py"}}}),
                encoding="utf-8",
            )
            hint = read_notebook_kernel_hint(str(nb_path))
            self.assertEqual(hint["name"], "custom-py")

            kdir = Path(tmp) / "jupyter" / "kernels" / "custom-py"
            kdir.mkdir(parents=True)
            (kdir / "kernel.json").write_text(
                json.dumps({"argv": [sys.executable, "-m", "ipykernel_launcher"], "display_name": "Custom Py", "language": "python"}),
                encoding="utf-8",
            )
            with patch.dict("os.environ", {"JUPYTER_PATH": str(Path(tmp) / "jupyter")}):
                specs = discover_kernelspecs(workspace=tmp, extra_prefixes=[])
            matched = [s for s in specs if s.name == "custom-py"]
            self.assertEqual(len(matched), 1)
            self.assertTrue(matched[0].executable_exists)

    def test_env_kernelspec_bare_python_resolves_to_env_not_global(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_dir = Path(tmp) / ".venv"
            scripts_dir = env_dir / "Scripts"
            scripts_dir.mkdir(parents=True)
            fake_py = scripts_dir / "python.exe"
            fake_py.write_text("", encoding="utf-8")

            kdir = env_dir / "share" / "jupyter" / "kernels" / "python3"
            kdir.mkdir(parents=True)
            (kdir / "kernel.json").write_text(
                json.dumps(
                    {
                        "argv": ["python", "-m", "ipykernel_launcher", "-f", "{connection_file}"],
                        "display_name": "Python 3 (ipykernel)",
                        "language": "python",
                    }
                ),
                encoding="utf-8",
            )

            specs = discover_kernelspecs(workspace=tmp, extra_prefixes=[str(env_dir)])
            env_py3 = [s for s in specs if s.name == "python3" and s.source == "env"]
            self.assertEqual(len(env_py3), 1)
            self.assertEqual(Path(env_py3[0].resolved_python).resolve(), fake_py.resolve())

    def test_live_display_name_matches_venv_and_distinguishes_global(self) -> None:
        ws_env = _make_env(
            executable=r"C:\proj\.venv\Scripts\python.exe",
            prefix=r"C:\proj\.venv",
            python_version="3.11.9",
            packages={"ipykernel": "6.29.5", "pip": "24.0"},
        )
        global_env = _make_env(
            executable=r"C:\Python311\python.exe",
            prefix=r"C:\Python311",
            python_version="3.11.9",
            in_virtualenv=False,
            env_manager="global",
            env_name="global",
            packages={"ipykernel": "6.29.5"},
        )
        env_spec = KernelSpecInfo(
            name="python3",
            display_name="Python 3 (ipykernel)",
            language="python",
            kernel_dir=r"C:\proj\.venv\share\jupyter\kernels\python3",
            argv0="python",
            python_executable="python",
            resolved_python=ws_env.executable,
            executable_exists=True,
            source="env",
        )
        user_global_spec = KernelSpecInfo(
            name="python3",
            display_name="Python 3 (ipykernel)",
            language="python",
            kernel_dir=r"C:\Users\me\AppData\Roaming\jupyter\kernels\python3",
            argv0=global_env.executable,
            python_executable=global_env.executable,
            resolved_python=global_env.executable,
            executable_exists=True,
            source="user",
        )

        def fake_inspect(path: str):
            if "Python311" in path:
                return global_env
            return ws_env

        with patch("kerneldoc.checker.discover_workspace_envs", return_value=[Path(ws_env.executable)]), \
             patch("kerneldoc.checker.discover_kernelspecs", return_value=[env_spec, user_global_spec]), \
             patch("kerneldoc.checker.inspect_python", side_effect=fake_inspect):
            ok_report = diagnose_environment(
                kernel_name="python3",
                kernel_display_name=".venv (3.11.9)",
            )
            mismatch_report = diagnose_environment(
                kernel_name="python3",
                kernel_display_name="Python 3.11.9",
            )

        self.assertEqual(ok_report.status, "ok")
        self.assertEqual(ok_report.issues, [])
        self.assertEqual(mismatch_report.status, "error")
        self.assertIn("kernel-interpreter-mismatch", {i.id for i in mismatch_report.issues})

    def test_extract_notebook_imports_and_real_probe(self) -> None:
        import sys

        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "local_helper.py").write_text("x = 1\n", encoding="utf-8")
            nb_path = Path(tmp) / "lab.ipynb"
            nb_path.write_text(
                json.dumps(
                    {
                        "cells": [
                            {
                                "cell_type": "code",
                                "source": [
                                    "%matplotlib inline\n",
                                    "import json\n",
                                    "import local_helper\n",
                                    "from sklearn.metrics import accuracy_score\n",
                                    "import definitely_not_installed_xyz as xyz\n",
                                ],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            mods = extract_notebook_imports(str(nb_path), workspace=tmp)
            self.assertEqual(mods, ["json", "sklearn", "definitely_not_installed_xyz"])

            probe = probe_notebook_imports(sys.executable, ["json", "definitely_not_installed_xyz"])
            self.assertEqual(probe["missing"], ["definitely_not_installed_xyz"])
            self.assertEqual(probe["failed"], [])

    def test_notebook_import_diagnostics_missing_app_control_and_broken(self) -> None:
        env = _make_env(
            executable=r"C:\proj\.venv\Scripts\python.exe",
            prefix=r"C:\proj\.venv",
            python_version="3.11.9",
            packages={"ipykernel": "6.29.5", "pandas": "3.0.1"},
        )

        with tempfile.TemporaryDirectory() as tmp:
            nb_path = Path(tmp) / "nb.ipynb"
            nb_path.write_text(
                json.dumps(
                    {
                        "metadata": {"kernelspec": {"name": "python3", "display_name": ".venv (3.11.9)"}},
                        "cells": [
                            {"cell_type": "code", "source": "import pandas as pd\nimport sklearn\n"}
                        ],
                    }
                ),
                encoding="utf-8",
            )

            # 1) Missing package + Windows Application Control block on pandas 3.x
            probe_app_control = {
                "missing": ["sklearn"],
                "failed": [
                    {
                        "module": "pandas",
                        "distribution": "pandas",
                        "error_type": "ImportError",
                        "error_message": "DLL load failed while importing aggregations: An Application Control policy has blocked this file.",
                    }
                ],
            }
            with patch("kerneldoc.checker.discover_workspace_envs", return_value=[Path(env.executable)]), \
                 patch("kerneldoc.checker.discover_kernelspecs", return_value=[]), \
                 patch("kerneldoc.checker.inspect_python", return_value=env), \
                 patch("kerneldoc.checker.probe_notebook_imports", return_value=probe_app_control):
                report1 = diagnose_environment(notebook_path=str(nb_path), workspace=tmp)

            by_id1 = {i.id: i for i in report1.issues}
            self.assertIn("missing-notebook-packages", by_id1)
            self.assertIn("scikit-learn", by_id1["missing-notebook-packages"].fix_command or "")
            self.assertIn("app-control-blocked-pandas", by_id1)
            self.assertIn("pandas>=2.2.2,<3.0", by_id1["app-control-blocked-pandas"].fix_command or "")

            # 2) Corrupted partial install (cannot import name ...)
            probe_corrupt = {
                "missing": [],
                "failed": [
                    {
                        "module": "pandas",
                        "distribution": "pandas",
                        "error_type": "ImportError",
                        "error_message": "cannot import name 'value_counts' from 'pandas.core.algorithms'",
                    }
                ],
            }
            with patch("kerneldoc.checker.discover_workspace_envs", return_value=[Path(env.executable)]), \
                 patch("kerneldoc.checker.discover_kernelspecs", return_value=[]), \
                 patch("kerneldoc.checker.inspect_python", return_value=env), \
                 patch("kerneldoc.checker.probe_notebook_imports", return_value=probe_corrupt):
                report2 = diagnose_environment(notebook_path=str(nb_path), workspace=tmp)

            by_id2 = {i.id: i for i in report2.issues}
            self.assertIn("broken-import-pandas", by_id2)
            self.assertIn("--force-reinstall pandas", by_id2["broken-import-pandas"].fix_command or "")

            # 3) Do not duplicate broken-import when a known-bad rule already flagged pandas
            conflict_env = _make_env(
                executable=r"C:\proj\.venv\Scripts\python.exe",
                prefix=r"C:\proj\.venv",
                python_version="3.11.9",
                packages={"ipykernel": "6.29.5", "numpy": "2.1.0", "pandas": "2.0.3"},
            )
            with patch("kerneldoc.checker.discover_workspace_envs", return_value=[Path(conflict_env.executable)]), \
                 patch("kerneldoc.checker.discover_kernelspecs", return_value=[]), \
                 patch("kerneldoc.checker.inspect_python", return_value=conflict_env), \
                 patch("kerneldoc.checker.probe_notebook_imports", return_value=probe_corrupt):
                report3 = diagnose_environment(notebook_path=str(nb_path), workspace=tmp)

            ids3 = {i.id for i in report3.issues}
            self.assertIn("numpy2-pandas-old", ids3)
            self.assertNotIn("broken-import-pandas", ids3)


if __name__ == "__main__":
    unittest.main()
