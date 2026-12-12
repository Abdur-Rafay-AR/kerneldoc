import * as vscode from "vscode";
import { renderReportHtml, ReportNotice } from "./reportPanel";
import { resolveBundledDir, runDoctorCheck } from "./runner";
import { adaptCommandForShell } from "./shellCommand";
import { DiagnosticReport } from "./types";

let statusBarItem: vscode.StatusBarItem;
let diagnosticCollection: vscode.DiagnosticCollection;
let reportPanel: vscode.WebviewPanel | undefined;
let latestReport: DiagnosticReport | undefined;
let latestNotice: ReportNotice | undefined;
let lastActiveNotebookUri: vscode.Uri | undefined;
let checkSeq = 0;
let bundledDir: string;
const lastNotifiedKey = new Map<string, string>();
const pendingFixTerminals = new Set<vscode.Terminal>();

// eslint-disable-next-line @typescript-eslint/no-explicit-any
async function getPythonExtensionApi(): Promise<any | undefined> {
  try {
    const pyExt =
      vscode.extensions.getExtension("ms-python.python") ||
      vscode.extensions.getExtension("ms-toolsai.python");
    if (!pyExt) {
      return undefined;
    }
    return pyExt.isActive ? pyExt.exports : await pyExt.activate();
  } catch {
    return undefined;
  }
}

async function getActiveWorkspacePython(resource?: vscode.Uri): Promise<string | undefined> {
  try {
    const api = await getPythonExtensionApi();
    const envApi = api?.environments;
    if (envApi?.getActiveEnvironmentPath) {
      const active = await envApi.getActiveEnvironmentPath(resource);
      if (active?.path) {
        return String(active.path);
      }
    }
  } catch {
    // Gracefully ignore if ms-python.python API shape differs
  }
  return undefined;
}

interface SelectedNotebookKernelInfo {
  kernelPython?: string;
  kernelName?: string;
  kernelDisplayName?: string;
}

function getTargetNotebook(): vscode.NotebookDocument | undefined {
  if (vscode.window.activeNotebookEditor?.notebook) {
    return vscode.window.activeNotebookEditor.notebook;
  }
  if (lastActiveNotebookUri) {
    const remembered = vscode.workspace.notebookDocuments.find(
      (doc) => doc.uri.toString() === lastActiveNotebookUri?.toString()
    );
    if (remembered) {
      return remembered;
    }
  }
  return (
    vscode.window.visibleNotebookEditors[0]?.notebook ||
    vscode.workspace.notebookDocuments[0]
  );
}

async function getSelectedNotebookKernelInfo(
  notebook?: vscode.NotebookDocument
): Promise<SelectedNotebookKernelInfo> {
  if (!notebook) {
    return {};
  }

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const meta = (notebook.metadata || {}) as Record<string, any>;
  const kernelspec = meta.kernelspec || {};
  const kernelName =
    typeof kernelspec.name === "string" && kernelspec.name.trim()
      ? kernelspec.name.trim()
      : undefined;
  const kernelDisplayName =
    typeof kernelspec.display_name === "string" && kernelspec.display_name.trim()
      ? kernelspec.display_name.trim()
      : undefined;

  const metaInterpreter =
    meta.vscode?.interpreter?.path ||
    meta.interpreter?.path ||
    meta.custom?.metadata?.interpreter?.path;
  if (typeof metaInterpreter === "string" && metaInterpreter.trim()) {
    return {
      kernelPython: metaInterpreter.trim(),
      kernelName,
      kernelDisplayName,
    };
  }

  try {
    const jupyterExt = vscode.extensions.getExtension("ms-toolsai.jupyter");
    if (jupyterExt) {
      const api = jupyterExt.isActive ? jupyterExt.exports : await jupyterExt.activate();
      if (api?.kernels?.getKernel) {
        const kernel = await api.kernels.getKernel(notebook.uri);
        const execPath =
          kernel?.connection?.kernelSpec?.executable ||
          kernel?.kernelSpec?.executable ||
          kernel?.pythonPath;
        if (typeof execPath === "string" && execPath.trim()) {
          return { kernelPython: execPath.trim(), kernelName, kernelDisplayName };
        }
      }
    }
  } catch {
    // Gracefully fall back to metadata/environment matching
  }

  // Try matching VS Code's live kernelspec display_name against known Python environments
  if (kernelDisplayName) {
    try {
      const pyApi = await getPythonExtensionApi();
      const known = pyApi?.environments?.known;
      if (Array.isArray(known)) {
        const verMatch = kernelDisplayName.match(/\b(\d+\.\d+(?:\.\d+)?)\b/);
        for (const env of known) {
          const execPath = env?.executable?.uri?.fsPath || env?.executable?.path || env?.path;
          const envName = env?.environment?.name;
          if (typeof execPath !== "string" || !execPath.trim() || typeof envName !== "string" || !envName) {
            continue;
          }
          const escaped = envName.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
          const nameRe = new RegExp(`(?:^|[\\s(:[\\]])${escaped}(?:$|[\\s)\\]:])`, "i");
          if (!nameRe.test(kernelDisplayName)) {
            continue;
          }
          if (verMatch) {
            const envVer = env?.version?.sysVersion || "";
            if (envVer && !String(envVer).startsWith(verMatch[1])) {
              continue;
            }
          }
          return { kernelPython: execPath.trim(), kernelName, kernelDisplayName };
        }
      }
    } catch {
      // Fall back to Python core kernelspec matching
    }
  }

  return { kernelName, kernelDisplayName };
}

