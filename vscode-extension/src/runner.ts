import { execFile } from "child_process";
import * as fs from "fs";
import * as path from "path";
import { CheckOptions, DiagnosticReport } from "./types";

export function buildDoctorArgs(options: CheckOptions): string[] {
  if (options.demo) {
    return ["-m", "kerneldoc", "demo", "--json"];
  }
  const args = ["-m", "kerneldoc", "check", "--json"];
  if (options.pythonExecutable) {
    args.push("--python", options.pythonExecutable);
  }
  if (options.kernelPython) {
    args.push("--kernel-python", options.kernelPython);
  }
  if (options.kernelName) {
    args.push("--kernel-name", options.kernelName);
  }
  if (options.kernelDisplayName) {
    args.push("--kernel-display-name", options.kernelDisplayName);
  }
  if (options.notebookPath) {
    args.push("--notebook", options.notebookPath);
  }
  if (options.workspacePath) {
    args.push("--workspace", options.workspacePath);
  }
  return args;
}

export function getCandidateLaunchers(preferredPython?: string): string[] {
  const candidates: string[] = [];
  if (preferredPython && preferredPython.trim()) {
    candidates.push(preferredPython.trim());
  }
  if (process.platform === "win32") {
    candidates.push("python", "py");
  } else {
    candidates.push("python3", "python");
  }
  return Array.from(new Set(candidates));
}

export function resolveBundledDir(extensionRoot: string): string {
  const bundled = path.join(extensionRoot, "bundled");
  if (fs.existsSync(path.join(bundled, "kerneldoc"))) {
    return bundled;
  }
  const devSrc = path.resolve(extensionRoot, "..", "src");
  if (fs.existsSync(path.join(devSrc, "kerneldoc"))) {
    return devSrc;
  }
  throw new Error(
    `Could not locate bundled kerneldoc Python package under ${extensionRoot}`
  );
}

function execFileAsync(
  cmd: string,
  args: string[],
  env: NodeJS.ProcessEnv,
  cwd?: string
): Promise<{ stdout: string; stderr: string; code: number }> {
  return new Promise((resolve, reject) => {
    execFile(
      cmd,
      args,
      { env, cwd, timeout: 20000, maxBuffer: 2 * 1024 * 1024 },
      (err, stdout, stderr) => {
        if (!err) {
          resolve({ stdout, stderr, code: 0 });
          return;
        }
        const execErr = err as NodeJS.ErrnoException & { code?: number | string };
        if (execErr.code === "ENOENT") {
          reject(err);
          return;
        }
        // kerneldoc returns exit code 1 when issues are found, still printing JSON
        if (typeof execErr.code === "number" && stdout && stdout.trim().startsWith("{")) {
          resolve({ stdout, stderr, code: execErr.code });
          return;
        }
        reject(new Error(stderr?.trim() || stdout?.trim() || err.message));
      }
    );
  });
}

export async function runDoctorCheck(options: CheckOptions): Promise<DiagnosticReport> {
  const args = buildDoctorArgs(options);
  const env: NodeJS.ProcessEnv = {
    ...process.env,
    PYTHONPATH: options.bundledDir,
    PYTHONIOENCODING: "utf-8",
  };

  const launchers = getCandidateLaunchers(options.pythonExecutable);
  let lastError: unknown = null;

  for (const launcher of launchers) {
    try {
      const result = await execFileAsync(launcher, args, env, options.workspacePath);
      const parsed = JSON.parse(result.stdout) as DiagnosticReport;
      if (parsed.error && !parsed.python) {
        throw new Error(parsed.error);
      }
      return parsed;
    } catch (err) {
      const code = (err as NodeJS.ErrnoException)?.code;
      lastError = err;
      if (code === "ENOENT") {
        continue;
      }
      // If a launcher ran and produced invalid output or failed, try fallback only on ENOENT
      if (launcher === options.pythonExecutable) {
        continue;
      }
      throw err;
    }
  }

  throw new Error(
    `Unable to run Python diagnostic probe. Ensure Python 3.8+ is installed. (${String(lastError)})`
  );
}
