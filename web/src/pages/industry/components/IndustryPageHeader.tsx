/** 工业制造页顶部指挥带：标题/视图切换、核心入口、清单入口与排程 / 一键最优动作。 */

import React from "react";
import { openToolWindow } from "../../../lib/desktop";
import { RhineButton } from "../../../components/ui/RhineControls";
import type { BpAuditSummary, BpReuseStrategy, IndustryView, SlotSummary } from "../types";

export interface IndustryPageHeaderProps {
  view: IndustryView;
  onViewChange: (view: IndustryView) => void;
  plansLength: number;
  totalPlans: number;
  bpAuditSummary: BpAuditSummary;
  slotSummary: SlotSummary;
  onOpenBlueprintList: () => void;
  onOpenBpAuditAll: () => void;
  onOpenMaterialsSummary: () => void;
  onOpenCoverage: () => void;
  onOpenOutputsSummary: () => void;
  onOpenCharUsage: () => void;
  openStrategyDialog: () => void;
  minBuyNetPct: number;
  minBuyNetIsk: number;
  minMakeSavePct: number;
  minMakeSaveIsk: number;
  targetChildHours: number;
  bpReuseStrategy: BpReuseStrategy;
  onOpenMassParallel: () => void;
  optimizingAll: boolean;
  onOptimizeAll: () => void;
}

export const IndustryPageHeader: React.FC<IndustryPageHeaderProps> = ({
  view,
  onViewChange,
  plansLength,
  totalPlans,
  bpAuditSummary,
  slotSummary,
  onOpenBlueprintList,
  onOpenBpAuditAll,
  onOpenMaterialsSummary,
  onOpenCoverage,
  onOpenOutputsSummary,
  onOpenCharUsage,
  openStrategyDialog,
  minBuyNetPct,
  minBuyNetIsk,
  minMakeSavePct,
  minMakeSaveIsk,
  targetChildHours,
  bpReuseStrategy,
  onOpenMassParallel,
  optimizingAll,
  onOptimizeAll,
}) => {
  return (
    <>
      {/* L1 标题与核心动作带（只留 3 个醒目主动作） */}
      <div className="flex items-center justify-between px-3 h-11 shrink-0 gap-3 border-b border-[var(--border)]/60">
        <div className="flex items-center gap-3 min-w-0">
          <h1 className="text-[16px] font-bold text-[var(--text-bright)] shrink-0">工业制造</h1>
          <span className="text-[11px] text-[var(--text-secondary)] shrink-0 tabular-nums">
            {plansLength === totalPlans ? `${totalPlans} 条` : `${plansLength}/${totalPlans}`}
          </span>
          <div className="flex items-center gap-1 ml-1">
            <RhineButton size="compact" variant={view === "data" ? "primary" : "default"} onClick={() => onViewChange("data")}>
              计划工作台
            </RhineButton>
            <RhineButton size="compact" variant={view === "gantt" ? "primary" : "default"} onClick={() => onViewChange("gantt")}>
              甘特排期
            </RhineButton>
            <RhineButton
              size="compact"
              variant={view === "startable" ? "primary" : "default"}
              onClick={() => onViewChange("startable")}
            >
              可开工反查
            </RhineButton>
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <RhineButton onClick={openStrategyDialog} title="配置定价口径、挂买单净差价门槛与一键最优策略">
            ⚙ 策略配置
          </RhineButton>
          <RhineButton
            icon="clipboard-text"
            onClick={() =>
              void openToolWindow("procurement", "/window/procurement", "采购小助手 (置顶)", 720, 820, true)
            }
          >
            采购小助手
          </RhineButton>
          <RhineButton
            variant="primary"
            icon="play"
            onClick={() =>
              void openToolWindow("launcher", "/window/launcher", "产线启动小助手 (置顶)", 680, 760, true)
            }
          >
            产线启动助手
          </RhineButton>
        </div>
      </div>

      {/* L2 盘点核对 & 一键排程带（左盘点 / 右排程） */}
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5 px-3 py-1.5 shrink-0 bg-[var(--bg-surface)] border-b border-[var(--border)]/70">
        <div className="flex items-center gap-1.5 flex-wrap">
          <div className="inline-flex items-center">
            <RhineButton
              size="compact"
              onClick={onOpenBlueprintList}
              title="打开所需蓝图清单"
              className={
                bpAuditSummary.short_count > 0 ? "rounded-r-none border-r-0" : ""
              }
            >
              蓝图清单
            </RhineButton>
            {bpAuditSummary.short_count > 0 && (
              <RhineButton
                size="compact"
                onClick={onOpenBpAuditAll}
                title="点击打开蓝图齐套审计补图"
                className="rounded-l-none border-[var(--accent-red)]/60 text-[var(--accent-red)] bg-[var(--accent-red)]/10 hover:bg-[var(--accent-red)]/20"
              >
                缺 {bpAuditSummary.short_count} 项
              </RhineButton>
            )}
          </div>
          <RhineButton
            size="compact"
            onClick={onOpenMaterialsSummary}
          >
            填料总表
          </RhineButton>
          <RhineButton
            size="compact"
            onClick={onOpenCoverage}
          >
            物料覆盖
          </RhineButton>
          <RhineButton
            size="compact"
            onClick={onOpenOutputsSummary}
          >
            产出总表
          </RhineButton>
          <RhineButton
            size="compact"
            onClick={onOpenCharUsage}
            title="查看多角色制造/反应/科研产线槽位占用情况"
            className={
              slotSummary.overloaded > 0
                ? "border-[var(--accent-red)]/60 text-[var(--accent-red)] bg-[var(--accent-red)]/10"
                : ""
            }
          >
            {slotSummary.overloaded > 0
              ? `人物槽位 · ${slotSummary.planned}/${slotSummary.total} 超+${slotSummary.overloaded}`
              : `人物槽位 · ${slotSummary.planned}/${slotSummary.total}`}
          </RhineButton>
        </div>

        <div className="flex items-center gap-1.5 flex-wrap">
          <button
            type="button"
            onClick={openStrategyDialog}
            title="点击打开策略配置弹窗修改门槛与排线偏好"
            className="h-7 px-2 text-[11px] rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)]/60 text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:border-[var(--primary)] cursor-pointer tabular-nums"
          >
            买单≥{minBuyNetPct}%/{Math.round((minBuyNetIsk / 1_000_000) * 10) / 10}M · 自制≥{minMakeSavePct}%/{Math.round((minMakeSaveIsk / 1_000_000) * 10) / 10}M · {targetChildHours > 0 ? `≤${targetChildHours >= 24 ? `${targetChildHours / 24}天` : `${targetChildHours}h`}` : "不拆"} · {bpReuseStrategy === "slot_saver" ? "省槽位" : bpReuseStrategy === "speed" ? "工期优先" : "清零碎"}
          </button>
          <RhineButton
            size="compact"
            title="按总产线槽位（最短工期最优）或目标天数对旗舰/大批量产线做统一排程"
            onClick={onOpenMassParallel}
          >
            大规模排程
          </RhineButton>
          <RhineButton
            size="compact"
            variant="primary"
            disabled={optimizingAll}
            title="将所有未手动配置的待产母项按当前分级口径与省钱门槛一键拆解到最优，并自动跳过已手调计划"
            onClick={onOptimizeAll}
          >
            {optimizingAll ? "优化中..." : "一键全部最优"}
          </RhineButton>
        </div>
      </div>
    </>
  );
};
