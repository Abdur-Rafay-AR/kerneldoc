export type IssueSeverity = "error" | "warning";

export type ReportStatus = "ok" | "warning" | "error";

export interface DiagnosticIssue {
  id: string;
  severity: IssueSeverity;
  category: string;
  title: string;
  explanation: string;
  symptom: string;
  fix_command?: string | null;
  alternative_fix_command?: string | null;
  packages_involved: string[];
  reference?: string | null;
}

export interface PythonSummary {
  executable: string;
  python_version: string;
  env_manager: string;
  env_name: string;
  in_virtualenv: boolean;
  package_count: number;
}

export interface KernelSummary {
  executable: string;
  python_version: string;
  env_manager: string;
  env_name: string;
  spec_name?: string | null;
}

export interface DiagnosticReport {
  status: ReportStatus;
  summary: string;
  python: PythonSummary;
  kernel: KernelSummary | null;
  workspace_envs: string[];
  issues: DiagnosticIssue[];
  error?: string;
}

export interface CheckOptions {
  bundledDir: string;
  pythonExecutable?: string;
  kernelPython?: string;
  kernelName?: string;
  kernelDisplayName?: string;
  notebookPath?: string;
  workspacePath?: string;
  demo?: boolean;
}
