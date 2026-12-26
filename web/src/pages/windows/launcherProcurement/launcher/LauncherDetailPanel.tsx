/**
 * LauncherWindow 的 L4 详情区：选中产线的校验信息、反馈与操作按钮。
 */

import React from "react";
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
  return (
    <div className="shrink-0 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] p-2 space-y-1.5 text-[12px]">
      {!selectedPlan ? (
        <div className="text-[var(--text-secondary)] truncate">
          点击任意产线查看详情与开工校验（自动复制蓝图/产品名）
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
                <span>原料机库 #{selectedPlan.mat_hangar_id_effective ?? defaultMatHangarId ?? "未设"}</span>
                <span>
                  蓝图：
                  <b className={selectedPlan.bp_short ? "text-[var(--accent-red)]" : "text-[var(--accent-green)]"}>
                    {selectedPlan.bp_short || (selectedPlan.blueprint_ready === false ? "未就绪" : "就绪")}
                  </b>
                </span>
                <span>
                  缺料：
                  <b
                    className={
                      Number(selectedPlan.shortfall_count || 0) > 0
                        ? "text-[var(--accent-yellow)]"
                        : "text-[var(--accent-green)]"
                    }
                  >
                    {selectedPlan.shortfall_count ?? 0} 种
                  </b>
                </span>
                {selectedPlan.block_reason && (
                  <span className="text-[var(--accent-red)]">校验：{selectedPlan.block_reason}</span>
                )}
              </div>
            </div>
            <div className="flex items-center gap-1.5 shrink-0">
              {(selectedPlan.status || "").toLowerCase() === "pending" && (selectedPlan.parallels ?? 1) > 1 && (
                <RhineButton size="compact" onClick={() => onPartialStart(selectedPlan)}>
                  部分启动
                </RhineButton>
              )}
              {(selectedPlan.status === "in_progress" || selectedPlan.status === "running") && (
                <RhineButton size="compact" onClick={() => onRevert(selectedPlan)}>
                  撤销启动
                </RhineButton>
              )}
              {selectedPlan.action_kind === "complete" && (
                <RhineButton size="compact" variant="primary" onClick={() => onComplete(selectedPlan)}>
                  完成下线
                </RhineButton>
              )}
              {selectedPlan.action_kind === "start" && (
                <RhineButton size="compact" variant="primary" onClick={() => onStart(selectedPlan)}>
                  {selectedPlan.action_text || "启动"}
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
