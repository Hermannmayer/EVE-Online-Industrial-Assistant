/**
 * 仓库管理页操作 Hook：弹窗/抽屉状态、库存与蓝图变更请求、导入、规划与菜单入口。
 */

import { useState } from "react";
import { apiGet, apiSend, fmtNum } from "../../../lib/api";
import {
  getHangarDisplayLabel,
  type BlueprintPlanActivity,
  type HangarOption,
  type HangarPickItem,
} from "../../../components/dialogs/StorageDialogs";
import { useShellStore } from "../../../stores/useShellStore";
import {
  bpDisplayName,
  itemDisplayName,
  type BatchCostItem,
  type BlueprintEditMode,
  type BlueprintRow,
  type ImportMode,
  type InventoryItemRow,
} from "../types";
import type { StorageData } from "./useStorageData";

export function useStorageActions(data: StorageData) {
  const {
    activeTab,
    hangarId,
    hangars,
    currentHangarLabel,
    priceSettings,
    filteredBlueprints,
    loadItems,
    loadBlueprints,
    loadHangars,
  } = data;

  const pushToast = useShellStore((s) => s.pushToast);
  const openDialog = useShellStore((s) => s.openDialog);

  const [drawerExpanded, setDrawerExpanded] = useState(false);

  const [importOpen, setImportOpen] = useState(false);
  const [importMode, setImportMode] = useState<ImportMode>("full");
  const [walletImportOpen, setWalletImportOpen] = useState(false);
  const [coverageOpen, setCoverageOpen] = useState(false);
  const [bpImportOpen, setBpImportOpen] = useState(false);
  const [clearBpOpen, setClearBpOpen] = useState(false);
  const [clearingBps, setClearingBps] = useState(false);

  const [batchCostItems, setBatchCostItems] = useState<BatchCostItem[]>([]);
  const [batchCostOpen, setBatchCostOpen] = useState(false);

  const [pickSourceHangar, setPickSourceHangar] = useState<HangarOption | null>(null);
  const [pickSourceSelectOpen, setPickSourceSelectOpen] = useState(false);

  const [planBp, setPlanBp] = useState<Record<string, unknown> | null>(null);
  const [planActivity, setPlanActivity] = useState<BlueprintPlanActivity>("manufacturing");
  const [planOpen, setPlanOpen] = useState(false);

  const [editQtyRow, setEditQtyRow] = useState<InventoryItemRow | null>(null);
  const [editQtyVal, setEditQtyVal] = useState(0);

  const [editBpTargets, setEditBpTargets] = useState<BlueprintRow[]>([]);
  const [editBpMode, setEditBpMode] = useState<BlueprintEditMode | null>(null);
  const [bpMe, setBpMe] = useState(0);
  const [bpTe, setBpTe] = useState(0);
  const [bpRuns, setBpRuns] = useState(1);
  const [bpCostRun, setBpCostRun] = useState(0);
  const [bpTargetHangar, setBpTargetHangar] = useState(0);

  const [researchTarget, setResearchTarget] = useState<BlueprintRow | null>(null);

  const handleOpenImport = (mode: ImportMode) => {
    if (hangars.length === 0) {
      pushToast("暂无可用机库", "请先点击「管理机库」新建机库", "warning");
      return;
    }
    setImportMode(mode);
    setImportOpen(true);
  };

  const openWalletImport = () => setWalletImportOpen(true);

  const openCoverage = () => setCoverageOpen(true);

  const handleSaveQty = async () => {
    if (!editQtyRow) return;
    const qty = Math.max(0, Math.round(editQtyVal));
    try {
      await apiSend("PATCH", `/api/inventory/items/${editQtyRow.id}`, { quantity: qty });
      pushToast("已修改数量", `${itemDisplayName(editQtyRow)} → ${fmtNum(qty)}`, "success");
      setEditQtyRow(null);
      await loadItems(hangarId);
    } catch (err) {
      pushToast("修改数量失败", String(err), "error");
    }
  };

  const handleDeleteItems = async (rows: InventoryItemRow[]) => {
    const ids = rows.map((r) => r.id).filter((id) => id > 0);
    if (!ids.length) return;
    try {
      if (ids.length === 1) {
        await apiSend("DELETE", `/api/inventory/items/${ids[0]}`);
      } else {
        await apiSend("POST", "/api/inventory/items/batch-delete", { item_ids: ids });
      }
      pushToast("已删除库存", ids.length === 1 ? itemDisplayName(rows[0]) : `已删除 ${ids.length} 项`, "success");
      await loadItems(hangarId);
    } catch (err) {
      pushToast("删除失败", String(err), "error");
    }
  };

  const handleMoveItems = async (rows: InventoryItemRow[], targetHangarId: number) => {
    const ids = rows.map((r) => r.id).filter((id) => id > 0);
    if (!ids.length) return;
    const target = hangars.find((h) => h.id === targetHangarId);
    try {
      await apiSend("POST", "/api/inventory/items/batch-move", {
        item_ids: ids,
        target_hangar_id: targetHangarId,
      });
      pushToast(
        "已移动机库",
        `已移动 ${ids.length} 项 → ${target ? getHangarDisplayLabel(target) : targetHangarId}`,
        "success"
      );
      await loadItems(hangarId);
    } catch (err) {
      pushToast("移动失败", String(err), "error");
    }
  };

  const handlePickConfirm = async (picked: HangarPickItem[]) => {
    const destId = hangarId ?? hangars[0]?.id;
    if (!destId || picked.length === 0) return;
    try {
      await apiSend("POST", "/api/inventory/items/batch-move", {
        item_ids: picked.map((p) => p.id),
        target_hangar_id: destId,
      });
      pushToast("已从其他机库移入", `已移入 ${picked.length} 项到 ${currentHangarLabel}`, "success");
      setPickSourceHangar(null);
      await loadItems(hangarId);
    } catch (err) {
      pushToast("移入失败", String(err), "error");
    }
  };

  const handleAddWatchlist = async (row: InventoryItemRow) => {
    try {
      await apiSend("POST", "/api/pulse/watchlist", {
        type_id: row.type_id,
        region: priceSettings.prod_hub || "Jita",
        note: `源自机库：${row.hangar_name || currentHangarLabel}`,
      });
      pushToast("已加入关注", `${itemDisplayName(row)} (${priceSettings.prod_hub || "Jita"})`, "success");
    } catch (err) {
      pushToast("加入关注失败", String(err), "error");
    }
  };

  const openBatchCost = (targets: InventoryItemRow[]) => {
    const list = targets
      .map((r) => ({
        id: r.id,
        type_id: r.type_id,
        name: itemDisplayName(r),
        cost_price: Number(r.cost_price ?? 0),
      }))
      .filter((x) => x.id > 0);
    if (!list.length) {
      pushToast("无有效记录", "请先选择至少一条库存记录", "warning");
      return;
    }
    setBatchCostItems(list);
    setBatchCostOpen(true);
  };

  const handleDeleteBlueprints = async (rows: BlueprintRow[]) => {
    const ids = rows.map((r) => r.id).filter((id) => id > 0);
    if (!ids.length) return;
    try {
      if (ids.length === 1) {
        await apiSend("DELETE", `/api/inventory/blueprints/${ids[0]}`);
      } else {
        await apiSend("POST", "/api/inventory/blueprints/batch-delete", { blueprint_ids: ids });
      }
      pushToast("已删除蓝图", ids.length === 1 ? bpDisplayName(rows[0]) : `已删除 ${ids.length} 张蓝图`, "success");
      await loadBlueprints(hangarId);
    } catch (err) {
      pushToast("删除蓝图失败", String(err), "error");
    }
  };

  const handleClearHangarBlueprints = async () => {
    if (hangarId === null) return;
    setClearingBps(true);
    try {
      const res = await apiGet<{ items?: BlueprintRow[] }>(`/api/inventory/blueprints?hangar_id=${hangarId}`);
      const ids = (Array.isArray(res.items) ? res.items : []).map((r) => r.id).filter((id) => id > 0);
      if (ids.length === 0) {
        pushToast("当前机库无蓝图", `${currentHangarLabel} 已经是空的`, "info");
        setClearBpOpen(false);
        return;
      }
      const delRes = await apiSend<{ deleted?: number }>("POST", "/api/inventory/blueprints/batch-delete", {
        blueprint_ids: ids,
      });
      pushToast("已清空机库蓝图", `共删除 ${Number(delRes.deleted ?? ids.length)} 张蓝图`, "success");
      setClearBpOpen(false);
      await loadBlueprints(hangarId);
    } catch (err) {
      pushToast("清空机库蓝图失败", String(err), "error");
    } finally {
      setClearingBps(false);
    }
  };

  const handleAutoFillCost = async (rows: BlueprintRow[]) => {
    const candidates = rows.filter((r) => !r.is_bpo && (r.tech_level_num === 2 || r.tech_level_num === 3));
    if (!candidates.length) {
      pushToast("无可填充蓝图", "未找到 T2/T3 蓝图拷贝（BPC）；原图与 T1 不支持发明期望成本填充", "warning");
      return;
    }
    try {
      const res = await apiSend<{ updated?: number; skipped?: number }>(
        "POST",
        "/api/inventory/blueprints/auto-fill-cost",
        { blueprint_ids: candidates.map((c) => c.id) }
      );
      pushToast(
        "自动填充完成",
        `已更新 ${res.updated ?? 0} 张 T2/T3 BPC 蓝图成本${res.skipped ? `，跳过 ${res.skipped} 张` : ""}`,
        "success"
      );
      await loadBlueprints(hangarId);
    } catch (err) {
      pushToast("自动填充失败", String(err), "error");
    }
  };

  const handleBatchAddToManufacturingPlan = async (rows: BlueprintRow[]) => {
    const ids = rows.map((r) => r.id).filter((id) => id > 0);
    if (!ids.length) return;
    try {
      const res = await apiSend<{ groups?: number; blueprint_count?: number; skipped?: number }>(
        "POST",
        "/api/inventory/blueprints/add-to-plan",
        { blueprint_ids: ids }
      );
      pushToast(
        "已加入制造规划",
        `合并为 ${res.groups ?? 0} 条计划（${res.blueprint_count ?? ids.length} 张蓝图）${res.skipped ? `，跳过 ${res.skipped} 张` : ""}`,
        "success"
      );
      await loadBlueprints(hangarId);
    } catch (err) {
      pushToast("加入制造规划失败", String(err), "error");
    }
  };

  const openBpEdit = (
    rows: BlueprintRow[],
    mode: BlueprintEditMode
  ) => {
    if (!rows.length) return;
    const first = rows[0];
    setEditBpTargets(rows);
    setEditBpMode(mode);
    setBpMe(Number(first.me_level ?? first.me ?? 0));
    setBpTe(Number(first.te_level ?? first.te ?? 0));
    setBpRuns(first.is_bpo ? 0 : Math.max(1, Number(first.runs ?? 1)));
    setBpCostRun(Number(first.cost_per_run ?? 0));
    setBpTargetHangar(Number(first.hangar_id ?? hangars[0]?.id ?? 0));
  };

  const handleSaveBpEdit = async () => {
    if (!editBpMode || !editBpTargets.length) return;
    const ids = editBpTargets.map((r) => r.id);
    const hasBpo = editBpTargets.some((r) => r.is_bpo);
    const hasBpc = editBpTargets.some((r) => !r.is_bpo);

    if ((editBpMode === "full" || editBpMode === "runs") && editBpTargets.length === 1) {
      if (hasBpo && bpRuns < 0) {
        pushToast("参数无效", "原图（BPO）流程数不能为负数", "warning");
        return;
      }
      if (hasBpc && bpRuns < 1) {
        pushToast("参数无效", "拷贝图（BPC）流程数必须大于等于 1", "warning");
        return;
      }
    }

    try {
      if (editBpMode === "hangar") {
        if (!bpTargetHangar) return;
        await apiSend("POST", "/api/inventory/blueprints/batch-move", {
          blueprint_ids: ids,
          target_hangar_id: bpTargetHangar,
        });
      } else if (ids.length === 1) {
        const body: Record<string, unknown> = {};
        if (editBpMode === "full" || editBpMode === "levels") {
          body.me_level = Math.max(0, Math.min(10, Math.round(bpMe)));
          body.te_level = Math.max(0, Math.min(20, Math.round(bpTe)));
        }
        if (editBpMode === "full" || editBpMode === "runs") {
          body.runs = hasBpo ? 0 : Math.max(1, Math.round(bpRuns));
        }
        if (editBpMode === "full" || editBpMode === "cost") {
          body.cost_per_run = Math.max(0, Number(bpCostRun) || 0);
        }
        if (editBpMode === "full" && bpTargetHangar) {
          body.hangar_id = bpTargetHangar;
        }
        await apiSend("PATCH", `/api/inventory/blueprints/${ids[0]}`, body);
      } else {
        const body: Record<string, unknown> = { blueprint_ids: ids };
        if (editBpMode === "full" || editBpMode === "levels") {
          body.me_level = Math.max(0, Math.min(10, Math.round(bpMe)));
          body.te_level = Math.max(0, Math.min(20, Math.round(bpTe)));
        }
        if (editBpMode === "runs") {
          body.runs = Math.max(hasBpc ? 1 : 0, Math.round(bpRuns));
        }
        if (editBpMode === "full" || editBpMode === "cost") {
          body.cost_per_run = Math.max(0, Number(bpCostRun) || 0);
        }
        await apiSend("POST", "/api/inventory/blueprints/batch-update", body);
        if (editBpMode === "full" && bpTargetHangar) {
          await apiSend("POST", "/api/inventory/blueprints/batch-move", {
            blueprint_ids: ids,
            target_hangar_id: bpTargetHangar,
          });
        }
      }
      pushToast("蓝图已更新", ids.length === 1 ? bpDisplayName(editBpTargets[0]) : `已更新 ${ids.length} 张蓝图`, "success");
      setEditBpMode(null);
      setEditBpTargets([]);
      await loadBlueprints(hangarId);
    } catch (err) {
      pushToast("更新蓝图失败", String(err), "error");
    }
  };

  const openBlueprintPlan = (row: BlueprintRow, activity: BlueprintPlanActivity) => {
    setPlanBp({ ...row });
    setPlanActivity(activity);
    setPlanOpen(true);
  };

  const handleRefreshAll = () => {
    void loadHangars();
    void loadItems(hangarId);
    void loadBlueprints(hangarId);
  };

  const openHangarSettings = () => openDialog("hangar-settings");

  const openBpImport = () => setBpImportOpen(true);

  const refreshBlueprints = () => {
    void loadBlueprints(hangarId);
  };

  const openClearBp = () => setClearBpOpen(true);

  const handleAutoFillFiltered = () => {
    void handleAutoFillCost(filteredBlueprints);
  };

  const handleItemsApplied = () => {
    void loadItems(hangarId);
  };

  const handleBlueprintImportApplied = (count: number) => {
    pushToast("蓝图导入完成", `已变动 ${count} 张蓝图`, "success");
    void loadBlueprints(hangarId);
  };

  const handleBlueprintImportError = (message: string) => {
    pushToast("蓝图导入失败", message, "error");
  };

  const handlePlanCreated = () => {
    void loadBlueprints(hangarId);
  };

  const handleDrawerToggle = () => setDrawerExpanded((v) => !v);

  const handleDrawerRefresh = () => {
    if (activeTab === "items") void loadItems(hangarId);
    else void loadBlueprints(hangarId);
  };

  const handlePickSourceSelect = (hangar: HangarOption) => {
    setPickSourceSelectOpen(false);
    setPickSourceHangar(hangar);
  };

  return {
    drawerExpanded,
    handleDrawerToggle,
    handleDrawerRefresh,
    importOpen,
    setImportOpen,
    importMode,
    walletImportOpen,
    setWalletImportOpen,
    coverageOpen,
    setCoverageOpen,
    bpImportOpen,
    setBpImportOpen,
    clearBpOpen,
    setClearBpOpen,
    clearingBps,
    batchCostItems,
    batchCostOpen,
    setBatchCostOpen,
    pickSourceHangar,
    setPickSourceHangar,
    pickSourceSelectOpen,
    setPickSourceSelectOpen,
    planBp,
    planActivity,
    planOpen,
    setPlanOpen,
    editQtyRow,
    setEditQtyRow,
    editQtyVal,
    setEditQtyVal,
    editBpTargets,
    setEditBpTargets,
    editBpMode,
    setEditBpMode,
    bpMe,
    setBpMe,
    bpTe,
    setBpTe,
    bpRuns,
    setBpRuns,
    bpCostRun,
    setBpCostRun,
    bpTargetHangar,
    setBpTargetHangar,
    researchTarget,
    setResearchTarget,
    handleOpenImport,
    openWalletImport,
    openCoverage,
    handleSaveQty,
    handleDeleteItems,
    handleMoveItems,
    handlePickConfirm,
    handleAddWatchlist,
    openBatchCost,
    handleDeleteBlueprints,
    handleClearHangarBlueprints,
    handleAutoFillCost,
    handleBatchAddToManufacturingPlan,
    openBpEdit,
    handleSaveBpEdit,
    openBlueprintPlan,
    handleRefreshAll,
    openHangarSettings,
    openBpImport,
    refreshBlueprints,
    openClearBp,
    handleAutoFillFiltered,
    handleItemsApplied,
    handleBlueprintImportApplied,
    handleBlueprintImportError,
    handlePlanCreated,
    handlePickSourceSelect,
  };
}

export type StorageActions = ReturnType<typeof useStorageActions>;
