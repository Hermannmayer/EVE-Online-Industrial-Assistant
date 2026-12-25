/** 右侧 5 合 1 单计划决策工作台（三方案对比、分级买/卖单决策树、缺料采购、参数与蓝图快捷编辑）。 */

import React, { useCallback, useEffect, useState } from "react";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard } from "../../lib/desktop";
import { RhineBadge, RhineButton, RhineInput } from "../../components/ui/RhineControls";
import { ItemIcon } from "../../components/ui/RhineIcon";
import { useShellStore } from "../../stores/useShellStore";
import { InlineBlueprintTray, InlineScheduleStrip, fmtShortDur } from "./InlinePlanControls";

export interface WorkbenchPlanSummary {
  id: number;
  product_type_id?: number;
  product_name?: string;
  bp_name?: string;
  blueprint_type_id?: number;
  status?: string;
  activity?: string;
  category?: string;
  runs?: number;
  parallels?: number;
  me_level?: number;
  me?: number;
  te_level?: number;
  te?: number;
  char_name?: string;
  facility?: string;
  notes?: string;
  indent?: number;
  child_level?: number;
  sub_level?: number;
}

interface DecisionNode {
  type_id: number;
  child_plan_id?: number | null;
  child_status?: string | null;
  child_remaining_sec?: number | null;
  child_parallels?: number | null;
  child_runs?: number | null;
  child_calculated_time?: number | null;
  child_bound_count?: number | null;
  child_need_count?: number | null;
  child_bound_runs?: number | null;
  child_total_runs_needed?: number | null;
  child_missing_runs?: number | null;
  child_bp_ready?: boolean | null;
  is_shared?: boolean;
  shared_mother_count?: number;
  name: string;
  group_name: string;
  qty: number;
  depth: number;
  is_root: boolean;
  makeable: boolean;
  has_blueprint: boolean;
  bp_me: number;
  bp_te: number;
  bp_runs_avail: number | null;
  runs_needed: number;
  order_type: "buy" | "sell";
  default_order_type: "buy" | "sell";
  is_override: boolean;
  fallback: boolean;
  auto_promoted_sell?: boolean;
  liquidity_reason?: string;
  sell_volume?: number;
  daily_volume?: number;
  sell_short?: boolean;
  tier_label: string;
  buy_price: number;
  sell_price: number;
  unit_price: number;
  outsource_total: number;
  node_job_fee: number;
  make_total_optimal: number | null;
  make_total_current: number | null;
  make_savings: number | null;
  make_savings_pct?: number | null;
  marginal_savings?: boolean;
  recommended_mode: "make" | "buy";
  current_mode: "make" | "buy";
  children: DecisionNode[];
}

interface ScenarioMetrics {
  total_cost: number;
  profit: number;
  margin_pct: number;
  savings_vs_outsource?: number;
}

interface LeafMaterial {
  type_id: number;
  name: string;
  group_name: string;
  volume: number;
  needed: number;
  in_stock: number;
  to_buy: number;
  unit_price: number;
  buy_price: number;
  sell_price: number;
  order_type: "buy" | "sell";
  default_order_type: "buy" | "sell";
  is_override: boolean;
  auto_promoted_sell?: boolean;
  liquidity_reason?: string;
  sell_volume?: number;
  daily_volume?: number;
  sell_short?: boolean;
  tier_label: string;
  total: number;
}

interface MissingBlueprint {
  type_id: number;
  name: string;
  blueprint_type_id: number | null;
  runs_needed: number;
}

interface DecisionTreeResponse {
  plan_id: number;
  root_bound_count?: number;
  root_need_count?: number;
  root_bound_runs?: number;
  root_total_runs_needed?: number;
  root_missing_runs?: number;
  root_bp_ready?: boolean;
  root_calculated_time?: number;
  is_manual_decision?: boolean;
  product_type_id: number;
  product_name: string;
  price_mode: "tiered" | "buy" | "sell";
  min_save_pct?: number;
  mat_hub: string;
  revenue: number;
  market_fee: number;
  tree: DecisionNode;
  scenarios: {
    all_outsource: ScenarioMetrics;
    current_plan: ScenarioMetrics;
    optimal_plan: ScenarioMetrics;
  };
  all_makeable_ids: number[];
  existing_make_ids: number[];
  shared_make_ids?: number[];
  recommended_make_ids: number[];
  leaf_materials: {
    all: LeafMaterial[];
    buy_orders: LeafMaterial[];
    sell_orders: LeafMaterial[];
    buy_total: number;
    sell_total: number;
  };
  missing_blueprints: MissingBlueprint[];
}

