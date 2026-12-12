import * as crypto from "crypto";
import { DiagnosticIssue, DiagnosticReport } from "./types";

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function renderIssueCard(issue: DiagnosticIssue, idx: number): string {
  const badgeClass = issue.severity === "error" ? "badge-error" : "badge-warn";
  const badgeText = issue.severity === "error" ? "ERROR" : "WARNING";

  const fixBlock = issue.fix_command
    ? `
      <div class="fix-box">
        <div class="fix-label">Suggested fix command</div>
        <pre class="cmd">${escapeHtml(issue.fix_command)}</pre>
        <div class="btn-row">
          <button class="btn-primary" data-action="runFix" data-cmd="${escapeHtml(issue.fix_command)}">
            Run Fix in Terminal
          </button>
          <button class="btn-secondary" data-action="copyFix" data-cmd="${escapeHtml(issue.fix_command)}">
            Copy Command
          </button>
        </div>
      </div>`
    : "";

  const altBlock = issue.alternative_fix_command
    ? `
      <div class="alt-box">
        <span class="alt-label">Alternative:</span>
        <code>${escapeHtml(issue.alternative_fix_command)}</code>
        <button class="btn-link" data-action="copyFix" data-cmd="${escapeHtml(issue.alternative_fix_command)}">Copy</button>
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

export function renderReportHtml(report: DiagnosticReport): string {
  const nonce = crypto.randomBytes(16).toString("hex");
  const statusClass =
    report.status === "ok"
      ? "status-ok"
      : report.status === "warning"
      ? "status-warn"
      : "status-error";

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
      : report.issues.map((issue, idx) => renderIssueCard(issue, idx)).join("\n");

  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-${nonce}';" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Notebook Env Doctor</title>
  <style>
    body {
      font-family: var(--vscode-font-family, system-ui, sans-serif);
      color: var(--vscode-foreground);
      background: var(--vscode-editor-background);
      padding: 20px 24px;
      line-height: 1.5;
      max-width: 900px;
      margin: 0 auto;
    }
    header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      border-bottom: 1px solid var(--vscode-panel-border, #333);
      padding-bottom: 14px;
      margin-bottom: 18px;
    }
    h1 { margin: 0; font-size: 1.35rem; }
    .banner {
      padding: 12px 16px;
      border-radius: 6px;
      margin-bottom: 16px;
      font-weight: 600;
    }
    .status-ok { background: rgba(40, 167, 69, 0.16); border-left: 4px solid #28a745; }
    .status-warn { background: rgba(255, 193, 7, 0.16); border-left: 4px solid #e0a800; }
    .status-error { background: rgba(220, 53, 69, 0.16); border-left: 4px solid #dc3545; }
    .meta {
      background: var(--vscode-sideBar-background, rgba(128,128,128,0.08));
      padding: 12px 14px;
      border-radius: 6px;
      margin-bottom: 20px;
      font-size: 0.92rem;
    }
    .meta-row { margin: 4px 0; word-break: break-all; }
    .card {
      border: 1px solid var(--vscode-panel-border, rgba(128,128,128,0.25));
      border-radius: 8px;
      padding: 16px;
      margin-bottom: 14px;
      background: var(--vscode-editorWidget-background, rgba(128,128,128,0.05));
    }
    .card-header { display: flex; align-items: center; gap: 10px; margin-bottom: 8px; }
    .card-header h3 { margin: 0; font-size: 1.05rem; }
    .badge {
      font-size: 0.72rem;
      font-weight: 700;
      padding: 2px 8px;
      border-radius: 4px;
      letter-spacing: 0.04em;
    }
    .badge-error { background: #dc3545; color: #fff; }
    .badge-warn { background: #e0a800; color: #111; }
    .explanation { margin: 6px 0 10px; }
    .symptom { margin: 4px 0 12px; opacity: 0.88; font-size: 0.92rem; }
    .fix-box {
      background: var(--vscode-textCodeBlock-background, rgba(0,0,0,0.2));
      padding: 10px 12px;
      border-radius: 6px;
      margin-top: 8px;
    }
    .fix-label { font-size: 0.82rem; opacity: 0.8; margin-bottom: 6px; }
    pre.cmd {
      margin: 0 0 10px;
      white-space: pre-wrap;
      word-break: break-all;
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
    .alt-box { margin-top: 10px; font-size: 0.88rem; }
    .healthy-box {
      padding: 18px;
      border-radius: 8px;
      border: 1px solid rgba(40, 167, 69, 0.4);
      background: rgba(40, 167, 69, 0.08);
    }
  </style>
</head>
<body>
  <header>
    <h1>Notebook Env Doctor</h1>
    <button class="btn-secondary" data-action="recheck">Re-run Check</button>
  </header>
  <div class="banner ${statusClass}">${escapeHtml(report.summary)}</div>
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
