import * as crypto from "crypto";
import { adaptCommandForShell } from "./shellCommand";
import { DiagnosticIssue, DiagnosticReport } from "./types";

export interface ReportNotice {
  kind: "info" | "warn";
  text: string;
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function renderIssueCard(
  issue: DiagnosticIssue,
  idx: number,
  shellPath?: string
): string {
  const badgeClass = issue.severity === "error" ? "badge-error" : "badge-warn";
  const badgeText = issue.severity === "error" ? "ERROR" : "WARNING";
  const displayFixCmd = issue.fix_command
    ? adaptCommandForShell(issue.fix_command, shellPath)
    : null;
  const displayAltCmd = issue.alternative_fix_command
    ? adaptCommandForShell(issue.alternative_fix_command, shellPath)
    : null;

  const fixBlock = displayFixCmd
    ? `
      <div class="fix-box">
        <div class="fix-label">Suggested fix command</div>
        <pre class="cmd">${escapeHtml(displayFixCmd)}</pre>
        <div class="btn-row">
          <button class="btn-primary" data-action="runFix" data-cmd="${escapeHtml(displayFixCmd)}">
            Run Fix in Terminal
          </button>
          <button class="btn-secondary" data-action="copyFix" data-cmd="${escapeHtml(displayFixCmd)}">
            Copy Command
          </button>
        </div>
        <div class="fix-note">Tip: Restart your notebook kernel after running a fix if cells were already running.</div>
      </div>`
    : "";

  const altBlock = displayAltCmd
    ? `
      <div class="alt-box">
        <span class="alt-label">Alternative:</span>
        <code>${escapeHtml(displayAltCmd)}</code>
        <button class="btn-link" data-action="copyFix" data-cmd="${escapeHtml(displayAltCmd)}">Copy</button>
      </div>`
    : "";

  const symptomBlock = issue.symptom
    ? `<p class="symptom"><strong>Typical error:</strong> ${escapeHtml(issue.symptom)}</p>`
    : "";

  return `
    <section class="card">
      <div class="card-header">
        <span class="badge ${badgeClass}">${badgeText}</span>
        <h3>${idx + 1}. ${escapeHtml(issue.title)}</h3>
      </div>
      <p class="explanation">${escapeHtml(issue.explanation)}</p>
      ${symptomBlock}
      ${fixBlock}
      ${altBlock}
    </section>
  `;
}

export function renderReportHtml(
  report: DiagnosticReport,
  shellPath?: string,
  notice?: ReportNotice
): string {
  const nonce = crypto.randomBytes(16).toString("hex");
  const statusClass =
    report.status === "ok"
      ? "status-ok"
      : report.status === "warning"
      ? "status-warn"
      : "status-error";
  const noticeBlock = notice
    ? `<div class="notice ${
        notice.kind === "warn" ? "notice-warn" : "notice-info"
      }">${escapeHtml(notice.text)}</div>`
    : "";

  const kernelInfo = report.kernel
    ? `<div class="meta-row"><strong>Selected Kernel:</strong> <code>${escapeHtml(
        report.kernel.executable
      )}</code> (Python ${escapeHtml(report.kernel.python_version)}, ${escapeHtml(
        report.kernel.env_name
      )})</div>`
    : `<div class="meta-row"><strong>Selected Kernel:</strong> <em>Not detected / using workspace Python</em></div>`;

  const bodyContent =
    report.issues.length === 0
      ? `<div class="healthy-box">
           <h2>Environment looks healthy</h2>
           <p>Your Python interpreter, Jupyter kernel, and checked packages are compatible.</p>
         </div>`
      : report.issues
          .map((issue, idx) => renderIssueCard(issue, idx, shellPath))
          .join("\n");

  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-${nonce}';" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>KernelDoc</title>
  <style>
    *, *::before, *::after {
      box-sizing: border-box;
    }
    html {
      width: 100%;
    }
    body {
      font-family: var(--vscode-font-family, system-ui, sans-serif);
      color: var(--vscode-foreground);
      background: var(--vscode-editor-background);
      width: 100%;
      max-width: 900px;
      margin: 0 auto;
      padding: 16px clamp(12px, 3vw, 24px);
      line-height: 1.5;
      overflow-x: hidden;
    }
    header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 12px;
      border-bottom: 1px solid var(--vscode-panel-border, #333);
      padding-bottom: 14px;
      margin-bottom: 18px;
    }
    h1 { margin: 0; font-size: 1.35rem; }
    .banner {
      display: flex;
      align-items: center;
      gap: 10px;
      padding: 11px 14px;
      border-radius: 6px;
      margin-bottom: 14px;
      font-weight: 500;
      font-size: 0.95rem;
      border: 1px solid transparent;
      min-width: 0;
      overflow-wrap: anywhere;
    }
    .banner::before {
      content: "";
      width: 8px;
      height: 8px;
      border-radius: 50%;
      flex-shrink: 0;
    }
    .status-ok {
      background: rgba(40, 167, 69, 0.1);
      border-color: rgba(40, 167, 69, 0.35);
    }
    .status-ok::before { background: #3fb950; }
    .status-warn {
      background: rgba(224, 168, 0, 0.1);
      border-color: rgba(224, 168, 0, 0.35);
    }
    .status-warn::before { background: #cca700; }
    .status-error {
      background: rgba(220, 53, 69, 0.1);
      border-color: rgba(220, 53, 69, 0.35);
    }
    .status-error::before { background: #f14c4c; }
    .meta {
      background: var(--vscode-sideBar-background, rgba(128,128,128,0.06));
      border: 1px solid var(--vscode-panel-border, rgba(128,128,128,0.22));
      padding: 11px 14px;
      border-radius: 6px;
      margin-bottom: 18px;
      font-size: 0.9rem;
      min-width: 0;
      overflow-wrap: anywhere;
    }
    .meta-row {
      margin: 4px 0;
      min-width: 0;
      overflow-wrap: anywhere;
    }
    .card {
      border: 1px solid var(--vscode-panel-border, rgba(128,128,128,0.25));
      border-radius: 8px;
      padding: 16px;
      margin-bottom: 14px;
      background: var(--vscode-editorWidget-background, rgba(128,128,128,0.05));
      min-width: 0;
      overflow-wrap: anywhere;
    }
    .card-header {
      display: flex;
      align-items: flex-start;
      gap: 10px;
      margin-bottom: 8px;
      min-width: 0;
    }
    .card-header h3 {
      margin: 0;
      font-size: 1.05rem;
      min-width: 0;
      overflow-wrap: anywhere;
    }
    .badge {
      font-size: 0.7rem;
      font-weight: 600;
      padding: 2px 7px;
      border-radius: 4px;
      letter-spacing: 0.04em;
      flex-shrink: 0;
      margin-top: 2px;
      border: 1px solid transparent;
    }
    .badge-error {
      background: rgba(241, 76, 76, 0.14);
      border-color: rgba(241, 76, 76, 0.4);
      color: var(--vscode-errorForeground, #f48771);
    }
    .badge-warn {
      background: rgba(204, 167, 0, 0.14);
      border-color: rgba(204, 167, 0, 0.4);
      color: var(--vscode-editorWarning-foreground, #cca700);
    }
    .explanation {
      margin: 6px 0 10px;
      min-width: 0;
      overflow-wrap: anywhere;
    }
    .symptom {
      margin: 4px 0 12px;
      opacity: 0.88;
      font-size: 0.92rem;
      min-width: 0;
      overflow-wrap: anywhere;
    }
    .fix-box {
      background: var(--vscode-textCodeBlock-background, rgba(0,0,0,0.2));
      border: 1px solid var(--vscode-panel-border, rgba(128,128,128,0.2));
      padding: 10px 12px;
      border-radius: 6px;
      margin-top: 8px;
      max-width: 100%;
      min-width: 0;
      overflow: hidden;
    }
    .fix-label { font-size: 0.82rem; opacity: 0.8; margin-bottom: 6px; }
    code {
      font-family: var(--vscode-editor-font-family, monospace);
      font-size: 0.9em;
      overflow-wrap: anywhere;
      word-break: break-word;
    }
    pre.cmd {
      margin: 0 0 10px;
      white-space: pre-wrap;
      overflow-wrap: anywhere;
      word-break: break-word;
      font-family: var(--vscode-editor-font-family, monospace);
      font-size: 0.88rem;
    }
    .btn-row { display: flex; gap: 8px; flex-wrap: wrap; }
    button {
      cursor: pointer;
      border: none;
      border-radius: 4px;
      padding: 6px 12px;
      font-size: 0.85rem;
      font-weight: 600;
      white-space: nowrap;
      max-width: 100%;
    }
    .btn-primary {
      background: var(--vscode-button-background, #0e639c);
      color: var(--vscode-button-foreground, #fff);
    }
    .btn-secondary {
      background: var(--vscode-button-secondaryBackground, #3a3d41);
      color: var(--vscode-button-secondaryForeground, #fff);
    }
    .btn-link {
      background: transparent;
      color: var(--vscode-textLink-foreground, #3794ff);
      padding: 2px 6px;
      text-decoration: underline;
    }
    .alt-box {
      display: flex;
      align-items: baseline;
      flex-wrap: wrap;
      gap: 6px;
      margin-top: 10px;
      font-size: 0.88rem;
      min-width: 0;
      overflow-wrap: anywhere;
    }
    .healthy-box {
      padding: 18px;
      border-radius: 8px;
      border: 1px solid rgba(40, 167, 69, 0.4);
      background: rgba(40, 167, 69, 0.08);
      min-width: 0;
      overflow-wrap: anywhere;
    }
    .fix-note {
      margin-top: 8px;
      font-size: 0.8rem;
      opacity: 0.82;
      min-width: 0;
      overflow-wrap: anywhere;
    }
    .notice {
      padding: 10px 14px;
      border-radius: 6px;
      margin-bottom: 14px;
      font-size: 0.88rem;
      border: 1px solid transparent;
      min-width: 0;
      overflow-wrap: anywhere;
    }
    .notice-info {
      background: rgba(55, 148, 255, 0.1);
      border-color: rgba(55, 148, 255, 0.32);
    }
    .notice-warn {
      background: rgba(204, 167, 0, 0.1);
      border-color: rgba(204, 167, 0, 0.35);
    }
  </style>
</head>
<body>
  <header>
    <h1>KernelDoc</h1>
    <button class="btn-secondary" data-action="recheck">Re-run Check</button>
  </header>
  <div class="banner ${statusClass}">${escapeHtml(report.summary)}</div>
  ${noticeBlock}
  <div class="meta">
    <div class="meta-row"><strong>Project Python:</strong> <code>${escapeHtml(
      report.python.executable
    )}</code> (Python ${escapeHtml(report.python.python_version)}, ${escapeHtml(
    report.python.env_manager
  )}: ${escapeHtml(report.python.env_name)})</div>
    ${kernelInfo}
  </div>
  ${bodyContent}
  <script nonce="${nonce}">
    const vscode = acquireVsCodeApi();
    document.addEventListener("click", (event) => {
      const target = event.target.closest("button[data-action]");
      if (!target) return;
      const action = target.getAttribute("data-action");
      const command = target.getAttribute("data-cmd") || "";
      vscode.postMessage({ action, command });
    });
  </script>
</body>
</html>`;
}
