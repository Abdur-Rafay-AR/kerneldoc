"""Tests for the notebook-doctor CLI."""

import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from notebook_doctor.checker import DiagnosticIssue, DiagnosticReport
from notebook_doctor.cli import main


class TestCli(unittest.TestCase):
    def test_demo_json_output(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["demo", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["status"], "error")
        self.assertTrue(len(payload["issues"]) >= 1)

    def test_rules_json_output(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["rules", "--json"])
        self.assertEqual(rc, 0)
        rules = json.loads(buf.getvalue())
        self.assertIsInstance(rules, list)
        self.assertGreater(len(rules), 5)

    def test_check_missing_python_returns_exit_2(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["check", "--python", "Z:/does/not/exist/python.exe", "--json"])
        self.assertEqual(rc, 2)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["status"], "error")

    def test_strict_flag_turns_warning_into_exit_1(self) -> None:
        warn_report = DiagnosticReport(
            status="warning",
            summary="1 warning",
            python={
                "executable": "python",
                "python_version": "3.11.9",
                "env_manager": "venv",
                "env_name": ".venv",
                "in_virtualenv": True,
                "package_count": 5,
            },
            kernel=None,
            workspace_envs=[],
            issues=[
                DiagnosticIssue(
                    id="warn-1",
                    severity="warning",
                    category="missing_ipykernel",
                    title="Warning",
                    explanation="Test warning",
                    symptom="None",
                )
            ],
        )
        with patch("notebook_doctor.cli.diagnose_environment", return_value=warn_report):
            buf1 = io.StringIO()
            with redirect_stdout(buf1):
                self.assertEqual(main(["check", "--json"]), 0)
            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                self.assertEqual(main(["check", "--strict", "--json"]), 1)


if __name__ == "__main__":
    unittest.main()
