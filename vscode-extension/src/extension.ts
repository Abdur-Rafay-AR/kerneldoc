import * as vscode from "vscode";
import { renderReportHtml } from "./reportPanel";
import { resolveBundledDir, runDoctorCheck } from "./runner";
import { DiagnosticReport } from "./types";

let statusBarItem: vscode.StatusBarItem;
let diagnosticCollection: vscode.DiagnosticCollection;
let reportPanel: vscode.WebviewPanel | undefined;
let latestReport: DiagnosticReport | undefined;
let bundledDir: string;
const lastNotifiedKey = new Map<string, string>();

async function getActiveWorkspacePython(resource?: vscode.Uri): Promise<string | undefined> {
  try {
    const pyExt = vscode.extensions.getExtension("ms-toolsai.python");
    if (!pyExt) {
      return undefined;
    }
    const api = pyExt.isActive ? pyExt.exports : await pyExt.activate();
    const envApi = api?.environments;
    if (envApi?.getActiveEnvironmentPath) {
      const active = await envApi.getActiveEnvironmentPath(resource);
      if (active?.path) {
        return String(active.path);
      }
    }
  } catch {
    // Gracefully ignore if ms-toolsai.python API shape differs
  }
  return undefined;
}

async function getSelectedNotebookKernelPython(
  notebook?: vscode.NotebookDocument
): Promise<string | undefined> {
  if (!notebook) {
    return undefined;
  }
  try {
    const jupyterExt = vscode.extensions.getExtension("ms-toolsai.jupyter");
    if (!jupyterExt) {
      return undefined;
    }
    const api = jupyterExt.isActive ? jupyterExt.exports : await jupyterExt.activate();
    if (api?.kernels?.getKernel) {
      const kernel = await api.kernels.getKernel(notebook.uri);
      const execPath =
        kernel?.connection?.kernelSpec?.executable ||
        kernel?.kernelSpec?.executable ||
        kernel?.pythonPath;
      if (typeof execPath === "string" && execPath.trim()) {
        return execPath;
      }
    }
  } catch {
    // Gracefully fall back to workspace/kernelspec discovery in Python core
  }
  return undefined;
}

function updateStatusBar(report: DiagnosticReport): void {
  if (report.status === "ok") {
    statusBarItem.text = "$(pass) Env OK";
    statusBarItem.tooltip = report.summary;
    statusBarItem.backgroundColor = undefined;
  } else if (report.status === "warning") {
    statusBarItem.text = `$(warning) Env: ${report.issues.length} warning(s)`;
    statusBarItem.tooltip = `${report.summary} — Click to view fix`;
    statusBarItem.backgroundColor = new vscode.ThemeColor(
      "statusBarItem.warningBackground"
    );
  } else {
    statusBarItem.text = `$(error) Env: ${report.issues.length} issue(s)`;
    statusBarItem.tooltip = `${report.summary} — Click to view fix`;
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
      ? `${issue.title} — ${issue.explanation} (Fix: ${issue.fix_command})`
      : `${issue.title} — ${issue.explanation}`;
    const d = new vscode.Diagnostic(range, msg, severity);
    d.source = "Notebook Env Doctor";
    return d;
  });
  diagnosticCollection.set(targetUri, diags);
}

function runCommandInTerminal(command: string): void {
  const term =
    vscode.window.terminals.find((t) => t.name === "Notebook Env Doctor") ||
    vscode.window.createTerminal("Notebook Env Doctor");
  term.show(true);
  term.sendText(command, true);
}

function showOrUpdatePanel(
  context: vscode.ExtensionContext,
  report: DiagnosticReport
): void {
  if (!reportPanel) {
    reportPanel = vscode.window.createWebviewPanel(
      "notebookEnvDoctorReport",
      "Notebook Env Doctor",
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
          await vscode.env.clipboard.writeText(String(msg.command));
          vscode.window.showInformationMessage("Fix command copied to clipboard.");
        } else if (msg.action === "recheck") {
          await runCheckForActiveContext(context, true);
        }
      },
      null,
      context.subscriptions
    );
  }
  reportPanel.webview.html = renderReportHtml(report);
  reportPanel.reveal(vscode.ViewColumn.Beside, true);
}

