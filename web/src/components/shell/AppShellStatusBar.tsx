/**
 * 主壳层底部状态栏：当前任务/状态文案与任务进度条。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import type { JobSnapshot } from "../../stores/useShellStore";

interface AppShellStatusBarProps {
  activeJob: JobSnapshot | null;
  statusText: string;
}

export const AppShellStatusBar: React.FC<AppShellStatusBarProps> = ({ activeJob, statusText }) => {
  const { t } = useTranslation();
  const statusLabel = activeJob
    ? t("common.shell.jobStatus", {
        title: activeJob.title,
        status: activeJob.message || activeJob.status,
      })
    : statusText || t("store.statusReady");
  return (
  <footer
    style={{
      height: "max(24px, calc(var(--fs-sm) + 13px))",
      fontSize: "var(--fs-sm)",
      borderTopColor: "color-mix(in srgb, var(--header-border) 65%, transparent)",
    }}
    className="shrink-0 flex items-center justify-between px-2.5 bg-[var(--bg-surface)] border-t text-[var(--text-secondary)]"
  >
    <div className="flex items-center gap-1.5 min-w-0">
      <span className="inline-block w-[5px] h-[5px] bg-[var(--primary)] shrink-0" />
      <span className="truncate" title={statusLabel}>
        {statusLabel}
      </span>
    </div>
    {activeJob && (
      <div className="relative w-[160px] h-[16px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] overflow-hidden shrink-0 ml-2">
        {activeJob.total > 0 ? (
          <div
            className="h-full bg-[var(--primary)] transition-all duration-150"
            style={{
              width: `${Math.max(0, Math.min(100, Math.round((activeJob.current / activeJob.total) * 100)))}%`,
            }}
          />
        ) : (
          <div className="h-full w-[35%] bg-[var(--primary)] rhine-indeterminate" />
        )}
      </div>
    )}
  </footer>
  );
};