function updateStatusBar(report: DiagnosticReport): void {
  if (report.status === "ok") {
    statusBarItem.text = "$(pass) Env OK";
    statusBarItem.tooltip = report.summary;
    statusBarItem.backgroundColor = undefined;
  } else if (report.status === "warning") {
    statusBarItem.text = `$(warning) Env: ${report.issues.length} warning(s)`;
    statusBarItem.tooltip = `${report.summary} (Click to view fix)`;
    statusBarItem.backgroundColor = new vscode.ThemeColor(
      "statusBarItem.warningBackground"
    );
  } else {
    statusBarItem.text = `$(error) Env: ${report.issues.length} issue(s)`;
    statusBarItem.tooltip = `${report.summary} (Click to view fix)`;
    statusBarItem.backgroundColor = new vscode.ThemeColor(
      "statusBarItem.errorBackground"
    );
  }
  statusBarItem.show();
}

function updateDiagnostics(
  notebook: vscode.NotebookDocument | undefined,
  report: DiagnosticReport
): void {
  diagnosticCollection.clear();
  if (!notebook || report.issues.length === 0) {
    return;
  }
  const targetUri = notebook.cellCount > 0 ? notebook.cellAt(0).document.uri : notebook.uri;
  const range = new vscode.Range(0, 0, 0, 1);
  const diags = report.issues.map((issue) => {
    const severity =
      issue.severity === "error"
        ? vscode.DiagnosticSeverity.Error
        : vscode.DiagnosticSeverity.Warning;
    const msg = issue.fix_command
      ? `${issue.title}: ${issue.explanation} (Fix: ${issue.fix_command})`
      : `${issue.title}: ${issue.explanation}`;
    const d = new vscode.Diagnostic(range, msg, severity);
    d.source = "KernelDoc";
    return d;
  });
  diagnosticCollection.set(targetUri, diags);
}

function runCommandInTerminal(command: string): void {
  const term =
    vscode.window.terminals.find((t) => t.name === "KernelDoc") ||
    vscode.window.createTerminal("KernelDoc");
  const targetShell = term.state?.shell || vscode.env.shell;
  const adapted = adaptCommandForShell(command, targetShell);
  pendingFixTerminals.add(term);
  term.show(true);
  term.sendText(adapted, true);

  latestNotice = {
    kind: "info",
    text: "Running fix in the KernelDoc terminal... This report will refresh automatically when it finishes. Remember to click Restart on your notebook kernel afterward.",
  };
  if (reportPanel && latestReport) {
    reportPanel.webview.html = renderReportHtml(
      latestReport,
      vscode.env.shell,
      latestNotice
    );
  }
}

function showOrUpdatePanel(
  context: vscode.ExtensionContext,
  report: DiagnosticReport
): void {
  if (!reportPanel) {
    reportPanel = vscode.window.createWebviewPanel(
      "kerneldocReport",
      "KernelDoc",
      vscode.ViewColumn.Beside,
      { enableScripts: true }
    );
    reportPanel.onDidDispose(
      () => {
        reportPanel = undefined;
      },
      null,
      context.subscriptions
    );
    reportPanel.webview.onDidReceiveMessage(
      async (msg) => {
        if (msg.action === "runFix" && msg.command) {
          runCommandInTerminal(String(msg.command));
        } else if (msg.action === "copyFix" && msg.command) {
          const adapted = adaptCommandForShell(String(msg.command), vscode.env.shell);
          await vscode.env.clipboard.writeText(adapted);
          vscode.window.showInformationMessage("Fix command copied to clipboard.");
        } else if (msg.action === "recheck") {
          await runCheckForActiveContext(context, true);
        }
      },
      null,
      context.subscriptions
    );
  }
  reportPanel.webview.html = renderReportHtml(
    report,
    vscode.env.shell,
    latestNotice
  );
  reportPanel.reveal(vscode.ViewColumn.Beside, true);
}

