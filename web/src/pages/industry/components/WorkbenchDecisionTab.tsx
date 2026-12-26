/** 方案决策 Tab：三方案对比卡片、只造成品/采纳最优动作条、决策树挂载点与未保存拆解条。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { fmtIsk } from "../../../lib/api";
import { RhineButton } from "../../../components/ui/RhineControls";
import { fmtSignedIsk } from "../helpers";
import type { DecisionTreeResponse, ScenarioMetrics } from "../types";

export interface WorkbenchDecisionTabProps {
  data: DecisionTreeResponse | null;
  scOut?: ScenarioMetrics;
  scCur?: ScenarioMetrics;
  scOpt?: ScenarioMetrics;
  isChild: boolean;
  isDirty: boolean;
  draftMakeIds: Set<number>;
  applying: boolean;
  onApplyDecision: (makeIds: number[], isManual: boolean) => void;
  onResetDraft: () => void;
  children: React.ReactNode;
}

export const WorkbenchDecisionTab: React.FC<WorkbenchDecisionTabProps> = ({
  data,
  scOut,
  scCur,
  scOpt,
  isChild,
  isDirty,
  draftMakeIds,
  applying,
  onApplyDecision,
  onResetDraft,
  children,
}) => {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col min-h-full">
      {/* 三方案对比卡片 */}
      {scOut && scCur && scOpt && (
        <div className="p-2 grid grid-cols-3 gap-1.5 border-b border-[var(--border)] bg-[var(--bg-dark)]/40">
          <div className="p-2 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)]">
            <div className="text-[10px] text-[var(--text-secondary)]">{t("industry.decision.scenarioAllOutsource")}</div>
            <div className={`text-[12px] font-medium tabular-nums ${scOut.profit >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}`}>
              {fmtSignedIsk(scOut.profit)}
            </div>
            <div className="text-[10px] text-[var(--text-secondary)] tabular-nums">{scOut.margin_pct.toFixed(1)}%</div>
          </div>
          <div className="p-2 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)]">
            <div className="text-[10px] text-[var(--text-secondary)]">{t("industry.decision.scenarioCurrent")}</div>
            <div className={`text-[12px] font-medium tabular-nums ${scCur.profit >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}`}>
              {fmtSignedIsk(scCur.profit)}
            </div>
            <div className="text-[10px] text-[var(--text-secondary)] tabular-nums">{scCur.margin_pct.toFixed(1)}%</div>
          </div>
          <div className="p-2 rounded-[2px] border border-[var(--primary)]/70 bg-[var(--primary)]/10">
            <div className="text-[10px] text-[var(--primary)] font-medium">{t("industry.decision.scenarioOptimal")}</div>
            <div className={`text-[12px] font-medium tabular-nums ${scOpt.profit >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}`}>
              {fmtSignedIsk(scOpt.profit)}
            </div>
            <div className="text-[10px] text-[var(--text-secondary)] tabular-nums">
              {scOpt.margin_pct.toFixed(1)}%
              {scOpt.savings_vs_outsource && scOpt.savings_vs_outsource > 0
                ? t("industry.decision.savingsSuffix", { value: fmtIsk(scOpt.savings_vs_outsource) })
                : ""}
            </div>
          </div>
        </div>
      )}

      {data && !isChild && (
        <div className="px-2 py-1.5 flex items-center justify-between gap-2 border-b border-[var(--border)] text-[10px] text-[var(--text-secondary)]">
          <span>{t("industry.decision.toggleOrderHint")}</span>
          <div className="flex items-center gap-1">
            {data.existing_make_ids.length > 0 && (
              <RhineButton
                size="compact"
                disabled={applying}
                title={t("industry.decision.makeFinalOnlyTip")}
                onClick={() => onApplyDecision([], true)}
              >
                {t("industry.decision.makeFinalOnly")}
              </RhineButton>
            )}
            <RhineButton
              size="compact"
              variant="primary"
              disabled={applying}
              onClick={() => onApplyDecision(data.recommended_make_ids, false)}
            >
              {applying
                ? t("industry.decision.applying")
                : t("industry.decision.applyOptimalWithCount", { count: data.recommended_make_ids.length })}
            </RhineButton>
          </div>
        </div>
      )}

      <div className="flex-1">
        {children}
      </div>

      {isDirty && (
        <div className="sticky bottom-0 p-2 border-t border-[var(--primary)]/60 bg-[var(--bg-dark)] flex items-center justify-between gap-2">
          <span className="text-[11px] text-[var(--text-primary)]">
            {t("industry.decision.dirtyMakeCount", { count: draftMakeIds.size })}
          </span>
          <div className="flex items-center gap-1.5">
            <RhineButton size="compact" onClick={onResetDraft}>
              {t("industry.decision.resetDraft")}
            </RhineButton>
            <RhineButton
              size="compact"
              variant="primary"
              disabled={applying}
              onClick={() => onApplyDecision([...draftMakeIds], true)}
            >
              {applying ? t("industry.decision.applying") : t("industry.decision.applyCurrent")}
            </RhineButton>
          </div>
        </div>
      )}
    </div>
  );
};