async function maybeNotify(
  context: vscode.ExtensionContext,
  notebook: vscode.NotebookDocument | undefined,
  report: DiagnosticReport,
  forceNotify: boolean
): Promise<void> {
  const showNotifs = vscode.workspace
    .getConfiguration("notebookDoctor")
    .get<boolean>("showNotifications", true);
  if (!showNotifs && !forceNotify) {
    return;
  }

  if (report.issues.length === 0) {
    if (forceNotify) {
      vscode.window.showInformationMessage(`Notebook Env Doctor: ${report.summary}`);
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
    `Notebook Env Doctor: ${primary.title}`,
    ...actions
  );

  if (choice === "Run Fix in Terminal" && primary.fix_command) {
    runCommandInTerminal(primary.fix_command);
  } else if (choice === "Copy Fix" && primary.fix_command) {
    await vscode.env.clipboard.writeText(primary.fix_command);
    vscode.window.showInformationMessage("Fix command copied to clipboard.");
  } else if (choice === "View Report") {
    showOrUpdatePanel(context, report);
  }
}

async function runCheckForActiveContext(
  context: vscode.ExtensionContext,
  interactive: boolean
): Promise<void> {
  const notebook = vscode.window.activeNotebookEditor?.notebook;
  const folder =
    (notebook && vscode.workspace.getWorkspaceFolder(notebook.uri)) ||
    vscode.workspace.workspaceFolders?.[0];
  const workspacePath = folder?.uri.fsPath;
  const configuredPy = vscode.workspace
    .getConfiguration("notebookDoctor")
    .get<string>("pythonPath", "")
    .trim();

  const activePy =
    (await getActiveWorkspacePython(notebook?.uri || folder?.uri)) ||
    (configuredPy || undefined);
  const kernelPy = await getSelectedNotebookKernelPython(notebook);

  statusBarItem.text = "$(sync~spin) Checking Env...";
  statusBarItem.show();

  try {
    const report = await runDoctorCheck({
      bundledDir,
      pythonExecutable: activePy,
      kernelPython: kernelPy,
      notebookPath: notebook?.uri.fsPath,
      workspacePath,
    });
    latestReport = report;
    updateStatusBar(report);
    updateDiagnostics(notebook, report);
    if (reportPanel) {
      reportPanel.webview.html = renderReportHtml(report);
    }
    await maybeNotify(context, notebook, report, interactive);
  } catch (err) {
    statusBarItem.text = "$(warning) Env Doctor Error";
    statusBarItem.tooltip = String(err);
    statusBarItem.show();
    if (interactive) {
      vscode.window.showErrorMessage(`Notebook Env Doctor failed: ${String(err)}`);
    }
  }
}

export function activate(context: vscode.ExtensionContext): void {
  bundledDir = resolveBundledDir(context.extensionPath);

  diagnosticCollection = vscode.languages.createDiagnosticCollection(
    "notebook-env-doctor"
  );
  statusBarItem = vscode.window.createStatusBarItem(
    vscode.StatusBarAlignment.Right,
    100
  );
  statusBarItem.command = "notebookDoctor.showDetails";

  context.subscriptions.push(diagnosticCollection, statusBarItem);

  context.subscriptions.push(
    vscode.commands.registerCommand("notebookDoctor.check", async () => {
      await runCheckForActiveContext(context, true);
    }),
    vscode.commands.registerCommand("notebookDoctor.showDetails", async () => {
      if (!latestReport) {
        await runCheckForActiveContext(context, false);
      }
      if (latestReport) {
        showOrUpdatePanel(context, latestReport);
      }
    }),
    vscode.commands.registerCommand("notebookDoctor.showDemo", async () => {
      const report = await runDoctorCheck({ bundledDir, demo: true });
      latestReport = report;
      updateStatusBar(report);
      showOrUpdatePanel(context, report);
    }),
    vscode.commands.registerCommand("notebookDoctor.runPrimaryFix", async () => {
      if (!latestReport) {
        await runCheckForActiveContext(context, false);
      }
      const fixCmd = latestReport?.issues.find((i) => i.fix_command)?.fix_command;
      if (!fixCmd) {
        vscode.window.showInformationMessage(
          "Notebook Env Doctor: No fix command needed right now."
        );
        return;
      }
      runCommandInTerminal(fixCmd);
    })
  );

  const autoCheck = () =>
    vscode.workspace
      .getConfiguration("notebookDoctor")
      .get<boolean>("autoCheckOnOpen", true);

  context.subscriptions.push(
    vscode.workspace.onDidOpenNotebookDocument(() => {
      if (autoCheck()) {
        void runCheckForActiveContext(context, false);
      }
    }),
    vscode.window.onDidChangeActiveNotebookEditor((editor) => {
      if (editor && autoCheck()) {
        void runCheckForActiveContext(context, false);
      }
    }),
    vscode.workspace.onDidChangeNotebookDocument((event) => {
      if (event.metadata && autoCheck()) {
        void runCheckForActiveContext(context, false);
      }
    })
  );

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
