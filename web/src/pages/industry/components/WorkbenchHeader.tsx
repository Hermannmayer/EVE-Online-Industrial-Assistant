/** 决策工作台顶栏：计划标题、排线/蓝图胶囊、手动拆解标记、状态动作、问 AI 与关闭。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge, RhineButton } from "../../../components/ui/RhineControls";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { fmtShortDur } from "../InlinePlanControls";
import type { DecisionTreeResponse, ExpandedInline, WorkbenchPlanSummary } from "../types";

export interface WorkbenchHeaderProps {
  plan: WorkbenchPlanSummary;
  data: DecisionTreeResponse | null;
  isChild: boolean;
  expandedInline: ExpandedInline | null;
  onToggleInline: (planId: number, kind: "schedule" | "bp") => void;
  onStart: () => void;
  onRevert: () => void;
  onComplete: () => void;
  onAskAi: () => void;
  onClose: () => void;
}

export const WorkbenchHeader: React.FC<WorkbenchHeaderProps> = ({
  plan,
  data,
  isChild,
  expandedInline,
  onToggleInline,
  onStart,
  onRevert,
  onComplete,
  onAskAi,
  onClose,
}) => {
  const { t } = useTranslation();
  const planTitle =
    plan.product_name || plan.bp_name || t("industry.workbench.planLabel", { id: plan.id });
  return (
    <div className="px-3 py-2 border-b border-[var(--border)] bg-[var(--bg-dark)] flex flex-wrap items-center justify-between gap-2">
      <div className="flex items-center gap-2 min-w-0 flex-1 basis-[180px]">
        <ItemIcon typeId={plan.product_type_id ?? 0} size={22} />
        <div className="min-w-0">
          <div className="text-[12px] font-medium truncate text-[var(--text-primary)]" title={planTitle}>
            {planTitle}
          </div>
          <div className="flex items-center gap-1.5 text-[10px] text-[var(--text-secondary)] flex-wrap">
            <span>#{plan.id}</span>
            <button
              type="button"
              onClick={() => onToggleInline(plan.id, "schedule")}
              className="px-1.5 py-px rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-primary)] hover:border-[var(--primary)] cursor-pointer tabular-nums"
              title={t("industry.workbench.scheduleCapsuleTip")}
            >
              {t("industry.common.linesRuns", { lines: plan.parallels ?? 1, runs: plan.runs ?? 1 })}
              {data?.root_calculated_time ? ` · ${fmtShortDur(data.root_calculated_time)}` : ""} ▾
            </button>
            <button
              type="button"
              onClick={() => onToggleInline(plan.id, "bp")}
              className={`px-1.5 py-px rounded-[2px] border cursor-pointer tabular-nums ${
                data?.root_bp_ready
                  ? "border-[var(--accent-green)]/50 bg-[var(--accent-green)]/10 text-[var(--accent-green)]"
                  : "border-[var(--accent-red)]/50 bg-[var(--accent-red)]/10 text-[var(--accent-red)]"
              }`}
              title={t("industry.workbench.bpCapsuleTip")}
            >
              {data?.root_bp_ready
                ? `✓ ${data.root_bound_count ?? 0}/${data.root_need_count ?? (plan.parallels ?? 1)}`
                : (data?.root_bound_count ?? 0) >= (data?.root_need_count ?? (plan.parallels ?? 1)) &&
                  (data?.root_missing_runs ?? 0) > 0
                ? t("industry.workbench.missingRuns", { count: data?.root_missing_runs })
                : t("industry.workbench.missingBlueprints", {
                    count: Math.max(
                      1,
                      (data?.root_need_count ?? (plan.parallels ?? 1)) - (data?.root_bound_count ?? 0)
                    ),
                  })}{" "}
              ▾
            </button>
            {isChild && <RhineBadge tone="yellow">{t("industry.workbench.childBadge")}</RhineBadge>}
            {!isChild && data?.is_manual_decision && (
              <span
                className="px-1 py-px rounded-[2px] bg-amber-500/15 text-amber-500 border border-amber-500/40"
                title={t("industry.workbench.manualTip")}
              >
                {t("industry.workbench.manualBadge")}
              </span>
            )}
          </div>
        </div>
      </div>
      <div className="flex flex-wrap items-center justify-end gap-1 shrink-0 ml-auto">
        {(() => {
          const st = (plan.status || "pending").toLowerCase();
          if (st === "pending") {
            return (
              <RhineButton
                size="compact"
                variant="primary"
                onClick={onStart}
                title={t("industry.workbench.start")}
              >
                {t("industry.workbench.start")}
              </RhineButton>
            );
          }
          if (st === "in_progress" || st === "running") {
            return (
              <>
                <RhineButton size="compact" onClick={onComplete} title={t("industry.workbench.complete")}>
                  {t("industry.workbench.complete")}
                </RhineButton>
                <RhineButton size="compact" onClick={onRevert} title={t("industry.workbench.revert")}>
                  {t("industry.workbench.revert")}
                </RhineButton>
              </>
            );
          }
          if (st === "ready" || st === "completing") {
            return (
              <RhineButton
                size="compact"
                variant="primary"
                onClick={onComplete}
                title={t("industry.workbench.deliver")}
              >
                {t("industry.workbench.deliver")}
              </RhineButton>
            );
          }
          return null;
        })()}
        <RhineButton
          size="compact"
          onClick={onAskAi}
          title={t("industry.workbench.askAi")}
        >
          {t("industry.workbench.askAi")}
        </RhineButton>
        <button
          type="button"
          onClick={onClose}
          className="w-6 h-6 flex items-center justify-center rounded-[2px] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
          title={t("industry.workbench.closeTip")}
        >
          ✕
        </button>
      </div>
    </div>
  );
};
