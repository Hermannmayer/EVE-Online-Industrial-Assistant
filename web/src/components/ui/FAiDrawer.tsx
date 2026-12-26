/**
 * 底部可折叠 AI 盘点抽屉组件（FAiDrawer）：收起 40px 摘要行，展开多列指标卡网格。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton } from "./RhineControls";

export interface FAiDrawerMetric {
  label: string;
  value: string;
  sub?: string;
  tone?: "default" | "warn" | "good" | "bad" | "cyan";
}

export interface FAiDrawerProps {
  title?: string;
  summary: string;
  expanded: boolean;
  busy?: boolean;
  collapsedHeight?: number;
  expandedHeight?: number;
  metrics?: FAiDrawerMetric[];
  onToggle: () => void;
  onRefresh: () => void;
  extra?: React.ReactNode;
  children?: React.ReactNode;
  className?: string;
}

function metricColor(tone: FAiDrawerMetric["tone"]): string {
  switch (tone) {
    case "warn":
      return "text-[var(--accent-yellow)]";
    case "good":
      return "text-[var(--accent-green)]";
    case "bad":
      return "text-[var(--accent-red)]";
    case "cyan":
      return "text-[var(--accent-cyan)]";
    default:
      return "text-[var(--text-bright)]";
  }
}

export const FAiDrawer: React.FC<FAiDrawerProps> = ({
  title = "",
  summary,
  expanded,
  busy = false,
  collapsedHeight = 40,
  expandedHeight = 168,
  metrics,
  onToggle,
  onRefresh,
  extra,
  children,
  className = "",
}) => {
  const { t } = useTranslation();
  const accentHeight = 2;
  const headerHeight = Math.max(0, collapsedHeight - accentHeight);
  const targetHeight = expanded ? expandedHeight : collapsedHeight;

  return (
    <div
      style={{ height: targetHeight }}
      className={`shrink-0 flex flex-col bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] overflow-hidden transition-[height] duration-150 ease-out ${className}`}
    >
      <div
        aria-hidden="true"
        style={{ height: accentHeight }}
        className="w-full shrink-0 bg-[var(--accent-purple)]"
      />

      <div
        style={{ height: headerHeight }}
        className="relative shrink-0 flex items-center gap-2 px-2.5"
      >
        {title && (
          <span
            style={{ fontSize: "var(--fs-sm)" }}
            className="shrink-0 inline-flex items-center px-2 py-0.5 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--accent-purple)] text-[var(--text-primary)] font-medium leading-none"
          >
            {title}
          </span>
        )}

        <div
          title={summary}
          style={{ fontSize: "var(--fs-base)" }}
          className="flex-1 min-w-0 truncate text-[var(--text-secondary)]"
        >
          {summary}
        </div>

        {extra}

        <RhineButton
          size="compact"
          disabled={busy}
          title={t("common.faiDrawer.recalcTitle")}
          onClick={onRefresh}
        >
          {busy ? t("common.faiDrawer.recalculating") : t("shell.refresh")}
        </RhineButton>

        <RhineButton
          size="compact"
          title={expanded ? t("common.faiDrawer.collapseTitle") : t("common.faiDrawer.expandTitle")}
          onClick={onToggle}
        >
          {expanded ? t("common.faiDrawer.collapse") : t("common.faiDrawer.expand")}
        </RhineButton>

        {busy && (
          <div
            aria-hidden="true"
            className="pointer-events-none absolute left-0 right-0 bottom-0 h-[2px] overflow-hidden bg-[var(--border)]/40"
          >
            <div className="h-full w-1/3 bg-[var(--primary)] animate-pulse" />
          </div>
        )}
      </div>

      {expanded && (
        <div className="flex-1 min-h-0 overflow-auto border-t border-[var(--border)]/70 px-3 py-2.5">
          {children ? (
            children
          ) : (
            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-2.5">
              {(metrics || []).map((m, idx) => (
                <div
                  key={`${m.label}-${idx}`}
                  className="px-2.5 py-2 rounded-[2px] bg-[var(--bg-surface-light)]/75 border border-[var(--border)]/80 flex flex-col gap-0.5 min-w-0"
                >
                  <span
                    style={{ fontSize: "var(--fs-xs)" }}
                    className="text-[var(--text-secondary)] truncate"
                  >
                    {m.label}
                  </span>
                  <span
                    style={{ fontSize: "var(--fs-md)" }}
                    className={`font-semibold tabular-nums truncate ${metricColor(m.tone)}`}
                  >
                    {m.value}
                  </span>
                  {m.sub && (
                    <span
                      style={{ fontSize: "var(--fs-xs)" }}
                      className="text-[var(--text-secondary)]/85 truncate"
                    >
                      {m.sub}
                    </span>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
