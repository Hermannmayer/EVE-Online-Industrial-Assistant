/** 单计划决策工作台的状态与动作：决策树加载、买/卖单切换、方案应用、缺料复制与参数保存。 */

import { useCallback, useEffect, useState } from "react";
import type React from "react";
import { apiGet, apiSend } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import { useShellStore } from "../../../stores/useShellStore";
import type {
  DecisionTreeResponse,
  ExpandedInline,
  LeafMaterial,
  WorkbenchPlanSummary,
} from "../types";

interface Params {
  plan: WorkbenchPlanSummary | null;
  matPriceType: "tiered" | "sell" | "buy";
  onRefreshPlans: () => void;
  onPatchPlan: (planId: number, patch: Record<string, unknown>) => Promise<void>;
  onStartPlan: (planId: number) => Promise<void>;
  onRevertPlan: (planId: number) => Promise<void>;
  onCompletePlan: (planId: number) => void;
  autoExpandBpSeq?: number;
}

export function usePlanWorkbench({
  plan,
  matPriceType,
  onRefreshPlans,
  onPatchPlan,
  onStartPlan,
  onRevertPlan,
  onCompletePlan,
  autoExpandBpSeq,
}: Params) {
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
  const [expandedInline, setExpandedInline] = useState<ExpandedInline | null>(null);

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
    if (!data || !plan) return;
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

  const toggleInline = (planId: number, kind: "schedule" | "bp") => {
    setExpandedInline(
      expandedInline?.planId === planId && expandedInline.kind === kind ? null : { planId, kind }
    );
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
    if (!plan) return;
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

  const handleStartPlan = (planId: number) => {
    void onStartPlan(planId).then(() => loadTree(true));
  };

  const handleRevertPlan = (planId: number) => {
    void onRevertPlan(planId).then(() => loadTree(true));
  };

  const handleAskAi = () => {
    if (!plan) return;
    const planName = String(plan.product_name || plan.bp_name || `#${plan.id}`);
    addAiContextPill({
      id: `plan:${plan.id}`,
      label: `计划 #${plan.id} ${planName}`,
      type: "plan",
      data: { plan_id: plan.id, product_type_id: plan.product_type_id, name: planName },
    });
    askAi(`请分析生产计划 #${plan.id}（${planName}）的分级买/卖单成本与最优自制/外购拆解方案。`);
  };

  const handleChangeMinSavePct = (v: number) => {
    setMinSavePct(v);
    void apiSend("PATCH", "/api/industry/pricing/min-save-pct", { min_save_pct: v }).then(() =>
      loadTree(true)
    );
  };

  const scOut = data?.scenarios.all_outsource;
  const scCur = data?.scenarios.current_plan;
  const scOpt = data?.scenarios.optimal_plan;

  return {
    tab,
    setTab,
    priceMode,
    minSavePct,
    handleChangeMinSavePct,
    loading,
    applying,
    data,
    draftMakeIds,
    setDraftMakeIds,
    collapsedIds,
    showBuyGroup,
    setShowBuyGroup,
    showSellGroup,
    setShowSellGroup,
    runsDraft,
    setRunsDraft,
    parallelsDraft,
    setParallelsDraft,
    charDraft,
    setCharDraft,
    facilityDraft,
    setFacilityDraft,
    notesDraft,
    setNotesDraft,
    savingParams,
    expandedInline,
    setExpandedInline,
    isChild,
    isDirty,
    scOut,
    scCur,
    scOpt,
    loadTree,
    handleToggleOrderType,
    handleApplyDecision,
    toggleDraftMake,
    toggleCollapseNode,
    toggleInline,
    copyLeafList,
    handleSaveParams,
    handleStartPlan,
    handleRevertPlan,
    handleAskAi,
    onCompletePlan,
    pushToast,
    onRefreshPlans,
  };
}
