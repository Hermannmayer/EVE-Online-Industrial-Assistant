/** 决策工作台顶栏：计划标题、排线/蓝图胶囊、手动拆解标记、状态动作、问 AI 与关闭。 */

import React from "react";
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
  return (
    <div className="px-3 py-2 border-b border-[var(--border)] bg-[var(--bg-dark)] flex items-center justify-between gap-2">
      <div className="flex items-center gap-2 min-w-0">
        <ItemIcon typeId={plan.product_type_id ?? 0} size={22} />
        <div className="min-w-0">
          <div className="text-[12px] font-medium truncate text-[var(--text-primary)]">
            {plan.product_name || plan.bp_name || `计划 #${plan.id}`}
          </div>
          <div className="flex items-center gap-1.5 text-[10px] text-[var(--text-secondary)] flex-wrap">
            <span>#{plan.id}</span>
            <button
              type="button"
              onClick={() => onToggleInline(plan.id, "schedule")}
              className="px-1.5 py-px rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-primary)] hover:border-[var(--primary)] cursor-pointer tabular-nums"
              title="点击快捷拆线（按库存图/按目标工期/手动并行）"
            >
              {plan.parallels ?? 1}线×{plan.runs ?? 1}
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
              title="点击展开内联蓝图托盘（查看已绑/空闲/被谁占用并一键改绑）"
            >
              {data?.root_bp_ready
                ? `✓ ${data.root_bound_count ?? 0}/${data.root_need_count ?? (plan.parallels ?? 1)}`
                : (data?.root_bound_count ?? 0) >= (data?.root_need_count ?? (plan.parallels ?? 1)) &&
                  (data?.root_missing_runs ?? 0) > 0
                ? `✗ 缺${data?.root_missing_runs}流程`
                : `✗ 缺${Math.max(1, (data?.root_need_count ?? (plan.parallels ?? 1)) - (data?.root_bound_count ?? 0))}图`}{" "}
              ▾
            </button>
            {isChild && <RhineBadge tone="yellow">子项</RhineBadge>}
            {!isChild && data?.is_manual_decision && (
              <span
                className="px-1 py-px rounded-[2px] bg-amber-500/15 text-amber-500 border border-amber-500/40"
                title="已手动配置拆解方案，点击全表「一键全部最优」时会自动跳过；点击下方「采纳最优」可恢复自动优化"
              >
                已手调
              </span>
            )}
          </div>
        </div>
      </div>
      <div className="flex items-center gap-1 shrink-0">
        {(() => {
          const st = (plan.status || "pending").toLowerCase();
          if (st === "pending") {
            return (
              <RhineButton
                size="compact"
                variant="primary"
                onClick={onStart}
              >
                启动
              </RhineButton>
            );
          }
          if (st === "in_progress" || st === "running") {
            return (
              <>
                <RhineButton size="compact" onClick={onComplete}>
                  完成
                </RhineButton>
                <RhineButton size="compact" onClick={onRevert}>
                  撤销
                </RhineButton>
              </>
            );
          }
          if (st === "ready" || st === "completing") {
            return (
              <RhineButton size="compact" variant="primary" onClick={onComplete}>
                下线
              </RhineButton>
            );
          }
          return null;
        })()}
        <RhineButton
          size="compact"
          onClick={onAskAi}
        >
          问 AI
        </RhineButton>
        <button
          type="button"
          onClick={onClose}
          className="w-6 h-6 flex items-center justify-center rounded-[2px] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
          title="关闭工作台"
        >
          ✕
        </button>
      </div>
    </div>
  );
};