async function maybeNotify(
  context: vscode.ExtensionContext,
  notebook: vscode.NotebookDocument | undefined,
  report: DiagnosticReport,
  forceNotify: boolean
): Promise<void> {
  const showNotifs = vscode.workspace
    .getConfiguration("kerneldoc")
    .get<boolean>("showNotifications", true);
  if (!showNotifs && !forceNotify) {
    return;
  }

  if (report.issues.length === 0) {
    if (forceNotify) {
      vscode.window.showInformationMessage(`KernelDoc: ${report.summary}`);
    }
    return;
  }

  const docKey = notebook?.uri.toString() || "workspace";
  const signature = `${report.status}:${report.issues.map((i) => i.id).join(",")}`;
  if (!forceNotify && lastNotifiedKey.get(docKey) === signature) {
    return;
  }
  lastNotifiedKey.set(docKey, signature);

  const primary = report.issues[0];
  const actions: string[] = [];
  if (primary.fix_command) {
    actions.push("Run Fix in Terminal", "Copy Fix");
  }
  actions.push("View Report");

  const picker =
    report.status === "error"
      ? vscode.window.showErrorMessage
      : vscode.window.showWarningMessage;

  const choice = await picker(
    `KernelDoc: ${primary.title}`,
    ...actions
  );

  if (choice === "Run Fix in Terminal" && primary.fix_command) {
    runCommandInTerminal(primary.fix_command);
  } else if (choice === "Copy Fix" && primary.fix_command) {
    await vscode.env.clipboard.writeText(
      adaptCommandForShell(primary.fix_command, vscode.env.shell)
    );
    vscode.window.showInformationMessage("Fix command copied to clipboard.");
  } else if (choice === "View Report") {
    showOrUpdatePanel(context, report);
  }
}

async function runCheckForActiveContext(
  context: vscode.ExtensionContext,
  interactive: boolean,
  notice?: ReportNotice
): Promise<void> {
  const mySeq = ++checkSeq;
  const notebook = getTargetNotebook();
  if (notebook) {
    lastActiveNotebookUri = notebook.uri;
  }
  const folder =
    (notebook && vscode.workspace.getWorkspaceFolder(notebook.uri)) ||
    vscode.workspace.workspaceFolders?.[0];
  const workspacePath = folder?.uri.fsPath;
  const configuredPy = vscode.workspace
    .getConfiguration("kerneldoc")
    .get<string>("pythonPath", "")
    .trim();

  const activePy =
    (await getActiveWorkspacePython(notebook?.uri || folder?.uri)) ||
    (configuredPy || undefined);
  const kernelInfo = await getSelectedNotebookKernelInfo(notebook);

  statusBarItem.text = "$(sync~spin) Checking Env...";
  statusBarItem.show();

  try {
    const report = await runDoctorCheck({
      bundledDir,
      pythonExecutable: activePy,
      kernelPython: kernelInfo.kernelPython,
      kernelName: kernelInfo.kernelName,
      kernelDisplayName: kernelInfo.kernelDisplayName,
      notebookPath: notebook?.uri.fsPath,
      workspacePath,
    });
    if (mySeq !== checkSeq) {
      return;
    }
    latestReport = report;
    latestNotice = notice;
    updateStatusBar(report);
    updateDiagnostics(notebook, report);
    if (reportPanel) {
      reportPanel.webview.html = renderReportHtml(
        report,
        vscode.env.shell,
        latestNotice
      );
    } else if (notice && notice.kind === "info" && report.issues.length === 0) {
      const choice = await vscode.window.showInformationMessage(
        `KernelDoc: ${report.summary} Restart your notebook kernel for changes to take effect.`,
        "View Report"
      );
      if (choice === "View Report") {
        showOrUpdatePanel(context, report);
      }
    }
    if (!notice) {
      await maybeNotify(context, notebook, report, interactive);
    }
  } catch (err) {
    if (mySeq !== checkSeq) {
      return;
    }
    statusBarItem.text = "$(warning) KernelDoc Error";
    statusBarItem.tooltip = String(err);
    statusBarItem.show();
    if (interactive) {
      vscode.window.showErrorMessage(`KernelDoc failed: ${String(err)}`);
    }
  }
}

