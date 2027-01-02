/**
 * ManufacturableWindow — 可制造物品浏览器（12 列评分表 + 分类树 + 9 项右键菜单）。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../../../lib/api";
import { fetchCached, STALE_TIME } from "../../../lib/queryClient";
import { closeToolWindow, dispatchAskAiFromToolWindow, getToolOnTop, setToolOnTop, subscribeDesktopReady } from "../../../lib/desktop";
import { useInventoryAwareness } from "../../../hooks/useInventoryAwareness";
import { ManufacturableDialogsHost, ManufacturableWorkspace } from "./ManufacturableTable";
import { copyMfgRowTsv, submitMfgBatchPlans, submitMfgResearchPlan, submitMfgSinglePlan } from "./manufacturableUtils";
import { buildMfgRowContextMenu } from "./mfgContextMenu";
import { buildManufacturableColumns } from "./mfgColumns";
import { invalidateMfgCache } from "./manufacturable/mfgCache";
import { useManufacturableData } from "./manufacturable/useManufacturableData";
import { MfgToolbar } from "./MfgToolbar";
import type {
  MfgAddPlanTarget,
  MfgAdviceTarget,
  MfgBatchAddPlanTarget,
  MfgMaterialsTarget,
  MfgRow,
  MaterialRow,
} from "./types";

export interface ManufacturableWindowProps {
  embedded?: boolean;
  onPlansAdded?: () => void;
  onPopOut?: () => void;
  onAskAi?: (prompt: string) => void;
}

export const ManufacturableWindow: React.FC<ManufacturableWindowProps> = ({
  embedded = false,
  onPlansAdded,
  onPopOut,
  onAskAi,
} = {}) => {
  const { t } = useTranslation();
  const data = useManufacturableData();
  const awareness = useInventoryAwareness();
  const [hideExposed, setHideExposed] = useState(false);
  const {
    hub,
    charName,
    bpMe,
    bpTe,
    rows,
    selectedIds,
    setSelectedIds,
    selectedIdsRef,
    allSelectedRef,
    someSelectedRef,
    toggleSelectRow,
    toggleSelectAll,
    totalMatched,
    historyMissing,
    historyStale,
    loading,
    selectedTreeId,
    selectedTreeName,
    loadManufacturable,
    pushToast,
  } = data;

  const matsReqRef = useRef(0);
  const [onTop, setOnTop] = useState(false);

  useEffect(() => {
    if (embedded) return;
    let active = true;
    const syncOnTop = () => {
      void getToolOnTop("manufacturable").then((val) => {
        if (active && typeof val === "boolean") setOnTop(val);
      });
    };
    syncOnTop();
    const unsub = subscribeDesktopReady(syncOnTop);
    return () => {
      active = false;
      unsub();
    };
  }, [embedded]);

  const [scoreParamsOpen, setScoreParamsOpen] = useState(false);
  const [compareOpen, setCompareOpen] = useState(false);
  const [adviceTarget, setAdviceTarget] = useState<MfgAdviceTarget | null>(null);
  const [breakdownTarget, setBreakdownTarget] = useState<MfgRow | null>(null);
  const [materialsTarget, setMaterialsTarget] = useState<MfgMaterialsTarget | null>(null);
  const [addPlanTarget, setAddPlanTarget] = useState<MfgAddPlanTarget | null>(null);
  const [batchAddTarget, setBatchAddTarget] = useState<MfgBatchAddPlanTarget | null>(null);
  const [batchSubmitting, setBatchSubmitting] = useState(false);
  const [bpNameCache, setBpNameCache] = useState<Record<number, string>>({});

  useEffect(() => {
    if (embedded) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      if (scoreParamsOpen || compareOpen || adviceTarget || breakdownTarget || materialsTarget || addPlanTarget || batchAddTarget) return;
      const active = document.activeElement as HTMLElement | null;
      const tag = active?.tagName?.toUpperCase() ?? "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || active?.isContentEditable) return;
      if (document.querySelector('[role="dialog"], [aria-modal="true"], [role="menu"]')) return;
      e.preventDefault();
      void closeToolWindow("manufacturable");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [embedded, scoreParamsOpen, compareOpen, adviceTarget, breakdownTarget, materialsTarget, addPlanTarget, batchAddTarget]);

  const toggleTop = async (next: boolean) => {
    setOnTop(next);
    await setToolOnTop("manufacturable", next);
  };

  const resolveBlueprintName = async (typeId: number): Promise<string> => {
    if (bpNameCache[typeId] !== undefined) return bpNameCache[typeId]!;
    try {
      const detail = await fetchCached(
        ["query", "item", typeId],
        () => apiGet<{ manufacturing?: { blueprint_name?: string; name?: string } | null }>(`/api/query/item/${typeId}`),
        STALE_TIME.CATALOG
      );
      const name = String(detail.manufacturing?.blueprint_name ?? detail.manufacturing?.name ?? "");
      setBpNameCache((prev) => ({ ...prev, [typeId]: name }));
      return name;
    } catch {
      return "";
    }
  };

  const openMaterials = async (row: MfgRow) => {
    const reqId = ++matsReqRef.current;
    setMaterialsTarget({ row, loading: true, mats: [] });
    try {
      const res = await fetchCached(
        ["query", "item-materials", row.type_id, hub, bpMe],
        () =>
          apiGet<{ materials?: MaterialRow[]; sell_materials?: MaterialRow[]; items?: MaterialRow[] }>(
            `/api/query/item/${row.type_id}/materials?region=${encodeURIComponent(hub)}&bp_me=${bpMe}`
          ),
        STALE_TIME.MARKET
      );
      if (reqId !== matsReqRef.current) return;
      const list = res.materials ?? res.sell_materials ?? res.items ?? [];
      setMaterialsTarget({ row, loading: false, mats: Array.isArray(list) ? list : [] });
    } catch (err) {
      if (reqId !== matsReqRef.current) return;
      setMaterialsTarget({ row, loading: false, mats: [] });
      pushToast(t("windows.commerce.mfg.toast.readMaterialsFailed"), String(err), "error");
    }
  };

  const addResearchPlan = (row: MfgRow, activity: "copying" | "invention" | "research_material") =>
    submitMfgResearchPlan(row, activity, { charName, hub, t, pushToast, onPlansAdded });

  const submitAddPlan = async () => {
    if (!addPlanTarget) return;
    await submitMfgSinglePlan(addPlanTarget, {
      charName,
      hub,
      t,
      pushToast,
      onDone: () => setAddPlanTarget(null),
      onPlansAdded,
    });
  };

  const openBatchAddDialog = useCallback(() => {
    const chosen = rows.filter((r) => selectedIds.has(r.type_id));
    if (chosen.length === 0) return;
    setBatchAddTarget({
      rows: chosen,
      runs: 1,
      parallels: 1,
      me: bpMe,
      te: bpTe,
      planMode: "runs",
      targetHours: 24,
      rounding: "floor",
      queryBpTe: bpTe,
    });
  }, [rows, selectedIds, bpMe, bpTe]);

  const submitBatchAddPlans = async () => {
    if (!batchAddTarget || batchSubmitting) return;
    setBatchSubmitting(true);
    try {
      await submitMfgBatchPlans(batchAddTarget, {
        charName,
        hub,
        t,
        pushToast,
        onDone: () => {
          setBatchAddTarget(null);
          setSelectedIds(new Set());
        },
        onPlansAdded,
      });
    } finally {
      setBatchSubmitting(false);
    }
  };

  const copyRowTsv = (row: MfgRow) => copyMfgRowTsv(row, t, pushToast);

  const displayRows = useMemo(
    () => (hideExposed ? rows.filter((r) => !awareness.hasExposure(r.type_id)) : rows),
    [hideExposed, rows, awareness]
  );

  const columns = useMemo(
    () =>
      buildManufacturableColumns({
        hub,
        t,
        selectedIdsRef,
        allSelectedRef,
        someSelectedRef,
        onToggleSelectAll: toggleSelectAll,
        onToggleSelectRow: toggleSelectRow,
        awarenessMap: awareness.awarenessMap,
      }),
    [hub, t, selectedIdsRef, allSelectedRef, someSelectedRef, toggleSelectAll, toggleSelectRow, awareness.awarenessMap]
  );

  const statusText = useMemo(() => {
    const head =
      rows.length === totalMatched
        ? t("windows.commerce.mfg.status.head", { total: totalMatched })
        : t("windows.commerce.mfg.status.headFiltered", { total: totalMatched, shown: rows.length });
    let tail = loading
      ? t("windows.commerce.mfg.status.tailLoading")
      : t("windows.commerce.mfg.status.tailReady");
    if (historyMissing) tail += t("windows.commerce.mfg.status.tailHistoryMissing");
    else if (historyStale) tail += t("windows.commerce.mfg.status.tailHistoryStale");
    return head + tail;
  }, [rows.length, totalMatched, loading, historyMissing, historyStale, t]);

  const emptyText = useMemo(() => {
    if (loading) return t("windows.commerce.mfg.empty.loading");
    if (selectedTreeId !== null && selectedTreeName) {
      return t("windows.commerce.mfg.empty.filtered", { name: selectedTreeName });
    }
    return t("windows.commerce.mfg.empty.noData");
  }, [loading, selectedTreeId, selectedTreeName, t]);

  const askAiHandler = onAskAi ?? dispatchAskAiFromToolWindow;

  return (
    <div className="flex flex-col w-full h-full p-1.5 gap-1 bg-[var(--bg-dark)] text-[var(--text-primary)]">
      <MfgToolbar
        windowState={{
          embedded,
          onPopOut,
          loading,
          onRefresh: () => void loadManufacturable(),
          onForceRefresh: () => {
            invalidateMfgCache("all");
            void loadManufacturable({ forceRefresh: true });
          },
          dataSource: data.dataSource,
          pinned: onTop,
          onToggleTop: () => void toggleTop(!onTop),
        }}
        filters={{
          search: data.search,
          onSearchChange: data.setSearch,
          onSearchSubmit: data.submitSearch,
          categories: data.categories,
          category: data.category,
          onCategoryChange: data.setCategory,
          stockFilters: data.stockFilters,
          stockFilter: data.stockFilter,
          onStockFilterChange: data.setStockFilter,
          salesFilters: data.salesFilters,
          salesFilter: data.salesFilter,
          onSalesFilterChange: data.setSalesFilter,
          minMarginText: data.minMarginText,
          onMinMarginTextChange: data.setMinMarginText,
          limit: data.limit,
          onLimitChange: data.setLimit,
          hideExposed,
          onHideExposedChange: setHideExposed,
        }}
        params={{
          hub,
          onHubChange: data.setHub,
          charNames: data.charNames,
          charName,
          onCharNameChange: data.setCharName,
          tax: data.tax,
          onTaxChange: data.setTax,
          priceTypeMat: data.priceTypeMat,
          onPriceTypeMatChange: data.setPriceTypeMat,
          onOpenScoreParams: () => setScoreParamsOpen(true),
        }}
        actions={{
          selectedCount: selectedIds.size,
          onBatchAddPlans: openBatchAddDialog,
          totalMatched,
          rowCount: rows.length,
          selectedTreeName,
          onAskAi: askAiHandler,
        }}
      />

      <ManufacturableWorkspace
        loading={loading}
        rows={displayRows}
        columns={columns}
        visibleTreeRows={data.visibleTreeRows}
        selectedTreeId={selectedTreeId}
        emptyText={emptyText}
        statusText={statusText}
        limit={data.limit}
        totalMatched={totalMatched}
        onClearTree={() => {
          data.setSelectedTreeId(null);
          data.setSelectedTreeName("");
        }}
        onSelectTree={(id, name) => {
          data.setSelectedTreeId(id);
          data.setSelectedTreeName(name);
        }}
        onToggleExpand={(id) => {
          data.setExpandedIds((prev) => {
            const next = new Set(prev);
            if (next.has(id)) next.delete(id);
            else next.add(id);
            return next;
          });
        }}
        onRowDoubleClick={(row) => void openMaterials(row)}
        getContextMenu={(row) =>
          buildMfgRowContextMenu({
            row,
            hub,
            bpMe,
            bpTe,
            bpNameCache,
            t,
            pushToast,
            resolveBlueprintName,
            addResearchPlan,
            copyRowTsv,
            setBreakdownTarget,
            setAdviceTarget,
            setCompareOpen,
            setAddPlanTarget,
          })
        }
        onLoadAll={() => data.setLimit(0)}
      />

      <ManufacturableDialogsHost
        scoreParamsOpen={scoreParamsOpen}
        onScoreParamsOpenChange={setScoreParamsOpen}
        onScoreParamsSaved={() => {
          invalidateMfgCache("results");
          void loadManufacturable({ forceRefresh: true });
        }}
        compareOpen={compareOpen}
        onCompareOpenChange={setCompareOpen}
        adviceTarget={adviceTarget}
        onCloseAdvice={() => setAdviceTarget(null)}
        onAskAi={askAiHandler}
        hub={hub}
        breakdownTarget={breakdownTarget}
        onCloseBreakdown={() => setBreakdownTarget(null)}
        materialsTarget={materialsTarget}
        bpMe={bpMe}
        onCloseMaterials={() => setMaterialsTarget(null)}
        addPlanTarget={addPlanTarget}
        onChangeAddPlan={setAddPlanTarget}
        onCloseAddPlan={() => setAddPlanTarget(null)}
        onSubmitAddPlan={() => void submitAddPlan()}
        batchAddTarget={batchAddTarget}
        batchSubmitting={batchSubmitting}
        onChangeBatchAdd={setBatchAddTarget}
        onCloseBatchAdd={() => setBatchAddTarget(null)}
        onSubmitBatchAdd={() => void submitBatchAddPlans()}
      />
    </div>
  );
};
