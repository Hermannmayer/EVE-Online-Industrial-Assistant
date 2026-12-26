/** 参数与工具 Tab：单线流程、并行产线、执行角色、制造设施、备注保存与独立窗口入口。 */

import React from "react";
import { RhineButton, RhineInput } from "../../../components/ui/RhineControls";
import type { WorkbenchPlanSummary } from "../types";

export interface WorkbenchParamsTabProps {
  plan: WorkbenchPlanSummary;
  isChild: boolean;
  runsDraft: string;
  onRunsDraftChange: (value: string) => void;
  parallelsDraft: string;
  onParallelsDraftChange: (value: string) => void;
  charDraft: string;
  onCharDraftChange: (value: string) => void;
  facilityDraft: string;
  onFacilityDraftChange: (value: string) => void;
  notesDraft: string;
  onNotesDraftChange: (value: string) => void;
  savingParams: boolean;
  onSave: () => void;
  onOpenCostWindow: (planId: number, name: string) => void;
  onOpenResearchWindow: (bpId: number, bpName: string) => void;
}

export const WorkbenchParamsTab: React.FC<WorkbenchParamsTabProps> = ({
  plan,
  isChild,
  runsDraft,
  onRunsDraftChange,
  parallelsDraft,
  onParallelsDraftChange,
  charDraft,
  onCharDraftChange,
  facilityDraft,
  onFacilityDraftChange,
  notesDraft,
  onNotesDraftChange,
  savingParams,
  onSave,
  onOpenCostWindow,
  onOpenResearchWindow,
}) => {
  return (
    <div className="p-3 space-y-3 text-[12px]">
      {isChild && (
        <div className="px-2.5 py-1.5 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)] text-[11px] text-[var(--text-secondary)]">
          提示：也可直接点击上方「排线胶囊」按库存蓝图或目标工期一键拆线（在产计划不可修改流程与并行）。
        </div>
      )}
      <div className="grid grid-cols-2 gap-2">
        <label className="space-y-1">
          <span className="text-[11px] text-[var(--text-secondary)]">单线流程 (runs)</span>
          <RhineInput
            type="number"
            min={1}
            disabled={["in_progress", "running"].includes((plan.status || "").toLowerCase())}
            value={runsDraft}
            onChange={(e) => onRunsDraftChange(e.target.value)}
          />
        </label>
        <label className="space-y-1">
          <span className="text-[11px] text-[var(--text-secondary)]">并行产线 (parallels)</span>
          <RhineInput
            type="number"
            min={1}
            disabled={["in_progress", "running"].includes((plan.status || "").toLowerCase())}
            value={parallelsDraft}
            onChange={(e) => onParallelsDraftChange(e.target.value)}
          />
        </label>
      </div>
      <label className="block space-y-1">
        <span className="text-[11px] text-[var(--text-secondary)]">执行角色</span>
        <RhineInput value={charDraft} onChange={(e) => onCharDraftChange(e.target.value)} />
      </label>
      <label className="block space-y-1">
        <span className="text-[11px] text-[var(--text-secondary)]">制造设施</span>
        <RhineInput value={facilityDraft} onChange={(e) => onFacilityDraftChange(e.target.value)} />
      </label>
      <label className="block space-y-1">
        <span className="text-[11px] text-[var(--text-secondary)]">备注</span>
        <RhineInput value={notesDraft} onChange={(e) => onNotesDraftChange(e.target.value)} />
      </label>
      <div className="flex justify-end">
        <RhineButton variant="primary" size="compact" disabled={savingParams} onClick={onSave}>
          {savingParams ? "保存中..." : "保存参数"}
        </RhineButton>
      </div>

      <div className="pt-2 border-t border-[var(--border)] space-y-1.5">
        <div className="text-[11px] text-[var(--text-secondary)]">专业独立窗口</div>
        <div className="flex flex-wrap gap-1.5">
          <RhineButton
            size="compact"
            onClick={() => onOpenCostWindow(plan.id, plan.product_name || `#${plan.id}`)}
          >
            独立核算窗口
          </RhineButton>
          <RhineButton
            size="compact"
            onClick={() =>
              onOpenResearchWindow(
                plan.blueprint_type_id ?? plan.product_type_id ?? 0,
                plan.bp_name || plan.product_name || ""
              )
            }
          >
            研究费用测算
          </RhineButton>
        </div>
      </div>
    </div>
  );
};
