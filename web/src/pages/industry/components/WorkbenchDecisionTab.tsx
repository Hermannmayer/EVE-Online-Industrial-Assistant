/** 方案决策 Tab：三方案对比卡片、只造成品/采纳最优动作条、决策树挂载点与未保存拆解条。 */

import React from "react";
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
  return (
    <div className="flex flex-col min-h-full">
      {/* 三方案对比卡片 */}
      {scOut && scCur && scOpt && (
        <div className="p-2 grid grid-cols-3 gap-1.5 border-b border-[var(--border)] bg-[var(--bg-dark)]/40">
          <div className="p-2 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)]">
            <div className="text-[10px] text-[var(--text-secondary)]">全外购</div>
            <div className={`text-[12px] font-medium tabular-nums ${scOut.profit >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}`}>
              {fmtSignedIsk(scOut.profit)}
            </div>
            <div className="text-[10px] text-[var(--text-secondary)] tabular-nums">{scOut.margin_pct.toFixed(1)}%</div>
          </div>
          <div className="p-2 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)]">
            <div className="text-[10px] text-[var(--text-secondary)]">当前配置</div>
            <div className={`text-[12px] font-medium tabular-nums ${scCur.profit >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}`}>
              {fmtSignedIsk(scCur.profit)}
            </div>
            <div className="text-[10px] text-[var(--text-secondary)] tabular-nums">{scCur.margin_pct.toFixed(1)}%</div>
          </div>
          <div className="p-2 rounded-[2px] border border-[var(--primary)]/70 bg-[var(--primary)]/10">
            <div className="text-[10px] text-[var(--primary)] font-medium">★ 智能最优</div>
            <div className={`text-[12px] font-medium tabular-nums ${scOpt.profit >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}`}>
              {fmtSignedIsk(scOpt.profit)}
            </div>
            <div className="text-[10px] text-[var(--text-secondary)] tabular-nums">
              {scOpt.margin_pct.toFixed(1)}%
              {scOpt.savings_vs_outsource && scOpt.savings_vs_outsource > 0 ? ` · 省${fmtIsk(scOpt.savings_vs_outsource)}` : ""}
            </div>
          </div>
        </div>
      )}

      {data && !isChild && (
        <div className="px-2 py-1.5 flex items-center justify-between gap-2 border-b border-[var(--border)] text-[10px] text-[var(--text-secondary)]">
          <span>点 [买单/卖单] 切换挂单方式</span>
          <div className="flex items-center gap-1">
            {data.existing_make_ids.length > 0 && (
              <RhineButton
                size="compact"
                disabled={applying}
                title="清空本母项专属自制子工序，直接从市场扫货只造成品"
                onClick={() => onApplyDecision([], true)}
              >
                只造成品
              </RhineButton>
            )}
            <RhineButton
              size="compact"
              variant="primary"
              disabled={applying}
              onClick={() => onApplyDecision(data.recommended_make_ids, false)}
            >
              {applying ? "应用中..." : `采纳最优 (${data.recommended_make_ids.length}项)`}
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
            已修改拆解勾选：自制 {draftMakeIds.size} 项
          </span>
          <div className="flex items-center gap-1.5">
            <RhineButton size="compact" onClick={onResetDraft}>
              还原
            </RhineButton>
            <RhineButton
              size="compact"
              variant="primary"
              disabled={applying}
              onClick={() => onApplyDecision([...draftMakeIds], true)}
            >
              {applying ? "应用中..." : "应用当前方案"}
            </RhineButton>
          </div>
        </div>
      )}
    </div>
  );
};
