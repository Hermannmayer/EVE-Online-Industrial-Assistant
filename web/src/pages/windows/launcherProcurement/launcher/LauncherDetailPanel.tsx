/**
 * LauncherWindow 的 L4 详情区：选中产线的校验信息、反馈与操作按钮。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton } from "../../../../components/ui/RhineControls";
import type { LauncherPlanRow } from "../types";

export interface LauncherDetailPanelProps {
  selectedPlan: LauncherPlanRow | null;
  defaultMatHangarId?: number | null;
  feedback: string;
  onPartialStart: (plan: LauncherPlanRow) => void;
  onRevert: (plan: LauncherPlanRow) => void;
  onComplete: (plan: LauncherPlanRow) => void;
  onStart: (plan: LauncherPlanRow) => void;
}

export const LauncherDetailPanel: React.FC<LauncherDetailPanelProps> = ({
  selectedPlan,
  defaultMatHangarId,
  feedback,
  onPartialStart,
  onRevert,
  onComplete,
  onStart,
}) => {
  const { t } = useTranslation();
  const matHangarId = selectedPlan?.mat_hangar_id_effective ?? defaultMatHangarId ?? null;
  return (
    <div className="shrink-0 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] p-2 space-y-1.5 text-[12px]">
      {!selectedPlan ? (
        <div className="text-[var(--text-secondary)] truncate">
          {t("windows.launcher.detail.empty")}
        </div>
      ) : (
        <>
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0 space-y-0.5">
              <div className="font-medium text-[var(--text-bright)] truncate">
                #{selectedPlan.id} {selectedPlan.product_name ?? selectedPlan.bp_name} ·{" "}
                {selectedPlan.parallels ?? 1}×{selectedPlan.runs ?? 1} · ME{selectedPlan.me_level ?? selectedPlan.me ?? 0}/TE
                {selectedPlan.te_level ?? selectedPlan.te ?? 0}
              </div>
              <div className="text-[11px] text-[var(--text-secondary)] flex flex-wrap gap-x-3 gap-y-0.5">
                <span>
                  {matHangarId !== null && matHangarId !== undefined
                    ? t("windows.launcher.detail.materialHangar", { id: matHangarId })
                    : t("windows.launcher.detail.materialHangarUnset")}
                </span>
                <span>
                  {t("windows.launcher.detail.blueprint")}
                  <b className={selectedPlan.bp_short ? "text-[var(--accent-red)]" : "text-[var(--accent-green)]"}>
                    {selectedPlan.bp_short ||
                      (selectedPlan.blueprint_ready === false
                        ? t("windows.launcher.detail.notReady")
                        : t("windows.launcher.detail.ready"))}
                  </b>
                </span>
                <span>
                  {t("windows.launcher.detail.materialShort")}
                  <b
                    className={
                      Number(selectedPlan.shortfall_count || 0) > 0
                        ? "text-[var(--accent-yellow)]"
                        : "text-[var(--accent-green)]"
                    }
                  >
                    {t("windows.launcher.detail.shortTypes", { count: selectedPlan.shortfall_count ?? 0 })}
                  </b>
                </span>
                {selectedPlan.block_reason && (
                  <span className="text-[var(--accent-red)]">
                    {t("windows.launcher.detail.check")}
                    {selectedPlan.block_reason}
                  </span>
                )}
              </div>
            </div>
            <div className="flex items-center gap-1.5 shrink-0">
              {(selectedPlan.status || "").toLowerCase() === "pending" && (selectedPlan.parallels ?? 1) > 1 && (
                <RhineButton size="compact" onClick={() => onPartialStart(selectedPlan)}>
                  {t("windows.launcher.detail.partialStart")}
                </RhineButton>
              )}
              {(selectedPlan.status === "in_progress" || selectedPlan.status === "running") && (
                <RhineButton size="compact" onClick={() => onRevert(selectedPlan)}>
                  {t("windows.launcher.detail.revert")}
                </RhineButton>
              )}
              {selectedPlan.action_kind === "complete" && (
                <RhineButton size="compact" variant="primary" onClick={() => onComplete(selectedPlan)}>
                  {t("windows.launcher.detail.complete")}
                </RhineButton>
              )}
              {selectedPlan.action_kind === "start" && (
                <RhineButton size="compact" variant="primary" onClick={() => onStart(selectedPlan)}>
                  {selectedPlan.action_text || t("windows.launcher.planList.start")}
                </RhineButton>
              )}
            </div>
          </div>
          {feedback && <div className="text-[11px] text-[var(--text-secondary)] truncate">{feedback}</div>}
        </>
      )}
    </div>
  );
};
