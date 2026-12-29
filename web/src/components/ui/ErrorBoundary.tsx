/**
 * 全局错误边界：捕获子树渲染异常，提供重载、一键复制脱敏诊断包与反馈入口。
 */

import React from "react";
import pkg from "../../../package.json";
import i18n from "../../i18n";
import { copyToClipboard, isDesktopEnv, openExternalUrl } from "../../lib/desktop";

const ISSUE_REPORT_URL =
  "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/issues/new";

/** Redact local absolute paths and credential strings from diagnostic text. */
export function sanitizeDiagnosticText(raw: string): string {
  return raw
    .replace(/[A-Za-z]:\\Users\\[^\\\s)]+/g, "[REDACTED_PATH]")
    .replace(/\/(?:Users|home)\/[^/\s)]+/g, "[REDACTED_PATH]")
    .replace(/(token|authorization|bearer)[=:\s]+[^\s&"']+/gi, "$1=[REDACTED]");
}

/** Build a sanitized plain-text diagnostic summary (top 15 lines of componentStack). */
export function buildErrorDiagnosticReport(params: {
  error: Error;
  componentStack: string;
  version?: string;
  route?: string;
  isDesktop?: boolean;
}): string {
  const version = params.version ?? pkg.version;
  const envLabel = params.isDesktop ?? isDesktopEnv() ? "Desktop" : "Web";
  const route =
    params.route ??
    (typeof window !== "undefined"
      ? window.location.hash || window.location.pathname || "/"
      : "/");
  const stackLines = (params.componentStack || "")
    .split(/\r?\n/)
    .map((line) => line.trimEnd())
    .filter(Boolean)
    .slice(0, 15);

  const lines = [
    `App Version: ${version}`,
    `Environment: ${envLabel}`,
    `Route: ${sanitizeDiagnosticText(route)}`,
    `Error: ${params.error.name}: ${sanitizeDiagnosticText(params.error.message || "")}`,
  ];
  if (stackLines.length > 0) {
    lines.push("Component Stack (top 15 lines):");
    for (const line of stackLines) {
      lines.push(`  ${sanitizeDiagnosticText(line)}`);
    }
  }
  return lines.join("\n");
}

interface ErrorBoundaryProps {
  children: React.ReactNode;
}

interface ErrorBoundaryState {
  error: Error | null;
  componentStack: string;
  copied: boolean;
}

export class ErrorBoundary extends React.Component<ErrorBoundaryProps, ErrorBoundaryState> {
  private copyTimer: number | null = null;

  state: ErrorBoundaryState = { error: null, componentStack: "", copied: false };

  static getDerivedStateFromError(error: Error): Partial<ErrorBoundaryState> {
    return { error, copied: false };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo): void {
    console.error("[ErrorBoundary]", error, info.componentStack);
    this.setState({ componentStack: info.componentStack ?? "" });
  }

  componentWillUnmount(): void {
    if (this.copyTimer !== null) {
      window.clearTimeout(this.copyTimer);
      this.copyTimer = null;
    }
  }

  private handleReload = (): void => {
    window.location.reload();
  };

  private handleCopyDiagnostics = async (): Promise<void> => {
    if (!this.state.error) return;
    const report = buildErrorDiagnosticReport({
      error: this.state.error,
      componentStack: this.state.componentStack,
    });
    const ok = await copyToClipboard(report);
    if (!ok) return;
    this.setState({ copied: true });
    if (this.copyTimer !== null) {
      window.clearTimeout(this.copyTimer);
    }
    this.copyTimer = window.setTimeout(() => {
      this.setState({ copied: false });
      this.copyTimer = null;
    }, 2000);
  };

  private handleReportIssue = (): void => {
    void openExternalUrl(ISSUE_REPORT_URL);
  };

  render(): React.ReactNode {
    const { error, copied } = this.state;
    if (!error) return this.props.children;
    return (
      <div
        role="alert"
        className="w-full h-full min-h-[240px] flex flex-col items-center justify-center gap-3 p-6 bg-[var(--bg-dark)] text-[var(--text-primary)]"
      >
        <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-lg)" }}>
          {i18n.t("errorBoundary.title")}
        </div>
        <div className="max-w-[520px] text-center text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
          {i18n.t("errorBoundary.message")}
        </div>
        {error.message && (
          <div
            className="max-w-[520px] break-all text-center text-[var(--text-secondary)]"
            style={{ fontSize: "var(--fs-xs)" }}
          >
            {error.message}
          </div>
        )}
        <div className="flex flex-wrap items-center justify-center gap-2">
          <button
            type="button"
            onClick={this.handleReload}
            className="h-8 px-4 rounded-[2px] border border-[var(--primary)] bg-[var(--primary)] text-white cursor-pointer hover:opacity-90"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            {i18n.t("errorBoundary.reload")}
          </button>
          <button
            type="button"
            onClick={this.handleCopyDiagnostics}
            className="h-8 px-3 rounded-[2px] border border-[var(--border)] bg-[var(--bg-panel)] text-[var(--text-primary)] cursor-pointer hover:opacity-90"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            {copied ? i18n.t("errorBoundary.copied") : i18n.t("errorBoundary.copyDiagnostics")}
          </button>
          <button
            type="button"
            onClick={this.handleReportIssue}
            className="h-8 px-3 rounded-[2px] border border-[var(--border)] bg-transparent text-[var(--text-secondary)] cursor-pointer hover:text-[var(--text-primary)]"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            {i18n.t("errorBoundary.reportIssue")}
          </button>
        </div>
      </div>
    );
  }
}

export default ErrorBoundary;