interface Props {
  plan: WorkbenchPlanSummary | null;
  matPriceType: "tiered" | "sell" | "buy";
  onChangeMatPriceType: (mode: "tiered" | "sell" | "buy") => void;
  onClose: () => void;
  onRefreshPlans: () => void;
  onPatchPlan: (planId: number, patch: Record<string, unknown>) => Promise<void>;
  onStartPlan: (planId: number) => Promise<void>;
  onRevertPlan: (planId: number) => Promise<void>;
  onCompletePlan: (planId: number) => void;
  onOpenBlueprintPicker?: (planId: number) => void;
  onOpenCostWindow: (planId: number, productName: string) => void;
  onOpenResearchWindow: (bpId: number, bpName: string) => void;
  autoExpandBpSeq?: number;
  onCreatePrereq?: (req: {
    mode: "copying" | "invention";
    typeId: number;
    name: string;
    runs: number;
    parallels: number;
  }) => void;
}

function fmtShortRem(sec: number | null | undefined): string {
  if (sec === null || sec === undefined) return "运行中";
  const s = Math.max(0, Math.floor(sec));
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (d > 0) return `${d}d${h}h`;
  if (h > 0) return `${h}h${m}m`;
  return `${m}m`;
}

function fmtSignedIsk(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
  const n = Number(val);
  const sign = n > 0 ? "+" : n < 0 ? "-" : "";
  return `${sign}${fmtIsk(Math.abs(n))}`;
}