export function activate(context: vscode.ExtensionContext): void {
  bundledDir = resolveBundledDir(context.extensionPath);

  diagnosticCollection = vscode.languages.createDiagnosticCollection(
    "kerneldoc"
  );
  statusBarItem = vscode.window.createStatusBarItem(
    vscode.StatusBarAlignment.Right,
    100
  );
  statusBarItem.command = "kerneldoc.showDetails";

  context.subscriptions.push(diagnosticCollection, statusBarItem);

  context.subscriptions.push(
    vscode.commands.registerCommand("kerneldoc.check", async () => {
      await runCheckForActiveContext(context, true);
    }),
    vscode.commands.registerCommand("kerneldoc.showDetails", async () => {
      if (!latestReport) {
        await runCheckForActiveContext(context, false);
      }
      if (latestReport) {
        showOrUpdatePanel(context, latestReport);
      }
    }),
    vscode.commands.registerCommand("kerneldoc.showDemo", async () => {
      const report = await runDoctorCheck({ bundledDir, demo: true });
      latestReport = report;
      updateStatusBar(report);
      showOrUpdatePanel(context, report);
    }),
    vscode.commands.registerCommand("kerneldoc.runPrimaryFix", async () => {
      if (!latestReport) {
        await runCheckForActiveContext(context, false);
      }
      const fixCmd = latestReport?.issues.find((i) => i.fix_command)?.fix_command;
      if (!fixCmd) {
        vscode.window.showInformationMessage(
          "KernelDoc: No fix command needed right now."
        );
        return;
      }
      runCommandInTerminal(fixCmd);
    })
  );

  const autoCheck = () =>
    vscode.workspace
      .getConfiguration("kerneldoc")
      .get<boolean>("autoCheckOnOpen", true);

  context.subscriptions.push(
    vscode.workspace.onDidOpenNotebookDocument((doc) => {
      lastActiveNotebookUri = doc.uri;
      if (autoCheck()) {
        void runCheckForActiveContext(context, false);
      }
    }),
    vscode.window.onDidChangeActiveNotebookEditor((editor) => {
      if (editor?.notebook) {
        lastActiveNotebookUri = editor.notebook.uri;
      }
      if (editor && autoCheck()) {
        void runCheckForActiveContext(context, false);
      }
    }),
    vscode.workspace.onDidChangeNotebookDocument((event) => {
      if (event.metadata) {
        lastActiveNotebookUri = event.notebook.uri;
        if (autoCheck()) {
          void runCheckForActiveContext(context, false);
        }
      }
    }),
    vscode.window.onDidCloseTerminal((term) => {
      pendingFixTerminals.delete(term);
    })
  );

  if (typeof vscode.window.onDidEndTerminalShellExecution === "function") {
    context.subscriptions.push(
      vscode.window.onDidEndTerminalShellExecution((event) => {
        const cmdLine = event.execution?.commandLine?.value || "";
        const isKernelDocTerm =
          event.terminal.name === "KernelDoc" ||
          pendingFixTerminals.has(event.terminal);
        const looksLikeEnvCmd = /\b(pip|pip3|uv|conda|mamba|poetry|ipykernel)\b/i.test(
          cmdLine
        );

        if (!isKernelDocTerm && !looksLikeEnvCmd) {
          return;
        }
        if (isKernelDocTerm && /Activate\.ps1/i.test(cmdLine) && !looksLikeEnvCmd) {
          return;
        }

        const wasFixRun =
          pendingFixTerminals.has(event.terminal) || isKernelDocTerm;
        pendingFixTerminals.delete(event.terminal);

        const notice: ReportNotice =
          typeof event.exitCode === "number" && event.exitCode !== 0
            ? {
                kind: "warn",
                text: `Command exited with code ${event.exitCode} — report updated. Check the terminal output and re-run if needed.`,
              }
            : {
                kind: "info",
                text: wasFixRun
                  ? "Fix command finished and report updated. Click Restart in your notebook toolbar if the kernel was already running so changes take effect."
                  : "Package command finished — report updated. Click Restart in your notebook toolbar if the kernel was already running.",
              };

        void runCheckForActiveContext(context, false, notice);
      })
    );
  }

  // Also re-check if the Jupyter extension reports a kernel start/change
  try {
    const jupyterExt = vscode.extensions.getExtension("ms-toolsai.jupyter");
    if (jupyterExt) {
      Promise.resolve(
        jupyterExt.isActive ? jupyterExt.exports : jupyterExt.activate()
      )
        .then((api) => {
          const onDidStart = api?.kernels?.onDidStartKernel;
          if (typeof onDidStart === "function") {
            context.subscriptions.push(
              onDidStart(() => {
                if (autoCheck()) {
                  void runCheckForActiveContext(context, false);
                }
              })
            );
          }
        })
        .catch(() => {
          // Ignore optional Jupyter API activation errors
        });
    }
  } catch {
    // Ignore optional Jupyter API errors
  }

  if (vscode.window.activeNotebookEditor && autoCheck()) {
    void runCheckForActiveContext(context, false);
  }
}

export function deactivate(): void {
  diagnosticCollection?.dispose();
  statusBarItem?.dispose();
}
