/** 单计划决策工作台的状态与动作：决策树加载、买/卖单切换、方案应用、缺料复制与参数保存。 */

import { useCallback, useEffect, useRef, useState } from "react";
import type React from "react";
import { useTranslation } from "react-i18next";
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
  const { t } = useTranslation();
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

  const treeReqRef = useRef(0);
  const loadTree = useCallback(
    async (silent = false) => {
      const reqId = ++treeReqRef.current;
      if (!plan) {
        setData(null);
        setDraftMakeIds(new Set());
        if (!silent) setLoading(false);
        return;
      }
      if (!silent) setLoading(true);
      try {
        const res = await apiGet<DecisionTreeResponse>(
          `/api/industry/plans/${plan.id}/decision-tree?price_mode=${priceMode}`
        );
        if (reqId !== treeReqRef.current) return;
        setData(res);
        if (typeof res.min_save_pct === "number") {
          setMinSavePct(res.min_save_pct);
        }
        setDraftMakeIds(new Set(res.existing_make_ids || []));
      } catch (err) {
        if (reqId === treeReqRef.current && !silent) {
          pushToast(t("industry.workbench.loadFailed"), String(err), "error");
        }
      } finally {
        if (reqId === treeReqRef.current && !silent) setLoading(false);
      }
    },
    [plan, priceMode, pushToast, t]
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
        resetAuto
          ? t("industry.workbench.orderReset")
          : t("industry.workbench.orderSwitched", {
              type: t(nextType === "buy" ? "industry.priceType.buy" : "industry.priceType.sell"),
            }),
        resetAuto
          ? t("industry.workbench.orderResetMsg", { id: typeId })
          : isOverride
          ? t("industry.workbench.overrideUpdated")
          : t("industry.workbench.overrideSaved"),
        "info"
      );
    } catch (err) {
      pushToast(t("industry.workbench.orderSwitchFailed"), String(err), "error");
    }
  };

  const handleApplyDecision = async (makeIds: number[], isManual: boolean) => {
    if (!data || !plan) return;
    if (isChild) {
      pushToast(
        t("industry.actions.notice"),
        t("industry.workbench.switchToMotherFirst"),
        "info"
      );
      return;
    }
    setApplying(true);
    try {
      await apiSend("POST", `/api/industry/plans/${plan.id}/decision-apply`, {
        make_type_ids: makeIds,
        is_manual: isManual,
      });
      pushToast(
        isManual ? t("industry.workbench.manualApplied") : t("industry.workbench.optimalApplied"),
        `${t("industry.workbench.appliedMsg", { count: makeIds.length })}${
          isManual ? t("industry.workbench.manualSkip") : ""
        }`,
        "success"
      );
      await loadTree(true);
      onRefreshPlans();
    } catch (err) {
      pushToast(t("industry.workbench.applyFailed"), String(err), "error");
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
      pushToast(t("industry.workbench.nothingToCopy"), t("industry.workbench.copyNothing", { label }), "info");
      return;
    }
    const text = buyable.map((x) => `${x.name} ${Math.ceil(x.to_buy)}`).join("\n");
    await copyToClipboard(text);
    pushToast(
      t("industry.workbench.copied", { label }),
      t("industry.workbench.copiedMsg", { count: buyable.length }),
      "success"
    );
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
      label: t("industry.workbench.aiPillLabel", { id: plan.id, name: planName }),
      type: "plan",
      data: { plan_id: plan.id, product_type_id: plan.product_type_id, name: planName },
    });
    askAi(t("industry.workbench.askAiPrompt", { id: plan.id, name: planName }));
  };

  const handleChangeMinSavePct = (v: number) => {
    const prev = minSavePct;
    setMinSavePct(v);
    void apiSend("PATCH", "/api/industry/pricing/min-save-pct", { min_save_pct: v })
      .then(() => loadTree(true))
      .catch((err) => {
        setMinSavePct(prev);
        pushToast(t("industry.workbench.loadFailed"), String(err), "error");
      });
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
