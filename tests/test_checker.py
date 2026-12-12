"""Tests for rule evaluation, kernel mismatch detection, and diagnostics."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from notebook_doctor.checker import (
    build_install_command,
    diagnose_environment,
    evaluate_rules,
    load_rules,
)
from notebook_doctor.inspector import (
    EnvironmentInfo,
    KernelSpecInfo,
    MissingDependency,
    discover_kernelspecs,
    inspect_python,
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

        with patch("notebook_doctor.checker.discover_workspace_envs", return_value=[Path(ws_env.executable)]), \
             patch("notebook_doctor.checker.discover_kernelspecs", return_value=[]), \
             patch("notebook_doctor.checker.inspect_python", side_effect=fake_inspect):
            report = diagnose_environment(kernel_python=global_kernel.executable)

        self.assertEqual(report.status, "error")
        ids = {i.id for i in report.issues}
        self.assertIn("kernel-interpreter-mismatch", ids)
        self.assertIn("missing-ipykernel", ids)
        self.assertIn("numpy2-pandas-old", ids)

    def test_broken_dependency_reported(self) -> None:
        env = _make_env(
            packages={"ipykernel": "6.29.5", "pandas": "2.2.3"},
            missing_dependencies=[
                MissingDependency(required_by="pandas", dependency="numpy", specifier=">=1.26.0")
            ],
        )
        with patch("notebook_doctor.checker.discover_workspace_envs", return_value=[Path(env.executable)]), \
             patch("notebook_doctor.checker.discover_kernelspecs", return_value=[]), \
             patch("notebook_doctor.checker.inspect_python", return_value=env):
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


if __name__ == "__main__":
    unittest.main()