export const PlanWorkbenchDrawer: React.FC<Props> = ({
  plan,
  matPriceType,
  onChangeMatPriceType,
  onClose,
  onRefreshPlans,
  onPatchPlan,
  onStartPlan,
  onRevertPlan,
  onCompletePlan,
  onOpenCostWindow,
  onOpenResearchWindow,
  autoExpandBpSeq,
  onCreatePrereq,
}) => {
  const pushToast = useShellStore((s) => s.pushToast);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);
  const askAi = useShellStore((s) => s.askAi);

  const [tab, setTab] = useState<"decision" | "procurement" | "params">("decision");
  const priceMode = matPriceType;
  const [minSavePct, setMinSavePct] = useState<number>(5);
  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState(false);
  const [data, setData] = useState<DecisionTreeResponse | null>(null);
  const [draftMakeIds, setDraftMakeIds] = useState<Set<number>>(new Set());
  const [collapsedIds, setCollapsedIds] = useState<Set<number>>(new Set());
  const [showBuyGroup, setShowBuyGroup] = useState(true);
  const [showSellGroup, setShowSellGroup] = useState(true);

  // 参数快捷表单
  const [runsDraft, setRunsDraft] = useState("1");
  const [parallelsDraft, setParallelsDraft] = useState("1");
  const [charDraft, setCharDraft] = useState("");
  const [facilityDraft, setFacilityDraft] = useState("");
  const [notesDraft, setNotesDraft] = useState("");
  const [savingParams, setSavingParams] = useState(false);
  const [expandedInline, setExpandedInline] = useState<{ planId: number; kind: "schedule" | "bp" } | null>(null);

  useEffect(() => {
    if (autoExpandBpSeq && plan?.id) {
      setExpandedInline({ planId: plan.id, kind: "bp" });
    }
  }, [autoExpandBpSeq, plan?.id]);

  const isChild = Number(plan?.indent ?? plan?.child_level ?? plan?.sub_level ?? 0) > 0;

  useEffect(() => {
    if (!plan) return;
    setRunsDraft(String(plan.runs ?? 1));
    setParallelsDraft(String(plan.parallels ?? 1));
    setCharDraft(String(plan.char_name ?? ""));
    setFacilityDraft(String(plan.facility ?? ""));
    setNotesDraft(String(plan.notes ?? ""));
  }, [plan]);

  const loadTree = useCallback(
    async (silent = false) => {
      if (!plan) return;
      if (!silent) setLoading(true);
      try {
        const res = await apiGet<DecisionTreeResponse>(
          `/api/industry/plans/${plan.id}/decision-tree?price_mode=${priceMode}`
        );
        setData(res);
        if (typeof res.min_save_pct === "number") {
          setMinSavePct(res.min_save_pct);
        }
        setDraftMakeIds(new Set(res.existing_make_ids || []));
      } catch (err) {
        if (!silent) pushToast("加载决策树失败", String(err), "error");
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [plan, priceMode, pushToast]
  );

  useEffect(() => {
    void loadTree(false);
  }, [loadTree]);

  if (!plan) {
    return (
      <aside className="w-full h-full bg-[var(--bg-surface)] flex flex-col items-center justify-center p-6 text-center text-[12px] text-[var(--text-secondary)]">
        <div className="mb-1 text-[var(--text-primary)] font-medium">决策工作台</div>
        <div>在左侧点击任意生产计划查看决策树、缺料采购与蓝图参数。</div>
      </aside>
    );
  }

  const existingSet = new Set(data?.existing_make_ids || []);
  const isDirty =
    data !== null &&
    !isChild &&
    (draftMakeIds.size !== existingSet.size || [...draftMakeIds].some((id) => !existingSet.has(id)));

  const handleToggleOrderType = async (
    e: React.MouseEvent,
    typeId: number,
    curType: "buy" | "sell",
    isOverride: boolean
  ) => {
    e.stopPropagation();
    const resetAuto = e.altKey;
    const nextType = resetAuto ? "auto" : curType === "buy" ? "sell" : "buy";
    try {
      await apiSend("PATCH", "/api/industry/pricing/override", {
        type_id: typeId,
        order_type: nextType,
      });
      await loadTree(true);
      onRefreshPlans();
      pushToast(
        resetAuto ? "已恢复默认分级" : `已切换为${nextType === "buy" ? "买单" : "卖单"}`,
        resetAuto ? `物品 #${typeId} 恢复智能默认` : isOverride ? "已更新单品覆写" : "已保存单品覆写",
        "info"
      );
    } catch (err) {
      pushToast("切换买/卖单失败", String(err), "error");
    }
  };

  const handleApplyDecision = async (makeIds: number[], isManual: boolean) => {
    if (!data) return;
    if (isChild) {
      pushToast("操作提示", "请切换到对应的母项计划后再应用拆解方案", "info");
      return;
    }
    setApplying(true);
    try {
      await apiSend("POST", `/api/industry/plans/${plan.id}/decision-apply`, {
        make_type_ids: makeIds,
        is_manual: isManual,
      });
      pushToast(
        isManual ? "已保存手动拆解方案" : "已采纳最优拆解方案",
        `保留自制 ${makeIds.length} 项组件${isManual ? "（全表一键最优将跳过本计划）" : ""}`,
        "success"
      );
      await loadTree(true);
      onRefreshPlans();
    } catch (err) {
      pushToast("应用方案失败", String(err), "error");
    } finally {
      setApplying(false);
    }
  };

  const toggleDraftMake = (typeId: number) => {
    setDraftMakeIds((prev) => {
      const next = new Set(prev);
      if (next.has(typeId)) next.delete(typeId);
      else next.add(typeId);
      return next;
    });
  };

  const toggleCollapseNode = (key: number) => {
    setCollapsedIds((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  const renderOrderBadge = (
    typeId: number,
    orderType: "buy" | "sell",
    isOverride: boolean,
    fallback?: boolean
  ) => {
    const isBuy = orderType === "buy";
    return (
      <button
        type="button"
        onClick={(e) => void handleToggleOrderType(e, typeId, orderType, isOverride)}
        title="点击切换买单/卖单（Alt+点击恢复智能默认）"
        className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-[2px] text-[10px] leading-none border cursor-pointer shrink-0 transition-colors ${
          isBuy
            ? "bg-sky-500/15 text-sky-400 border-sky-500/40 hover:bg-sky-500/25"
            : "bg-amber-500/15 text-amber-400 border-amber-500/40 hover:bg-amber-500/25"
        }`}
      >
        {isOverride && <span className="w-1 h-1 rounded-full bg-current" />}
        <span>{isBuy ? "买单" : "卖单"}</span>
        {fallback && <span className="opacity-70">*</span>}
      </button>
    );
  };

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
                onClick={() => toggleCollapseNode(node.type_id)}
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
                        setExpandedInline(isInlineSched ? null : { planId: node.child_plan_id!, kind: "schedule" })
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
                        setExpandedInline(isInlineBp ? null : { planId: node.child_plan_id!, kind: "bp" })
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
                          void onStartPlan(node.child_plan_id!).then(() => loadTree(true));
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
                onClick={() => toggleDraftMake(node.type_id)}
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
              onClose={() => setExpandedInline(null)}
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
              onClose={() => setExpandedInline(null)}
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

  const copyLeafList = async (items: LeafMaterial[], label: string) => {
    const buyable = items.filter((x) => x.to_buy > 0);
    if (buyable.length === 0) {
      pushToast("无需复制", `${label}当前无缺口`, "info");
      return;
    }
    const text = buyable.map((x) => `${x.name} ${Math.ceil(x.to_buy)}`).join("\n");
    await copyToClipboard(text);
    pushToast(`已复制${label}`, `共 ${buyable.length} 种缺料`, "success");
  };

  const handleSaveParams = async () => {
    setSavingParams(true);
    try {
      const patch: Record<string, unknown> = {
        char_name: charDraft.trim(),
        facility: facilityDraft.trim(),
        notes: notesDraft,
      };
      if (!isChild) {
        patch.runs = Math.max(1, Number(runsDraft) || 1);
        patch.parallels = Math.max(1, Number(parallelsDraft) || 1);
      }
      await onPatchPlan(plan.id, patch);
      await loadTree(true);
    } finally {
      setSavingParams(false);
    }
  };

  const scOut = data?.scenarios.all_outsource;
  const scCur = data?.scenarios.current_plan;
  const scOpt = data?.scenarios.optimal_plan;

  return (
    <aside className="w-full h-full bg-[var(--bg-surface)] flex flex-col overflow-hidden">
      {/* 顶栏 */}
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
                onClick={() =>
                  setExpandedInline(
                    expandedInline?.planId === plan.id && expandedInline.kind === "schedule"
                      ? null
                      : { planId: plan.id, kind: "schedule" }
                  )
                }
                className="px-1.5 py-px rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-primary)] hover:border-[var(--primary)] cursor-pointer tabular-nums"
                title="点击快捷拆线（按库存图/按目标工期/手动并行）"
              >
                {plan.parallels ?? 1}线×{plan.runs ?? 1}
                {data?.root_calculated_time ? ` · ${fmtShortDur(data.root_calculated_time)}` : ""} ▾
              </button>
              <button
                type="button"
                onClick={() =>
                  setExpandedInline(
                    expandedInline?.planId === plan.id && expandedInline.kind === "bp"
                      ? null
                      : { planId: plan.id, kind: "bp" }
                  )
                }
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
                  onClick={() => void onStartPlan(plan.id).then(() => loadTree(true))}
                >
                  启动
                </RhineButton>
              );
            }
            if (st === "in_progress" || st === "running") {
              return (
                <>
                  <RhineButton size="compact" onClick={() => onCompletePlan(plan.id)}>
                    完成
                  </RhineButton>
                  <RhineButton size="compact" onClick={() => void onRevertPlan(plan.id).then(() => loadTree(true))}>
                    撤销
                  </RhineButton>
                </>
              );
            }
            if (st === "ready" || st === "completing") {
              return (
                <RhineButton size="compact" variant="primary" onClick={() => onCompletePlan(plan.id)}>
                  下线
                </RhineButton>
              );
            }
            return null;
          })()}
          <RhineButton
            size="compact"
            onClick={() => {
              const planName = String(plan.product_name || plan.bp_name || `#${plan.id}`);
              addAiContextPill({
                id: `plan:${plan.id}`,
                label: `计划 #${plan.id} ${planName}`,
                type: "plan",
                data: { plan_id: plan.id, product_type_id: plan.product_type_id, name: planName },
              });
              askAi(`请分析生产计划 #${plan.id}（${planName}）的分级买/卖单成本与最优自制/外购拆解方案。`);
            }}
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

      {/* Tab 与价格模式 */}
      {expandedInline?.planId === plan.id && expandedInline.kind === "schedule" && (
        <InlineScheduleStrip
          planId={plan.id}
          currentParallels={plan.parallels ?? 1}
          currentRuns={plan.runs ?? 1}
          currentCalcSec={data?.root_calculated_time ?? 0}
          isMother={!isChild}
          onApplied={(msg) => {
            pushToast("排线已更新", msg, "success");
            onRefreshPlans();
            void loadTree(true);
          }}
          onError={(msg) => pushToast("排线调整失败", msg, "error")}
          onClose={() => setExpandedInline(null)}
        />
      )}
      {expandedInline?.planId === plan.id && expandedInline.kind === "bp" && (
        <InlineBlueprintTray
          planId={plan.id}
          onSaved={(msg) => {
            pushToast("蓝图绑定已更新", msg, "success");
            onRefreshPlans();
            void loadTree(true);
          }}
          onError={(msg) => pushToast("蓝图绑定失败", msg, "error")}
          onClose={() => setExpandedInline(null)}
          onCreatePrereq={onCreatePrereq}
        />
      )}
      <div className="px-2 py-1.5 border-b border-[var(--border)] flex items-center justify-between gap-2 bg-[var(--bg-surface)]">
        <div className="flex items-center gap-1">
          <RhineButton size="compact" variant={tab === "decision" ? "primary" : "default"} onClick={() => setTab("decision")}>
            方案决策
          </RhineButton>
          <RhineButton size="compact" variant={tab === "procurement" ? "primary" : "default"} onClick={() => setTab("procurement")}>
            缺料采购
          </RhineButton>
          <RhineButton size="compact" variant={tab === "params" ? "primary" : "default"} onClick={() => setTab("params")}>
            参数与工具
          </RhineButton>
        </div>
        <div className="flex items-center gap-1">
          <select
            value={String(minSavePct)}
            onChange={(e) => {
              const v = Number(e.target.value);
              setMinSavePct(v);
              void apiSend("PATCH", "/api/industry/pricing/min-save-pct", { min_save_pct: v }).then(() =>
                loadTree(true)
              );
            }}
            className="h-6 px-1 text-[11px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
            title="自制推荐的最小省钱率门槛：低于此比例将推荐直接市场扫货省槽位"
          >
            <option value="0">&gt;0% 全自制</option>
            <option value="5">≥5% 推荐</option>
            <option value="10">≥10% 高毛利</option>
            <option value="15">≥15% 暴利件</option>
          </select>
          <select
            value={priceMode}
            onChange={(e) => onChangeMatPriceType(e.target.value as "tiered" | "sell" | "buy")}
            className="h-6 px-1.5 text-[11px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
            title="材料定价口径（与左侧主表实时同步）"
          >
            <option value="tiered">智能分级</option>
            <option value="sell">全卖单</option>
            <option value="buy">全买单</option>
          </select>
        </div>
      </div>

      {/* 内容区 */}
      <div className="flex-1 min-h-0 overflow-auto relative">
        {loading && !data ? (
          <div className="py-12 text-center text-[12px] text-[var(--text-secondary)]">正在测算分级成本与 BOM 决策树...</div>
        ) : tab === "decision" ? (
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
                      onClick={() => void handleApplyDecision([], true)}
                    >
                      只造成品
                    </RhineButton>
                  )}
                  <RhineButton
                    size="compact"
                    variant="primary"
                    disabled={applying}
                    onClick={() => void handleApplyDecision(data.recommended_make_ids, false)}
                  >
                    {applying ? "应用中..." : `采纳最优 (${data.recommended_make_ids.length}项)`}
                  </RhineButton>
                </div>
              </div>
            )}

            <div className="flex-1">
              {data ? renderNodeRows(data.tree) : null}
            </div>

            {isDirty && (
              <div className="sticky bottom-0 p-2 border-t border-[var(--primary)]/60 bg-[var(--bg-dark)] flex items-center justify-between gap-2">
                <span className="text-[11px] text-[var(--text-primary)]">
                  已修改拆解勾选：自制 {draftMakeIds.size} 项
                </span>
                <div className="flex items-center gap-1.5">
                  <RhineButton size="compact" onClick={() => setDraftMakeIds(new Set(data?.existing_make_ids || []))}>
                    还原
                  </RhineButton>
                  <RhineButton
                    size="compact"
                    variant="primary"
                    disabled={applying}
                    onClick={() => void handleApplyDecision([...draftMakeIds], true)}
                  >
                    {applying ? "应用中..." : "应用当前方案"}
                  </RhineButton>
                </div>
              </div>
            )}
          </div>
        ) : tab === "procurement" ? (
          <div className="p-2 space-y-2.5">
            {data && (
              <>
                {/* 挂买单 */}
                <div className="border border-[var(--border)] rounded-[2px] overflow-hidden">
                  <div className="px-2 py-1.5 bg-[var(--bg-dark)] flex items-center justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => setShowBuyGroup((v) => !v)}
                      className="text-[11px] font-medium text-sky-400 flex items-center gap-1"
                    >
                      <span>{showBuyGroup ? "▾" : "▸"}</span>
                      <span>挂买单（大宗原料）</span>
                      <span className="text-[var(--text-secondary)] font-normal">
                        {data.leaf_materials.buy_orders.length} 项 · {fmtIsk(data.leaf_materials.buy_total)}
                      </span>
                    </button>
                    <RhineButton size="compact" onClick={() => void copyLeafList(data.leaf_materials.buy_orders, "买单清单")}>
                      复制买单
                    </RhineButton>
                  </div>
                  {showBuyGroup && (
                    <div className="divide-y divide-[var(--border)]/60">
                      {data.leaf_materials.buy_orders.length === 0 ? (
                        <div className="px-2 py-3 text-[11px] text-[var(--text-secondary)] text-center">无买单材料</div>
                      ) : (
                        data.leaf_materials.buy_orders.map((m) => (
                          <div key={m.type_id} className="px-2 py-1 flex items-center justify-between gap-2 text-[11px]">
                            <div className="flex items-center gap-1.5 min-w-0 flex-1">
                              <ItemIcon typeId={m.type_id} size={16} />
                              <span className="truncate" title={m.name}>{m.name}</span>
                              {m.auto_promoted_sell && (
                                <span
                                  className="px-1 py-px rounded-[2px] text-[9px] bg-amber-500/15 text-amber-400 border border-amber-500/40 shrink-0"
                                  title={`${m.liquidity_reason || "卖单主导"}，已自动改按卖单计价`}
                                >
                                  卖单主导
                                </span>
                              )}
                              {m.sell_short && (
                                <span
                                  className="px-1 py-px rounded-[2px] text-[9px] bg-red-500/15 text-red-400 border border-red-500/40 shrink-0"
                                  title={`市场卖单挂量仅 ${fmtNum(m.sell_volume || 0)}`}
                                >
                                  盘口不足
                                </span>
                              )}
                            </div>
                            <div className="flex items-center gap-1.5 shrink-0 tabular-nums">
                              <span className={m.to_buy > 0 ? "text-[var(--text-primary)]" : "text-[var(--accent-green)]"}>
                                {m.to_buy > 0 ? fmtNum(Math.ceil(m.to_buy)) : "已足"}
                              </span>
                              {renderOrderBadge(m.type_id, m.order_type, m.is_override)}
                              <span className="w-[62px] text-right text-[var(--text-secondary)]">{fmtIsk(m.total)}</span>
                            </div>
                          </div>
                        ))
                      )}
                    </div>
                  )}
                </div>

                {/* 拖卖单 */}
                <div className="border border-[var(--border)] rounded-[2px] overflow-hidden">
                  <div className="px-2 py-1.5 bg-[var(--bg-dark)] flex items-center justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => setShowSellGroup((v) => !v)}
                      className="text-[11px] font-medium text-amber-400 flex items-center gap-1"
                    >
                      <span>{showSellGroup ? "▾" : "▸"}</span>
                      <span>拖卖单（非标/组件）</span>
                      <span className="text-[var(--text-secondary)] font-normal">
                        {data.leaf_materials.sell_orders.length} 项 · {fmtIsk(data.leaf_materials.sell_total)}
                      </span>
                    </button>
                    <RhineButton size="compact" onClick={() => void copyLeafList(data.leaf_materials.sell_orders, "卖单 Multibuy")}>
                      复制卖单
                    </RhineButton>
                  </div>
                  {showSellGroup && (
                    <div className="divide-y divide-[var(--border)]/60">
                      {data.leaf_materials.sell_orders.length === 0 ? (
                        <div className="px-2 py-3 text-[11px] text-[var(--text-secondary)] text-center">无卖单材料</div>
                      ) : (
                        data.leaf_materials.sell_orders.map((m) => (
                          <div key={m.type_id} className="px-2 py-1 flex items-center justify-between gap-2 text-[11px]">
                            <div className="flex items-center gap-1.5 min-w-0 flex-1">
                              <ItemIcon typeId={m.type_id} size={16} />
                              <span className="truncate" title={m.name}>{m.name}</span>
                              {m.auto_promoted_sell && (
                                <span
                                  className="px-1 py-px rounded-[2px] text-[9px] bg-amber-500/15 text-amber-400 border border-amber-500/40 shrink-0"
                                  title={`${m.liquidity_reason || "卖单主导"}，已自动改按卖单计价`}
                                >
                                  卖单主导
                                </span>
                              )}
                              {m.sell_short && (
                                <span
                                  className="px-1 py-px rounded-[2px] text-[9px] bg-red-500/15 text-red-400 border border-red-500/40 shrink-0"
                                  title={`市场卖单挂量仅 ${fmtNum(m.sell_volume || 0)}`}
                                >
                                  盘口不足
                                </span>
                              )}
                            </div>
                            <div className="flex items-center gap-1.5 shrink-0 tabular-nums">
                              <span className={m.to_buy > 0 ? "text-[var(--text-primary)]" : "text-[var(--accent-green)]"}>
                                {m.to_buy > 0 ? fmtNum(Math.ceil(m.to_buy)) : "已足"}
                              </span>
                              {renderOrderBadge(m.type_id, m.order_type, m.is_override)}
                              <span className="w-[62px] text-right text-[var(--text-secondary)]">{fmtIsk(m.total)}</span>
                            </div>
                          </div>
                        ))
                      )}
                    </div>
                  )}
                </div>

                {/* 缺蓝图提示 */}
                {data.missing_blueprints.length > 0 && (
                  <div className="p-2 border border-[var(--accent-yellow)]/50 bg-[var(--accent-yellow)]/10 rounded-[2px] text-[11px]">
                    <div className="font-medium text-[var(--accent-yellow)] mb-1">
                      缺少蓝图（{data.missing_blueprints.length} 项自制组件）
                    </div>
                    <div className="space-y-0.5 text-[var(--text-secondary)]">
                      {data.missing_blueprints.map((bp) => (
                        <div key={bp.type_id} className="flex justify-between">
                          <span className="truncate">{bp.name}</span>
                          <span className="tabular-nums shrink-0">需 {fmtNum(bp.runs_needed)} 流程</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </>
            )}
          </div>
        ) : (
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
                  onChange={(e) => setRunsDraft(e.target.value)}
                />
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-[var(--text-secondary)]">并行产线 (parallels)</span>
                <RhineInput
                  type="number"
                  min={1}
                  disabled={["in_progress", "running"].includes((plan.status || "").toLowerCase())}
                  value={parallelsDraft}
                  onChange={(e) => setParallelsDraft(e.target.value)}
                />
              </label>
            </div>
            <label className="block space-y-1">
              <span className="text-[11px] text-[var(--text-secondary)]">执行角色</span>
              <RhineInput value={charDraft} onChange={(e) => setCharDraft(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <span className="text-[11px] text-[var(--text-secondary)]">制造设施</span>
              <RhineInput value={facilityDraft} onChange={(e) => setFacilityDraft(e.target.value)} />
            </label>
            <label className="block space-y-1">
              <span className="text-[11px] text-[var(--text-secondary)]">备注</span>
              <RhineInput value={notesDraft} onChange={(e) => setNotesDraft(e.target.value)} />
            </label>
            <div className="flex justify-end">
              <RhineButton variant="primary" size="compact" disabled={savingParams} onClick={() => void handleSaveParams()}>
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
        )}
      </div>
    </aside>
  );
};
