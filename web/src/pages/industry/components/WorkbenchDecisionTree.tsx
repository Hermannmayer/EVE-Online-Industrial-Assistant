/** 决策树节点行：分级买/卖单徽章、自制勾选、子项排线/蓝图胶囊、内联排线与蓝图托盘。 */

import React from "react";
import { fmtIsk, fmtNum } from "../../../lib/api";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { fmtShortRem } from "../helpers";
import { InlineBlueprintTray, InlineScheduleStrip } from "../InlinePlanControls";
import type {
  DecisionNode,
  ExpandedInline,
  ToastFn,
} from "../types";
import { OrderTypeBadge } from "./OrderTypeBadge";

export interface WorkbenchDecisionTreeProps {
  tree: DecisionNode;
  minSavePct: number;
  draftMakeIds: Set<number>;
  collapsedIds: Set<number>;
  expandedInline: ExpandedInline | null;
  isChild: boolean;
  onToggleOrderType: (
    e: React.MouseEvent,
    typeId: number,
    curType: "buy" | "sell",
    isOverride: boolean
  ) => void;
  onToggleDraftMake: (typeId: number) => void;
  onToggleCollapse: (typeId: number) => void;
  onToggleInline: (planId: number, kind: "schedule" | "bp") => void;
  onCloseInline: () => void;
  onCompletePlan: (planId: number) => void;
  onStartPlan: (planId: number) => void;
  loadTree: (silent?: boolean) => Promise<void>;
  onRefreshPlans: () => void;
  pushToast: ToastFn;
}

