/**
 * 主壳层底部状态栏：当前任务/状态文案与任务进度条。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { openExternalUrl } from "../../lib/desktop";
import { PROJECT_AUTHOR, PROJECT_URLS } from "../../lib/projectMeta";
import { markStarred } from "../../lib/starNudge";
import { RhineIcon } from "../ui/RhineIcon";
import type { JobSnapshot } from "../../stores/useShellStore";

interface AppShellStatusBarProps {
  activeJob: JobSnapshot | null;
  statusText: string;
  appVersion?: string;
  onOpenAbout?: () => void;
}

export const AppShellStatusBar: React.FC<AppShellStatusBarProps> = ({
  activeJob,
  statusText,
  appVersion,
  onOpenAbout,
}) => {
  const { t } = useTranslation();
  const statusLabel = activeJob
    ? t("common.shell.jobStatus", {
        title: activeJob.title,
        status: activeJob.message || activeJob.status,
      })
    : statusText || t("store.statusReady");
  const creditText = appVersion
    ? `v${appVersion} · ${PROJECT_AUTHOR}`
    : PROJECT_AUTHOR;
  const handleStarClick = () => {
    markStarred();
    void openExternalUrl(PROJECT_URLS.repo);
  };
  return (
  <footer
    style={{
      height: "max(24px, calc(var(--fs-sm) + 13px))",
      fontSize: "var(--fs-sm)",
      borderTopColor: "color-mix(in srgb, var(--header-border) 65%, transparent)",
    }}
    className="shrink-0 flex items-center justify-between gap-2 px-2.5 bg-[var(--bg-surface)] border-t text-[var(--text-secondary)]"
  >
    <div className="flex items-center gap-1.5 min-w-0">
      <span className="inline-block w-[5px] h-[5px] bg-[var(--primary)] shrink-0" />
      <span className="truncate" title={statusLabel}>
        {statusLabel}
      </span>
    </div>
    <div className="flex items-center gap-2 shrink-0">
      {activeJob && (
        <div className="relative w-[160px] h-[16px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] overflow-hidden shrink-0">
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
      <button
        type="button"
        data-testid="statusbar-about-btn"
        title={t("common.shell.statusBar.aboutTooltip")}
        onClick={onOpenAbout}
        className="text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer transition-colors tabular-nums whitespace-nowrap bg-transparent border-0 p-0"
        style={{ fontSize: "var(--fs-xs)" }}
      >
        {creditText}
      </button>
      <button
        type="button"
        data-testid="statusbar-github-star"
        title={t("common.shell.statusBar.starTooltip")}
        onClick={handleStarClick}
        className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[2px] border border-[var(--border)]/80 bg-[var(--bg-surface-light)]/70 hover:border-[var(--primary)] hover:text-[var(--primary)] text-[var(--text-secondary)] cursor-pointer transition-colors whitespace-nowrap"
        style={{ fontSize: "var(--fs-xs)" }}
      >
        <RhineIcon name="star" size={11} />
        <span>{t("common.shell.statusBar.githubBadge")}</span>
      </button>
    </div>
  </footer>
  );
};
