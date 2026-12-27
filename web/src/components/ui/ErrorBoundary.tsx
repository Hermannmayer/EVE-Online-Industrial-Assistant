/**
 * 全局错误边界：捕获子树渲染异常并展示可重新加载的降级界面。
 */

import React from "react";
import i18n from "../../i18n";

interface ErrorBoundaryProps {
  children: React.ReactNode;
}

interface ErrorBoundaryState {
  error: Error | null;
}

export class ErrorBoundary extends React.Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo): void {
    console.error("[ErrorBoundary]", error, info.componentStack);
  }

  private handleReload = (): void => {
    window.location.reload();
  };

  render(): React.ReactNode {
    const { error } = this.state;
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
        <button
          type="button"
          onClick={this.handleReload}
          className="h-8 px-4 rounded-[2px] border border-[var(--primary)] bg-[var(--primary)] text-white cursor-pointer hover:opacity-90"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          {i18n.t("errorBoundary.reload")}
        </button>
      </div>
    );
  }
}

export default ErrorBoundary;
