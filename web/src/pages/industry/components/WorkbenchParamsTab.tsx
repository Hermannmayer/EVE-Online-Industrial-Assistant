/** 参数与工具 Tab：单线流程、并行产线、执行角色、制造设施、备注保存与独立窗口入口。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton, RhineInput } from "../../../components/ui/RhineControls";
import { useSystemCharacters } from "../hooks/useSystemCharacters";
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
  const { t } = useTranslation();
  const { names: systemCharacters } = useSystemCharacters();
  const isOrphanChar = Boolean(charDraft.trim()) && systemCharacters.length > 0 && !systemCharacters.includes(charDraft.trim());
  const isRunningPlan = ["in_progress", "running"].includes((plan.status || "").toLowerCase());
  return (
    <div className="p-3 space-y-3 text-[12px]">
      {isChild && (
        <div className="px-2.5 py-1.5 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)] text-[11px] text-[var(--text-secondary)]">
          {t("industry.params.childTip")}
        </div>
      )}
      <div className="grid grid-cols-2 gap-2">
        <label className="space-y-1">
          <span className="text-[11px] text-[var(--text-secondary)]">{t("industry.params.runs")}</span>
          <RhineInput
            type="number"
            min={1}
            disabled={["in_progress", "running"].includes((plan.status || "").toLowerCase())}
            value={runsDraft}
            onChange={(e) => onRunsDraftChange(e.target.value)}
          />
        </label>
        <label className="space-y-1">
          <span className="text-[11px] text-[var(--text-secondary)]">{t("industry.params.parallels")}</span>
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
        <span className="text-[11px] text-[var(--text-secondary)]">{t("industry.params.character")}</span>
        <select
          disabled={isRunningPlan}
          value={charDraft}
          onChange={(e) => onCharDraftChange(e.target.value)}
          className={`w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[12px] outline-none disabled:opacity-45 ${
            isOrphanChar ? "text-[var(--accent-orange)]" : "text-[var(--text-primary)]"
          }`}
        >
          <option value="">{t("industry.cell.unassignedChar")}</option>
          {isOrphanChar && (
            <option value={charDraft.trim()}>
              {t("industry.cell.orphanCharTag", { name: charDraft.trim() })}
            </option>
          )}
          {systemCharacters.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
      </label>
      <label className="block space-y-1">
        <span className="text-[11px] text-[var(--text-secondary)]">{t("industry.params.facility")}</span>
        <RhineInput value={facilityDraft} onChange={(e) => onFacilityDraftChange(e.target.value)} />
      </label>
      <label className="block space-y-1">
        <span className="text-[11px] text-[var(--text-secondary)]">{t("industry.params.notes")}</span>
        <RhineInput value={notesDraft} onChange={(e) => onNotesDraftChange(e.target.value)} />
      </label>
      <div className="flex justify-end">
        <RhineButton variant="primary" size="compact" disabled={savingParams} onClick={onSave}>
          {savingParams ? t("industry.params.saving") : t("industry.params.save")}
        </RhineButton>
      </div>

      <div className="pt-2 border-t border-[var(--border)] space-y-1.5">
        <div className="text-[11px] text-[var(--text-secondary)]">{t("industry.params.windows")}</div>
        <div className="flex flex-wrap gap-1.5">
          <RhineButton
            size="compact"
            onClick={() => onOpenCostWindow(plan.id, plan.product_name || `#${plan.id}`)}
          >
            {t("industry.params.costWindow")}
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
            {t("industry.params.researchWindow")}
          </RhineButton>
        </div>
      </div>
    </div>
  );
};
