/**
 * Detect whether a shell identifier or executable path refers to PowerShell.
 */
export function isPowerShellShell(shell?: string): boolean {
  if (!shell) {
    return false;
  }
  const normalized = shell.trim().toLowerCase();
  return (
    normalized === "pwsh" ||
    normalized === "powershell" ||
    /(?:^|[\\/])(?:pwsh|powershell)(?:\.exe)?$/.test(normalized)
  );
}

/**
 * Adapt a generated CLI command for the target terminal shell.
 *
 * In PowerShell, a command beginning with a quoted executable path
 * (`"C:\...\python.exe" -m ...`) is parsed as a string literal unless
 * prefixed with the call operator (`& `). Conversely, non-PowerShell shells
 * like cmd.exe or bash reject a leading `& `.
 */
export function adaptCommandForShell(command: string, shell?: string): string {
  const trimmed = command.trim();
  if (!trimmed) {
    return command;
  }

  const hasLeadingCallOp = /^&\s+(["'])/.test(trimmed);
  const startsWithQuotedToken = /^(["'])(?:\\.|(?!\1).)+\1(?:\s|$)/.test(trimmed);

  if (isPowerShellShell(shell)) {
    if (hasLeadingCallOp) {
      return trimmed;
    }
    if (startsWithQuotedToken) {
      return `& ${trimmed}`;
    }
    return trimmed;
  }

  if (hasLeadingCallOp) {
    return trimmed.replace(/^&\s+/, "");
  }
  return trimmed;
}
