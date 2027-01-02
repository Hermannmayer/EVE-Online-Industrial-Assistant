/**
 * 仓库管理页操作 Hook：弹窗/抽屉状态、库存与蓝图变更请求、导入、规划与菜单入口。
 */

import { useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend, fmtNum } from "../../../lib/api";
import { fetchCached, STALE_TIME } from "../../../lib/queryClient";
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
  const { t } = useTranslation();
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
  const [esiImportOpen, setEsiImportOpen] = useState(false);
  const [esiImportKind, setEsiImportKind] = useState<"items" | "blueprints">("items");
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
      pushToast(
        t("storage.toasts.noHangarTitle"),
        t("storage.toasts.noHangarMsg"),
        "warning"
      );
      return;
    }
    setImportMode(mode);
    setImportOpen(true);
  };

  const openWalletImport = () => setWalletImportOpen(true);

  const openEsiImport = (kind: "items" | "blueprints") => {
    setEsiImportKind(kind);
    setEsiImportOpen(true);
  };

  const openCoverage = () => setCoverageOpen(true);

  const handleSaveQty = async () => {
    if (!editQtyRow) return;
    if (!Number.isFinite(editQtyVal) || editQtyVal < 0) {
      pushToast(t("storage.toasts.invalidParams"), t("storage.toasts.invalidNumberInput"), "warning");
      return;
    }
    const qty = Math.max(0, Math.round(editQtyVal));
    try {
      await apiSend("PATCH", `/api/inventory/items/${editQtyRow.id}`, { quantity: qty });
      pushToast(
        t("storage.toasts.qtyUpdated"),
        t("storage.toasts.qtyUpdatedMsg", {
          name: itemDisplayName(editQtyRow),
          qty: fmtNum(qty),
        }),
        "success"
      );
      setEditQtyRow(null);
      await loadItems(hangarId);
    } catch (err) {
      pushToast(t("storage.toasts.qtyUpdateFailed"), String(err), "error");
    }
  };

  const handleDeleteItems = async (rows: InventoryItemRow[]) => {
    const ids = rows.map((r) => r.id).filter((id) => id > 0);
    if (!ids.length) return;
    const ok = await useShellStore.getState().openConfirm({
      title: t("storage.toasts.confirmDeleteItemsTitle"),
      message:
        ids.length === 1
          ? t("storage.toasts.confirmDeleteItemMsg", { name: itemDisplayName(rows[0]) })
          : t("storage.toasts.confirmDeleteItemsMsg", { count: ids.length }),
      danger: true,
    });
    if (!ok) return;
    try {
      if (ids.length === 1) {
        await apiSend("DELETE", `/api/inventory/items/${ids[0]}`);
      } else {
        await apiSend("POST", "/api/inventory/items/batch-delete", { item_ids: ids });
      }
      pushToast(
        t("storage.toasts.itemsDeleted"),
        ids.length === 1
          ? itemDisplayName(rows[0])
          : t("storage.toasts.itemsDeletedMsg", { count: ids.length }),
        "success"
      );
      await loadItems(hangarId);
    } catch (err) {
      pushToast(t("storage.toasts.deleteFailed"), String(err), "error");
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
        t("storage.toasts.movedTitle"),
        t("storage.toasts.movedMsg", {
          count: ids.length,
          hangar: target ? getHangarDisplayLabel(target) : targetHangarId,
        }),
        "success"
      );
      await loadItems(hangarId);
    } catch (err) {
      pushToast(t("storage.toasts.moveFailed"), String(err), "error");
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
      pushToast(
        t("storage.toasts.pickedTitle"),
        t("storage.toasts.pickedMsg", {
          count: picked.length,
          hangar: currentHangarLabel,
        }),
        "success"
      );
      setPickSourceHangar(null);
      await loadItems(hangarId);
    } catch (err) {
      pushToast(t("storage.toasts.pickFailed"), String(err), "error");
    }
  };

  const handleAddWatchlist = async (row: InventoryItemRow) => {
    try {
      await apiSend("POST", "/api/pulse/watchlist", {
        type_id: row.type_id,
        region: priceSettings.prod_hub || "Jita",
        note: t("storage.watchlistNote", { hangar: row.hangar_name || currentHangarLabel }),
      });
      pushToast(
        t("storage.toasts.watchAdded"),
        `${itemDisplayName(row)} (${priceSettings.prod_hub || "Jita"})`,
        "success"
      );
    } catch (err) {
      pushToast(t("storage.toasts.watchAddFailed"), String(err), "error");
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
      pushToast(
        t("storage.toasts.noRecordsTitle"),
        t("storage.toasts.noRecordsMsg"),
        "warning"
      );
      return;
    }
    setBatchCostItems(list);
    setBatchCostOpen(true);
  };

  const handleDeleteBlueprints = async (rows: BlueprintRow[]) => {
    const ids = rows.map((r) => r.id).filter((id) => id > 0);
    if (!ids.length) return;
    const ok = await useShellStore.getState().openConfirm({
      title: t("storage.toasts.confirmDeleteBlueprintsTitle"),
      message:
        ids.length === 1
          ? t("storage.toasts.confirmDeleteBlueprintMsg", { name: bpDisplayName(rows[0]) })
          : t("storage.toasts.confirmDeleteBlueprintsMsg", { count: ids.length }),
      danger: true,
    });
    if (!ok) return;
    try {
      if (ids.length === 1) {
        await apiSend("DELETE", `/api/inventory/blueprints/${ids[0]}`);
      } else {
        await apiSend("POST", "/api/inventory/blueprints/batch-delete", { blueprint_ids: ids });
      }
      pushToast(
        t("storage.toasts.blueprintsDeleted"),
        ids.length === 1
          ? bpDisplayName(rows[0])
          : t("storage.toasts.blueprintsDeletedMsg", { count: ids.length }),
        "success"
      );
      await loadBlueprints(hangarId);
    } catch (err) {
      pushToast(t("storage.toasts.blueprintDeleteFailed"), String(err), "error");
    }
  };

  const handleClearHangarBlueprints = async () => {
    if (hangarId === null) return;
    setClearingBps(true);
    try {
      const res = await fetchCached(
        ["inventory", "blueprints", `hangar_id=${hangarId}`],
        () => apiGet<{ items?: BlueprintRow[] }>(`/api/inventory/blueprints?hangar_id=${hangarId}`),
        STALE_TIME.PLANS,
        true
      );
      const ids = (Array.isArray(res.items) ? res.items : []).map((r) => r.id).filter((id) => id > 0);
      if (ids.length === 0) {
        pushToast(
          t("storage.toasts.noBlueprintsTitle"),
          t("storage.toasts.noBlueprintsMsg", { hangar: currentHangarLabel }),
          "info"
        );
        setClearBpOpen(false);
        return;
      }
      const delRes = await apiSend<{ deleted?: number }>("POST", "/api/inventory/blueprints/batch-delete", {
        blueprint_ids: ids,
      });
      pushToast(
        t("storage.toasts.blueprintsCleared"),
        t("storage.toasts.blueprintsClearedMsg", {
          count: Number(delRes.deleted ?? ids.length),
        }),
        "success"
      );
      setClearBpOpen(false);
      await loadBlueprints(hangarId);
    } catch (err) {
      pushToast(t("storage.toasts.blueprintClearFailed"), String(err), "error");
    } finally {
      setClearingBps(false);
    }
  };

  const handleAutoFillCost = async (rows: BlueprintRow[]) => {
    const candidates = rows.filter((r) => !r.is_bpo && (r.tech_level_num === 2 || r.tech_level_num === 3));
    if (!candidates.length) {
      pushToast(
        t("storage.toasts.noFillableTitle"),
        t("storage.toasts.noFillableMsg"),
        "warning"
      );
      return;
    }
    try {
      const res = await apiSend<{ updated?: number; skipped?: number }>(
        "POST",
        "/api/inventory/blueprints/auto-fill-cost",
        { blueprint_ids: candidates.map((c) => c.id) }
      );
      pushToast(
        t("storage.toasts.autoFillDone"),
        t("storage.toasts.autoFillDoneMsg", {
          updated: res.updated ?? 0,
          skipped: res.skipped
            ? t("storage.toasts.skippedSuffix", { count: res.skipped })
            : "",
        }),
        "success"
      );
      await loadBlueprints(hangarId);
    } catch (err) {
      pushToast(t("storage.toasts.autoFillFailed"), String(err), "error");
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
        t("storage.toasts.addedToPlan"),
        t("storage.toasts.addedToPlanMsg", {
          groups: res.groups ?? 0,
          blueprints: res.blueprint_count ?? ids.length,
          skipped: res.skipped
            ? t("storage.toasts.skippedSuffix", { count: res.skipped })
            : "",
        }),
        "success"
      );
      await loadBlueprints(hangarId);
    } catch (err) {
      pushToast(t("storage.toasts.addToPlanFailed"), String(err), "error");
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
    const bpcTargets = editBpTargets.filter((r) => !r.is_bpo);
    const hasBpo = editBpTargets.some((r) => r.is_bpo);
    const hasBpc = bpcTargets.length > 0;

    if ((editBpMode === "full" || editBpMode === "levels") && (!Number.isFinite(bpMe) || !Number.isFinite(bpTe))) {
      pushToast(t("storage.toasts.invalidParams"), t("storage.toasts.invalidNumberInput"), "warning");
      return;
    }
    if ((editBpMode === "full" || editBpMode === "cost") && (!Number.isFinite(bpCostRun) || bpCostRun < 0)) {
      pushToast(t("storage.toasts.invalidParams"), t("storage.toasts.invalidNumberInput"), "warning");
      return;
    }
    if ((editBpMode === "full" || editBpMode === "runs") && editBpTargets.length === 1) {
      if (!Number.isFinite(bpRuns)) {
        pushToast(t("storage.toasts.invalidParams"), t("storage.toasts.invalidNumberInput"), "warning");
        return;
      }
      if (hasBpo && bpRuns < 0) {
        pushToast(
          t("storage.toasts.invalidParams"),
          t("storage.toasts.bpoRunsNegative"),
          "warning"
        );
        return;
      }
      if (hasBpc && bpRuns < 1) {
        pushToast(
          t("storage.toasts.invalidParams"),
          t("storage.toasts.bpcRunsMinimum"),
          "warning"
        );
        return;
      }
    }
    if (editBpMode === "runs" && editBpTargets.length > 1) {
      if (bpcTargets.length === 0) {
        pushToast(t("storage.toasts.invalidParams"), t("storage.toasts.bpRunsNoBpc"), "warning");
        return;
      }
      if (!Number.isFinite(bpRuns) || bpRuns < 1) {
        pushToast(t("storage.toasts.invalidParams"), t("storage.toasts.bpcRunsMinimum"), "warning");
        return;
      }
    }

    let partialMutated = false;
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
        const targetIds = editBpMode === "runs" ? bpcTargets.map((r) => r.id) : ids;
        const body: Record<string, unknown> = { blueprint_ids: targetIds };
        if (editBpMode === "full" || editBpMode === "levels") {
          body.me_level = Math.max(0, Math.min(10, Math.round(bpMe)));
          body.te_level = Math.max(0, Math.min(20, Math.round(bpTe)));
        }
        if (editBpMode === "runs") {
          body.runs = Math.max(1, Math.round(bpRuns));
        }
        if (editBpMode === "full" || editBpMode === "cost") {
          body.cost_per_run = Math.max(0, Number(bpCostRun) || 0);
        }
        await apiSend("POST", "/api/inventory/blueprints/batch-update", body);
        partialMutated = true;
        if (editBpMode === "full" && bpTargetHangar) {
          await apiSend("POST", "/api/inventory/blueprints/batch-move", {
            blueprint_ids: ids,
            target_hangar_id: bpTargetHangar,
          });
        }
      }
      const skippedBpo = editBpMode === "runs" && editBpTargets.length > 1 ? editBpTargets.length - bpcTargets.length : 0;
      pushToast(
        t("storage.toasts.blueprintUpdated"),
        ids.length === 1
          ? bpDisplayName(editBpTargets[0])
          : skippedBpo > 0
          ? t("storage.toasts.bpRunsPartialUpdated", { updated: bpcTargets.length, skipped: skippedBpo })
          : t("storage.toasts.blueprintsUpdatedMsg", { count: ids.length }),
        "success"
      );
      setEditBpMode(null);
      setEditBpTargets([]);
      await loadBlueprints(hangarId);
    } catch (err) {
      pushToast(t("storage.toasts.blueprintUpdateFailed"), String(err), "error");
      if (partialMutated) {
        await loadBlueprints(hangarId);
      }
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
    pushToast(
      t("storage.toasts.blueprintImportDone"),
      t("storage.toasts.blueprintImportDoneMsg", { count }),
      "success"
    );
    void loadBlueprints(hangarId);
  };

  const handleBlueprintImportError = (message: string) => {
    pushToast(t("storage.toasts.blueprintImportFailed"), message, "error");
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
    esiImportOpen,
    esiImportKind,
    setEsiImportOpen,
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
    openEsiImport,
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
