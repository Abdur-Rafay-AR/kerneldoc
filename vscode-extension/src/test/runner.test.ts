import * as assert from "assert";
import * as path from "path";
import test from "node:test";
import { renderReportHtml } from "../reportPanel";
import { buildDoctorArgs, resolveBundledDir, runDoctorCheck } from "../runner";

test("buildDoctorArgs builds check flags cleanly", () => {
  const args = buildDoctorArgs({
    bundledDir: "/tmp/bundled",
    pythonExecutable: "/proj/.venv/bin/python",
    kernelPython: "/usr/bin/python3",
    notebookPath: "/proj/lab.ipynb",
    workspacePath: "/proj",
  });
  assert.deepStrictEqual(args, [
    "-m",
    "notebook_doctor",
    "check",
    "--json",
    "--python",
    "/proj/.venv/bin/python",
    "--kernel-python",
    "/usr/bin/python3",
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
  assert.ok(html.includes("Notebook Env Doctor"));
  assert.ok(html.includes("Run Fix in Terminal"));
});
