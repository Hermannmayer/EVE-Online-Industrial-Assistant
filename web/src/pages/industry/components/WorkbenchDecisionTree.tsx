/** 决策树节点行：分级买/卖单徽章、自制勾选、子项排线/蓝图胶囊、内联排线与蓝图托盘。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { fmtIsk, fmtNum } from "../../../lib/api";
import { ItemIcon, RhineIcon } from "../../../components/ui/RhineIcon";
import { ToolbarDivider } from "../../../components/ui/ToolbarDivider";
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
  const { t } = useTranslation();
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
                aria-expanded={!isCollapsed}
                className="w-6 h-6 -ml-1 flex items-center justify-center rounded-[var(--radius-control)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-surface-light)] cursor-pointer shrink-0"
              >
                <RhineIcon name={isCollapsed ? "caret-right" : "caret-down"} size={12} />
              </button>
            ) : (
              <span className="w-5 shrink-0" />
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
                    title={t("industry.tree.sharedTip")}
                  >
                    {t("industry.tree.sharedMothers", { count: node.shared_mother_count || 2 })}
                  </span>
                )}
                {node.makeable && (
                  <span className={node.has_blueprint ? "text-[var(--accent-green)]" : "text-[var(--accent-yellow)]"}>
                    {node.has_blueprint ? `ME${node.bp_me}` : t("industry.tree.missingBlueprint")}
                  </span>
                )}
                {node.auto_promoted_sell && (
                  <span
                    className="px-1 py-px rounded-[2px] bg-amber-500/15 text-amber-400 border border-amber-500/40"
                    title={t("industry.tree.autoPromotedTip", {
                      reason: node.liquidity_reason || t("industry.tree.sellLed"),
                    })}
                  >
                    {t("industry.procurement.sellLedBadge")}
                  </span>
                )}
                {node.sell_short && (
                  <span
                    className="px-1 py-px rounded-[2px] bg-red-500/15 text-red-400 border border-red-500/40"
                    title={t("industry.tree.sellVolumeTip", {
                      volume: fmtNum(node.sell_volume || 0),
                      demand: fmtNum(Math.ceil(node.qty)),
                    })}
                  >
                    {t("industry.tree.bookOnly", { volume: fmtNum(node.sell_volume || 0) })}
                  </span>
                )}
                {node.makeable && savings !== null && (
                  node.marginal_savings ? (
                    <span
                      className="text-[var(--accent-yellow)]"
                      title={t("industry.tree.marginalTip", { pct: minSavePct })}
                    >
                      {t("industry.tree.marginalLabel", { pct: (node.make_savings_pct ?? 0).toFixed(1) })}
                    </span>
                  ) : savingsPos ? (
                    <span className="text-[var(--accent-green)]">
                      {t("industry.tree.makeSavings", {
                        pct: (node.make_savings_pct ?? 0).toFixed(1),
                        isk: fmtIsk(savings),
                      })}
                    </span>
                  ) : (
                    <span className="text-[var(--accent-red)]">
                      {t("industry.tree.outsourceSavings", {
                        pct: Math.abs(node.make_savings_pct ?? 0).toFixed(1),
                        isk: fmtIsk(-savings),
                      })}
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
                      title={t("industry.tree.scheduleTip")}
                    >
                      {t("industry.common.linesRuns", {
                        lines: node.child_parallels ?? 1,
                        runs: node.child_runs ?? node.runs_needed,
                      })}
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
                      title={t("industry.tree.bpTip")}
                    >
                      {bpOk
                        ? `✓${bpBound}/${bpNeed}`
                        : bpBound >= bpNeed && bpMissRuns > 0
                        ? t("industry.tree.shortRuns", { count: bpMissRuns })
                        : t("industry.tree.shortBlueprints", { count: Math.max(1, bpNeed - bpBound) })}
                    </button>
                    {cst === "ready" || cst === "completing" ? (
                      <button
                        type="button"
                        onClick={() => onCompletePlan(node.child_plan_id!)}
                        className="px-1.5 py-0.5 rounded-[2px] text-[10px] leading-none bg-[var(--accent-orange)] text-[var(--text-on-primary)] cursor-pointer hover:brightness-110"
                      >
                        {t("industry.workbench.deliver")}
                      </button>
                    ) : cst === "in_progress" || cst === "running" ? (
                      <button
                        type="button"
                        onClick={() => onCompletePlan(node.child_plan_id!)}
                        className="px-1.5 py-0.5 rounded-[2px] text-[10px] leading-none bg-cyan-500/15 text-cyan-400 border border-cyan-500/40 cursor-pointer tabular-nums"
                        title={t("industry.tree.completeNowTip")}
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
                        title={
                          node.is_shared
                            ? t("industry.tree.startSharedTip")
                            : t("industry.tree.startChildTip")
                        }
                      >
                        {t("industry.workbench.start")}
                      </button>
                    )}
                  </>
                );
              })()
            ) : null}
            {node.makeable && !isChild && (
              <ToolbarDivider className="mx-0.5" />
            )}
            {node.makeable && !isChild && (
              <button
                type="button"
                onClick={() => onToggleDraftMake(node.type_id)}
                className={`px-2 min-h-[22px] rounded-[var(--radius-control)] text-[11px] leading-none border cursor-pointer ${
                  isMake
                    ? "bg-[var(--primary)]/16 text-[var(--primary)] border-[var(--primary)]/50"
                    : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-[var(--border)] hover:text-[var(--text-primary)]"
                }`}
                title={
                  node.is_shared && isMake
                    ? t("industry.tree.unmakeSharedTip")
                    : isMake
                    ? t("industry.tree.makeOnTip")
                    : t("industry.tree.makeOffTip")
                }
              >
                {isMake ? t("industry.tree.make") : t("industry.tree.buy")}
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
                pushToast(t("industry.tree.scheduleUpdated"), msg, "success");
                onRefreshPlans();
                void loadTree(true);
              }}
              onError={(msg) => pushToast(t("industry.tree.scheduleFailed"), msg, "error")}
              onClose={() => onCloseInline()}
            />
          );
        } else {
          rows.push(
            <InlineBlueprintTray
              key={`${key}::bp`}
              planId={node.child_plan_id}
              onSaved={(msg) => {
                pushToast(t("industry.tree.bpUpdated"), msg, "success");
                onRefreshPlans();
                void loadTree(true);
              }}
              onError={(msg) => pushToast(t("industry.tree.bpFailed"), msg, "error")}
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