export const WorkbenchDecisionTree: React.FC<WorkbenchDecisionTreeProps> = ({
  tree,
  minSavePct,
  draftMakeIds,
  collapsedIds,
  expandedInline,
  isChild,
  onToggleOrderType,
  onToggleDraftMake,
  onToggleCollapse,
  onToggleInline,
  onCloseInline,
  onCompletePlan,
  onStartPlan,
  loadTree,
  onRefreshPlans,
  pushToast,
}) => {
  const renderOrderBadge = (
    typeId: number,
    orderType: "buy" | "sell",
    isOverride: boolean,
    fallback?: boolean
  ) => (
    <OrderTypeBadge
      orderType={orderType}
      isOverride={isOverride}
      fallback={fallback}
      onClick={(e) => void onToggleOrderType(e, typeId, orderType, isOverride)}
    />
  );

  const renderNodeRows = (node: DecisionNode, pathPrefix = ""): React.ReactNode[] => {
    const rows: React.ReactNode[] = [];
    if (!node.is_root) {
      const key = `${pathPrefix}-${node.type_id}-${node.depth}`;
      const isCollapsed = collapsedIds.has(node.type_id);
      const hasChildren = node.makeable && node.children.length > 0;
      const isMake = draftMakeIds.has(node.type_id);
      const savings = node.make_savings;
      const savingsPos = savings !== null && savings > 0;
      const indentPx = Math.max(0, node.depth - 1) * 14;

      rows.push(
        <div
          key={key}
          className="flex items-center gap-1.5 px-2 py-1.5 border-b border-[var(--border)]/60 hover:bg-[var(--bg-hover)] text-[11px]"
        >
          <div className="flex items-center gap-1 min-w-0 flex-1" style={{ paddingLeft: indentPx }}>
            {hasChildren ? (
              <button
                type="button"
                onClick={() => onToggleCollapse(node.type_id)}
                className="w-3.5 h-3.5 flex items-center justify-center text-[var(--text-secondary)] hover:text-[var(--text-primary)] shrink-0"
              >
                {isCollapsed ? "▸" : "▾"}
              </button>
            ) : (
              <span className="w-3.5 shrink-0" />
            )}
            <ItemIcon typeId={node.type_id} size={16} />
            <div className="min-w-0 flex-1">
              <div className="truncate text-[var(--text-primary)]" title={node.name}>
                {node.name}
              </div>
              <div className="flex items-center gap-1.5 text-[10px] text-[var(--text-secondary)] flex-wrap">
                <span className="tabular-nums">×{fmtNum(Math.ceil(node.qty))}</span>
                {node.is_shared && (
                  <span
                    className="px-1 py-px rounded-[2px] bg-cyan-500/15 text-cyan-400 border border-cyan-500/40"
                    title="共享组件产线：多个母项共用同一条子线，改外购时若其他母项仍需要则保留"
                  >
                    共享·{node.shared_mother_count || 2}母项
                  </span>
                )}
                {node.makeable && (
                  <span className={node.has_blueprint ? "text-[var(--accent-green)]" : "text-[var(--accent-yellow)]"}>
                    {node.has_blueprint ? `ME${node.bp_me}` : "缺图"}
                  </span>
                )}
                {node.auto_promoted_sell && (
                  <span
                    className="px-1 py-px rounded-[2px] bg-amber-500/15 text-amber-400 border border-amber-500/40"
                    title={`${node.liquidity_reason || "卖单成交主导"}，买单难收到已自动改按卖单计价；点右侧 [卖单] 可手动切回买单`}
                  >
                    卖单主导
                  </span>
                )}
                {node.sell_short && (
                  <span
                    className="px-1 py-px rounded-[2px] bg-red-500/15 text-red-400 border border-red-500/40"
                    title={`当前市场卖单挂量仅 ${fmtNum(node.sell_volume || 0)}，小于需求量 ${fmtNum(Math.ceil(node.qty))}`}
                  >
                    盘口仅{fmtNum(node.sell_volume || 0)}
                  </span>
                )}
                {node.makeable && savings !== null && (
                  node.marginal_savings ? (
                    <span
                      className="text-[var(--accent-yellow)]"
                      title={`省钱率低于当前门槛（${minSavePct}%），建议直接市场扫货以节省制造槽位`}
                    >
                      微省 {(node.make_savings_pct ?? 0).toFixed(1)}% · 建议扫货
                    </span>
                  ) : savingsPos ? (
                    <span className="text-[var(--accent-green)]">
                      自制省 {(node.make_savings_pct ?? 0).toFixed(1)}% ({fmtIsk(savings)})
                    </span>
                  ) : (
                    <span className="text-[var(--accent-red)]">
                      外购省 {Math.abs(node.make_savings_pct ?? 0).toFixed(1)}% ({fmtIsk(-savings)})
                    </span>
                  )
                )}
              </div>
            </div>
          </div>

          <div className="flex items-center gap-1 shrink-0 flex-wrap justify-end">
            {node.child_plan_id ? (
              (() => {
                const cst = (node.child_status || "pending").toLowerCase();
                const isInlineSched = expandedInline?.planId === node.child_plan_id && expandedInline.kind === "schedule";
                const isInlineBp = expandedInline?.planId === node.child_plan_id && expandedInline.kind === "bp";
                const bpNeed = node.child_need_count ?? Math.max(1, node.child_parallels ?? 1);
                const bpBound = node.child_bound_count ?? 0;
                const bpMissRuns = Number(node.child_missing_runs ?? 0);
                const bpOk = Boolean(node.child_bp_ready ?? (bpBound >= bpNeed && bpMissRuns === 0));
                return (
                  <>
                    <button
                      type="button"
                      onClick={() =>
                        onToggleInline(node.child_plan_id!, "schedule")
                      }
                      className={`px-1 py-0.5 rounded-[2px] text-[10px] leading-none border cursor-pointer tabular-nums ${
                        isInlineSched
                          ? "border-[var(--primary)] bg-[var(--primary)]/15 text-[var(--primary)]"
                          : "border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                      }`}
                      title="点击调整此子项并行线数与工期"
                    >
                      {node.child_parallels ?? 1}线×{node.child_runs ?? node.runs_needed}
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        onToggleInline(node.child_plan_id!, "bp")
                      }
                      className={`px-1 py-0.5 rounded-[2px] text-[10px] leading-none border cursor-pointer tabular-nums ${
                        bpOk
                          ? "border-[var(--accent-green)]/50 bg-[var(--accent-green)]/10 text-[var(--accent-green)]"
                          : "border-[var(--accent-red)]/50 bg-[var(--accent-red)]/10 text-[var(--accent-red)]"
                      }`}
                      title="点击展开内联蓝图托盘（支持一键补齐/抢占改绑）"
                    >
                      {bpOk
                        ? `✓${bpBound}/${bpNeed}`
                        : bpBound >= bpNeed && bpMissRuns > 0
                        ? `缺${bpMissRuns}流程`
                        : `缺${Math.max(1, bpNeed - bpBound)}图`}
                    </button>
                    {cst === "ready" || cst === "completing" ? (
                      <button
                        type="button"
                        onClick={() => onCompletePlan(node.child_plan_id!)}
                        className="px-1.5 py-0.5 rounded-[2px] text-[10px] leading-none bg-[var(--accent-orange)] text-[var(--text-on-primary)] cursor-pointer hover:brightness-110"
                      >
                        下线
                      </button>
                    ) : cst === "in_progress" || cst === "running" ? (
                      <button
                        type="button"
                        onClick={() => onCompletePlan(node.child_plan_id!)}
                        className="px-1.5 py-0.5 rounded-[2px] text-[10px] leading-none bg-cyan-500/15 text-cyan-400 border border-cyan-500/40 cursor-pointer tabular-nums"
                        title="点击立即完成"
                      >
                        {fmtShortRem(node.child_remaining_sec)}
                      </button>
                    ) : (
                      <button
                        type="button"
                        onClick={() => {
                          onStartPlan(node.child_plan_id!);
                        }}
                        className="px-1.5 py-0.5 rounded-[2px] text-[10px] leading-none bg-[var(--accent-green)]/20 text-[var(--accent-green)] border border-[var(--accent-green)]/50 cursor-pointer hover:bg-[var(--accent-green)]/30"
                        title={node.is_shared ? "启动此共享组件产线" : "启动此子项产线"}
                      >
                        启动
                      </button>
                    )}
                  </>
                );
              })()
            ) : null}
            {node.makeable && !isChild && (
              <button
                type="button"
                onClick={() => onToggleDraftMake(node.type_id)}
                className={`px-1.5 py-0.5 rounded-[2px] text-[10px] leading-none border cursor-pointer ${
                  isMake
                    ? "bg-[var(--primary)]/20 text-[var(--primary)] border-[var(--primary)]/60"
                    : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-[var(--border)] hover:text-[var(--text-primary)]"
                }`}
                title={
                  node.is_shared && isMake
                    ? "共享组件：取消勾选后，若其他母项仍使用则会安全保留"
                    : isMake
                    ? "当前选为自制，点击改外购"
                    : "当前选为外购，点击改自制"
                }
              >
                {isMake ? "自制" : "外购"}
              </button>
            )}
            {(!node.makeable || !isMake) &&
              renderOrderBadge(node.type_id, node.order_type, node.is_override, node.fallback)}
            <span className="w-[62px] text-right tabular-nums text-[var(--text-secondary)]">
              {fmtIsk(node.makeable && isMake && node.make_total_optimal !== null ? node.make_total_optimal : node.outsource_total)}
            </span>
          </div>
        </div>
      );

      if (node.child_plan_id && expandedInline?.planId === node.child_plan_id) {
        if (expandedInline.kind === "schedule") {
          rows.push(
            <InlineScheduleStrip
              key={`${key}::sched`}
              planId={node.child_plan_id}
              currentParallels={node.child_parallels ?? 1}
              currentRuns={node.child_runs ?? Math.max(1, node.runs_needed)}
              currentCalcSec={node.child_calculated_time ?? 0}
              onApplied={(msg) => {
                pushToast("子项排线已更新", msg, "success");
                onRefreshPlans();
                void loadTree(true);
              }}
              onError={(msg) => pushToast("排线调整失败", msg, "error")}
              onClose={() => onCloseInline()}
            />
          );
        } else {
          rows.push(
            <InlineBlueprintTray
              key={`${key}::bp`}
              planId={node.child_plan_id}
              onSaved={(msg) => {
                pushToast("蓝图绑定已更新", msg, "success");
                onRefreshPlans();
                void loadTree(true);
              }}
              onError={(msg) => pushToast("蓝图绑定失败", msg, "error")}
              onClose={() => onCloseInline()}
            />
          );
        }
      }

      if (hasChildren && !isCollapsed && (isMake || node.depth === 1)) {
        for (const ch of node.children) {
          rows.push(...renderNodeRows(ch, key));
        }
      }
      return rows;
    }

    for (const ch of node.children) {
      rows.push(...renderNodeRows(ch, "root"));
    }
    return rows;
  };

  return <>{renderNodeRows(tree)}</>;
};
