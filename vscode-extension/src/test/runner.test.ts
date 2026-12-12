import * as assert from "assert";
import * as path from "path";
import test from "node:test";
import { renderReportHtml } from "../reportPanel";
import { buildDoctorArgs, resolveBundledDir, runDoctorCheck } from "../runner";
import { adaptCommandForShell, isPowerShellShell } from "../shellCommand";
import { DiagnosticReport } from "../types";

test("buildDoctorArgs builds check flags cleanly", () => {
  const args = buildDoctorArgs({
    bundledDir: "/tmp/bundled",
    pythonExecutable: "/proj/.venv/bin/python",
    kernelPython: "/usr/bin/python3",
    kernelName: "python3",
    kernelDisplayName: ".venv (3.11.9)",
    notebookPath: "/proj/lab.ipynb",
    workspacePath: "/proj",
  });
  assert.deepStrictEqual(args, [
    "-m",
    "kerneldoc",
    "check",
    "--json",
    "--python",
    "/proj/.venv/bin/python",
    "--kernel-python",
    "/usr/bin/python3",
    "--kernel-name",
    "python3",
    "--kernel-display-name",
    ".venv (3.11.9)",
    "--notebook",
    "/proj/lab.ipynb",
    "--workspace",
    "/proj",
  ]);
});

test("runDoctorCheck executes demo via bundled Python core", async () => {
  const extRoot = path.resolve(__dirname, "..", "..");
  const bundledDir = resolveBundledDir(extRoot);
  const report = await runDoctorCheck({ bundledDir, demo: true });
  assert.strictEqual(report.status, "error");
  assert.ok(report.issues.length >= 1);
  assert.ok(report.issues[0].fix_command);

  const html = renderReportHtml(report);
  assert.ok(html.includes("KernelDoc"));
  assert.ok(html.includes("Run Fix in Terminal"));
});

test("adaptCommandForShell adds & operator for quoted paths in PowerShell", () => {
  const raw =
    '"C:\\Projects\\my project\\.venv\\Scripts\\python.exe" -m ipykernel install --user --name .venv';
  const expectedPs = `& ${raw}`;

  assert.strictEqual(isPowerShellShell("pwsh"), true);
  assert.strictEqual(
    isPowerShellShell("C:\\WINDOWS\\System32\\WindowsPowerShell\\v1.0\\powershell.exe"),
    true
  );
  assert.strictEqual(isPowerShellShell("C:\\WINDOWS\\System32\\cmd.exe"), false);
  assert.strictEqual(isPowerShellShell("gitbash"), false);

  assert.strictEqual(adaptCommandForShell(raw, "pwsh"), expectedPs);
  assert.strictEqual(adaptCommandForShell(expectedPs, "pwsh"), expectedPs);
  assert.strictEqual(adaptCommandForShell(raw, "cmd"), raw);
  assert.strictEqual(adaptCommandForShell(expectedPs, "cmd"), raw);
  assert.strictEqual(adaptCommandForShell(expectedPs, "gitbash"), raw);

  // Unquoted executables and uv commands should not get & prepended
  const uvCmd = 'uv pip install --python "C:\\my path\\python.exe" --upgrade pandas';
  assert.strictEqual(adaptCommandForShell(uvCmd, "pwsh"), uvCmd);
});

test("renderReportHtml wraps long paths and adapts PowerShell fix commands", () => {
  const report: DiagnosticReport = {
    status: "error",
    summary: "Found 1 error(s) and 0 warning(s) in '.venv'.",
    python: {
      executable: "C:\\Projects\\my project\\.venv\\Scripts\\python.exe",
      python_version: "3.11.9",
      env_manager: "venv",
      env_name: ".venv",
      in_virtualenv: true,
      package_count: 10,
    },
    kernel: {
      executable: "C:\\Users\\me\\AppData\\Local\\Programs\\Python\\Python311\\python.exe",
      python_version: "3.11.9",
      env_manager: "global",
      env_name: "global",
      spec_name: "python3",
    },
    workspace_envs: ["C:\\Projects\\my project\\.venv\\Scripts\\python.exe"],
    issues: [
      {
        id: "kernel-interpreter-mismatch",
        severity: "error",
        category: "kernel_mismatch",
        title: "Notebook kernel uses a different Python than your project environment",
        explanation:
          "Your notebook kernel is running 'C:\\Users\\me\\AppData\\Local\\Programs\\Python\\Python311\\python.exe' (global).",
        symptom: "ModuleNotFoundError right after running pip install in your terminal",
        fix_command:
          '"C:\\Projects\\my project\\.venv\\Scripts\\python.exe" -m ipykernel install --user --name .venv',
        alternative_fix_command: null,
        packages_involved: ["ipykernel"],
      },
    ],
  };

  const html = renderReportHtml(
    report,
    "C:\\WINDOWS\\System32\\WindowsPowerShell\\v1.0\\powershell.exe",
    {
      kind: "info",
      text: "Fix command finished and report updated. Click Restart in your notebook toolbar.",
    }
  );
  assert.ok(html.includes("overflow-wrap: anywhere;"));
  assert.ok(html.includes("box-sizing: border-box;"));
  assert.ok(html.includes("Restart your notebook kernel after running a fix"));
  assert.ok(html.includes("Fix command finished and report updated."));
  assert.ok(
    html.includes(
      '&amp; &quot;C:\\Projects\\my project\\.venv\\Scripts\\python.exe&quot; -m ipykernel install --user --name .venv'
    )
  );
});
