/**
 * ManufacturableWindow — 可制造物品浏览器（12 列评分表 + 分类树 + 9 项右键菜单）。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend, fmtNum } from "../../../lib/api";
import i18n from "../../../i18n";
import { copyToClipboard, dispatchAskAiFromToolWindow, getToolOnTop, setToolOnTop, subscribeDesktopReady } from "../../../lib/desktop";
import { RhineSplitView } from "../../../components/ui/RhineControls";
import { RhineDataTable } from "../../../components/table/RhineDataTable";
import { useShellStore } from "../../../stores/useShellStore";
import { CompareItemsDialog, ScoreParamsDialog } from "../../../components/dialogs/AdvancedDialogs";
import { MarketAdviceDialog } from "../../../components/dialogs/ExtendedDialogs";
import { buildMfgRowContextMenu } from "./mfgContextMenu";
import { buildManufacturableColumns } from "./mfgColumns";
import {
  DASH,
  DEFAULT_CATEGORIES,
  DEFAULT_SALES_FILTERS,
  DEFAULT_STOCK_FILTERS,
  MFG_SETTINGS_KEY,
  loadMfgPrefs,
} from "./mfgModel";
import { MfgAddPlanDialog, MfgBatchAddPlanDialog, MfgBreakdownDialog, MfgMaterialsDialog } from "./MfgDialogs";
import { MfgToolbar } from "./MfgToolbar";
import { MfgTreePanel } from "./MfgTreePanel";
import type {
  MfgAddPlanTarget,
  MfgAdviceTarget,
  MfgBatchAddPlanTarget,
  MfgCategoryOption,
  MfgMaterialsTarget,
  MfgResp,
  MfgRow,
  MfgTreeNode,
  MfgTreeRow,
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
  const pushToast = useShellStore((s) => s.pushToast);
  const hydrate = useShellStore((s) => s.hydrate);
  const mfgEventTick = useShellStore(
    (s) => (s.eventVersion.prices_updated || 0) + (s.eventVersion.inventory_changed || 0)
  );
  const settingsTick = useShellStore((s) => s.eventVersion.settings_changed || 0);
  const prevMfgTick = useRef(mfgEventTick);
  const prevSettingsTick = useRef(settingsTick);
  const reqGenRef = useRef(0);

  const initPrefs = useMemo(() => loadMfgPrefs(), []);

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
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [category, setCategory] = useState(String(initPrefs.category ?? "all"));
  const [stockFilter, setStockFilter] = useState(String(initPrefs.stockFilter ?? "all"));
  const [salesFilter, setSalesFilter] = useState(String(initPrefs.salesFilter ?? "all"));
  const [minMarginText, setMinMarginText] = useState(String(initPrefs.minMarginText ?? ""));
  const [limit, setLimit] = useState(() => {
    const raw = Number(initPrefs.limit);
    return raw === 0 || raw === 500 || raw === 2000 ? raw : 500;
  });

  const [hub, setHub] = useState(String(initPrefs.hub ?? "Jita"));
  const [charName, setCharName] = useState(String(initPrefs.charName ?? ""));
  const [tax, setTax] = useState(Number(initPrefs.tax ?? 0) || 0);
  const [bpMe, setBpMe] = useState(Number(initPrefs.bpMe ?? 0) || 0);
  const [bpTe, setBpTe] = useState(Number(initPrefs.bpTe ?? 0) || 0);
  const [priceTypeMat, setPriceTypeMat] = useState<"tiered" | "sell" | "buy">("tiered");
  const [charNames, setCharNames] = useState<string[]>([]);

  const [treeNodes, setTreeNodes] = useState<MfgTreeNode[]>([]);
  const [categories, setCategories] = useState<MfgCategoryOption[]>(DEFAULT_CATEGORIES);
  const [stockFilters, setStockFilters] = useState(DEFAULT_STOCK_FILTERS);
  const [salesFilters, setSalesFilters] = useState(DEFAULT_SALES_FILTERS);
  const [expandedIds, setExpandedIds] = useState<Set<number>>(() => new Set());
  const [selectedTreeId, setSelectedTreeId] = useState<number | null>(null);
  const [selectedTreeName, setSelectedTreeName] = useState("");

  const [rows, setRows] = useState<MfgRow[]>([]);
  const [selectedIds, setSelectedIds] = useState<Set<number>>(() => new Set());
  const [totalMatched, setTotalMatched] = useState(0);
  const [historyMissing, setHistoryMissing] = useState(false);
  const [historyStale, setHistoryStale] = useState(false);
  const [loading, setLoading] = useState(false);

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
    try {
      localStorage.setItem(
        MFG_SETTINGS_KEY,
        JSON.stringify({ category, stockFilter, salesFilter, minMarginText, limit, hub, charName, tax, bpMe, bpTe })
      );
    } catch {
      // ignore
    }
  }, [category, stockFilter, salesFilter, minMarginText, limit, hub, charName, tax, bpMe, bpTe]);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedSearch(search), 200);
    return () => window.clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    void apiGet<{ nodes?: MfgTreeNode[]; categories?: MfgCategoryOption[] }>(
      "/api/query/market-tree?manufacturable_only=true"
    )
      .then((res) => {
        setTreeNodes(Array.isArray(res.nodes) ? res.nodes : []);
        if (Array.isArray(res.categories) && res.categories.length > 0) setCategories(res.categories);
      })
      .catch(() => {});

    void apiGet<{ names?: string[] }>("/api/system/characters")
      .then((res) => {
        const list = Array.isArray(res.names) && res.names.length > 0 ? res.names : ["main"];
        setCharNames(list);
        if (!charName) setCharName(list[0]!);
      })
      .catch(() => {
        setCharNames(["main"]);
      });
  }, []);

  const loadManufacturable = useCallback(async () => {
    const gen = ++reqGenRef.current;
    setLoading(true);
    try {
      const parsedMargin = minMarginText.trim() !== "" ? Number(minMarginText) : null;
      const res = await apiSend<MfgResp>("POST", "/api/query/manufacturable", {
        q: debouncedSearch.trim(),
        group_id: selectedTreeId,
        category,
        stock_filter: stockFilter,
        sales_filter: salesFilter,
        min_margin: parsedMargin !== null && Number.isFinite(parsedMargin) ? parsedMargin : null,
        limit: limit > 0 ? limit : 2000,
        fetch_all: limit === 0,
        score_params: {
          hub,
          char_name: charName,
          tax,
          bp_me: bpMe,
          bp_te: bpTe,
          price_type_mat: priceTypeMat,
          price_type_prod: "sell",
        },
      });
      if (gen !== reqGenRef.current) return;
      const nextRows = Array.isArray(res.items) ? res.items : [];
      setRows(nextRows);
      setSelectedIds((prev) => {
        if (prev.size === 0) return prev;
        const valid = new Set(nextRows.map((it) => it.type_id));
        const filtered = new Set<number>();
        prev.forEach((id) => {
          if (valid.has(id)) filtered.add(id);
        });
        return filtered.size === prev.size ? prev : filtered;
      });
      setTotalMatched(Number(res.total_matched ?? nextRows.length));
      setHistoryMissing(Boolean(res.history_missing));
      setHistoryStale(Boolean(res.history_stale));
      if (Array.isArray(res.categories) && res.categories.length > 0) setCategories(res.categories);
      if (Array.isArray(res.stock_filters) && res.stock_filters.length > 0) setStockFilters(res.stock_filters);
      if (Array.isArray(res.sales_filters) && res.sales_filters.length > 0) setSalesFilters(res.sales_filters);
    } catch (err) {
      if (gen !== reqGenRef.current) return;
      pushToast(i18n.t("windows.commerce.mfg.toast.loadFailed"), String(err), "error");
    } finally {
      if (gen === reqGenRef.current) setLoading(false);
    }
  }, [debouncedSearch, selectedTreeId, category, stockFilter, salesFilter, minMarginText, limit, hub, charName, tax, bpMe, bpTe, priceTypeMat, pushToast]);

  useEffect(() => {
    void loadManufacturable();
  }, [loadManufacturable]);

  useEffect(() => {
    if (prevMfgTick.current === mfgEventTick) return;
    prevMfgTick.current = mfgEventTick;
    void loadManufacturable();
  }, [mfgEventTick, loadManufacturable]);

  useEffect(() => {
    if (prevSettingsTick.current === settingsTick) return;
    prevSettingsTick.current = settingsTick;
    void hydrate();
  }, [settingsTick, hydrate]);

  const visibleTreeRows = useMemo(() => {
    const out: MfgTreeRow[] = [];
    const hiddenDepths: number[] = [];

    for (let i = 0; i < treeNodes.length; i += 1) {
      const n = treeNodes[i]!;
      const depth = Number(n.depth ?? 0);
      while (hiddenDepths.length > 0 && depth <= hiddenDepths[hiddenDepths.length - 1]!) {
        hiddenDepths.pop();
      }
      if (hiddenDepths.length > 0) continue;

      const nextDepth = i + 1 < treeNodes.length ? Number(treeNodes[i + 1]!.depth ?? 0) : -1;
      const hasChildren = n.hasChildren ?? nextDepth > depth;
      const expanded = expandedIds.has(n.id);
      const count = n.counts ? Number(n.counts[category] ?? 0) : 1;
      const empty = n.counts ? count === 0 : false;

      out.push({
        id: n.id,
        name: String(n.name ?? n.n ?? n.id),
        depth,
        hasChildren,
        expanded,
        empty,
        count,
      });

      if (hasChildren && !expanded) hiddenDepths.push(depth);
    }
    return out;
  }, [treeNodes, expandedIds, category]);

  const toggleTop = async (next: boolean) => {
    setOnTop(next);
    await setToolOnTop("manufacturable", next);
  };

  const resolveBlueprintName = async (typeId: number): Promise<string> => {
    if (bpNameCache[typeId] !== undefined) return bpNameCache[typeId]!;
    try {
      const detail = await apiGet<{ manufacturing?: { blueprint_name?: string; name?: string } | null }>(
        `/api/query/item/${typeId}`
      );
      const name = String(detail.manufacturing?.blueprint_name ?? detail.manufacturing?.name ?? "");
      setBpNameCache((prev) => ({ ...prev, [typeId]: name }));
      return name;
    } catch {
      return "";
    }
  };

  const openMaterials = async (row: MfgRow) => {
    setMaterialsTarget({ row, loading: true, mats: [] });
    try {
      const res = await apiGet<{ materials?: MaterialRow[]; sell_materials?: MaterialRow[]; items?: MaterialRow[] }>(
        `/api/query/item/${row.type_id}/materials?region=${encodeURIComponent(hub)}&bp_me=${bpMe}`
      );
      const list = res.materials ?? res.sell_materials ?? res.items ?? [];
      setMaterialsTarget({ row, loading: false, mats: Array.isArray(list) ? list : [] });
    } catch (err) {
      setMaterialsTarget({ row, loading: false, mats: [] });
      pushToast(t("windows.commerce.mfg.toast.readMaterialsFailed"), String(err), "error");
    }
  };

  const addResearchPlan = async (row: MfgRow, activity: "copying" | "invention" | "research_material") => {
    const label = row.zh_name || row.en_name || String(row.type_id);
    const kindLabel =
      activity === "copying"
        ? t("windows.commerce.mfg.planKind.copying")
        : activity === "invention"
        ? t("windows.commerce.mfg.planKind.invention")
        : t("windows.commerce.mfg.planKind.research");
    try {
      await apiSend("POST", "/api/industry/plans", {
        product_type_id: row.type_id,
        product_name: label,
        activity,
        runs: 1,
        parallels: 1,
        char_name: charName,
        mat_hub: hub,
        sell_hub: hub,
      });
      pushToast(t("windows.commerce.mfg.toast.addedToPlan", { kind: kindLabel }), label, "success");
      onPlansAdded?.();
    } catch (err) {
      pushToast(t("windows.commerce.mfg.toast.addToPlanFailed", { kind: kindLabel }), String(err), "error");
    }
  };

  const submitAddPlan = async () => {
    if (!addPlanTarget) return;
    const { row, runs, parallels, me, te } = addPlanTarget;
    const label = row.zh_name || row.en_name || String(row.type_id);
    try {
      await apiSend("POST", "/api/industry/plans", {
        product_type_id: row.type_id,
        product_name: label,
        activity: "manufacturing",
        runs: Math.max(1, runs),
        parallels: Math.max(1, parallels),
        me_level: Math.max(0, Math.min(10, me)),
        te_level: Math.max(0, Math.min(20, te)),
        char_name: charName,
        mat_hub: hub,
        sell_hub: hub,
      });
      setAddPlanTarget(null);
      pushToast(t("windows.commerce.mfg.toast.addedToManufacturing"), label, "success");
      onPlansAdded?.();
    } catch (err) {
      pushToast(t("windows.commerce.mfg.toast.addToManufacturingFailed"), String(err), "error");
    }
  };

  const toggleSelectRow = useCallback((typeId: number) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(typeId)) next.delete(typeId);
      else next.add(typeId);
      return next;
    });
  }, []);

  const allSelected = useMemo(
    () => rows.length > 0 && rows.every((r) => selectedIds.has(r.type_id)),
    [rows, selectedIds]
  );

  const someSelected = useMemo(
    () => rows.some((r) => selectedIds.has(r.type_id)),
    [rows, selectedIds]
  );

  const toggleSelectAll = useCallback(() => {
    setSelectedIds((prev) => {
      if (rows.length === 0) return prev;
      const every = rows.every((r) => prev.has(r.type_id));
      return every ? new Set() : new Set(rows.map((r) => r.type_id));
    });
  }, [rows]);

  const openBatchAddDialog = useCallback(() => {
    const chosen = rows.filter((r) => selectedIds.has(r.type_id));
    if (chosen.length === 0) return;
    setBatchAddTarget({ rows: chosen, runs: 1, parallels: 1, me: bpMe, te: bpTe });
  }, [rows, selectedIds, bpMe, bpTe]);

  const submitBatchAddPlans = async () => {
    if (!batchAddTarget || batchSubmitting) return;
    const { rows: chosen, runs, parallels, me, te } = batchAddTarget;
    setBatchSubmitting(true);
    try {
      const results = await Promise.allSettled(
        chosen.map((row) =>
          apiSend("POST", "/api/industry/plans", {
            product_type_id: row.type_id,
            product_name: row.zh_name || row.en_name || String(row.type_id),
            activity: "manufacturing",
            runs: Math.max(1, runs),
            parallels: Math.max(1, parallels),
            me_level: Math.max(0, Math.min(10, me)),
            te_level: Math.max(0, Math.min(20, te)),
            char_name: charName,
            mat_hub: hub,
            sell_hub: hub,
          })
        )
      );
      const okCount = results.filter((r) => r.status === "fulfilled").length;
      const failedCount = results.length - okCount;
      setBatchAddTarget(null);
      setSelectedIds(new Set());
      if (failedCount === 0) {
        pushToast(
          t("windows.commerce.mfg.toast.batchAdded"),
          t("windows.commerce.mfg.toast.batchAddedMsg", { ok: okCount }),
          "success"
        );
      } else {
        pushToast(
          t("windows.commerce.mfg.toast.batchAdded"),
          t("windows.commerce.mfg.toast.batchPartialMsg", { ok: okCount, failed: failedCount }),
          okCount > 0 ? "warning" : "error"
        );
      }
      if (okCount > 0) onPlansAdded?.();
    } finally {
      setBatchSubmitting(false);
    }
  };

  const copyRowTsv = (row: MfgRow) => {
    const parts = [
      String(row.type_id),
      row.zh_name || "",
      row.en_name || "",
      row.buy_price !== null ? String(row.buy_price) : DASH,
      row.sell_price !== null ? String(row.sell_price) : DASH,
      row.cost_per_unit !== null ? String(row.cost_per_unit) : DASH,
      row.profit_per_unit !== null ? String(row.profit_per_unit) : DASH,
      row.daily_profit !== null && row.daily_profit !== undefined ? String(row.daily_profit) : DASH,
      row.isk_per_hour !== null && row.isk_per_hour !== undefined ? String(row.isk_per_hour) : DASH,
      fmtNum(row.runs_per_day, 2),
      row.daily_order_count !== null ? String(row.daily_order_count) : DASH,
      row.daily_volume !== null ? String(row.daily_volume) : DASH,
      row.status_text || "",
      row.margin_pct !== null ? `${row.margin_pct.toFixed(1)}%` : DASH,
    ];
    void copyToClipboard(parts.join("\t"));
    pushToast(t("windows.commerce.mfg.toast.rowCopied"), row.zh_name || row.en_name, "success");
  };

  const columns = useMemo(
    () =>
      buildManufacturableColumns({
        hub,
        t,
        selectedIds,
        allSelected,
        someSelected,
        onToggleSelectAll: toggleSelectAll,
        onToggleSelectRow: toggleSelectRow,
      }),
    [hub, t, selectedIds, allSelected, someSelected, toggleSelectAll, toggleSelectRow]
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

  const adviceDialogProps = {
    open: Boolean(adviceTarget),
    onOpenChange: (o: boolean) => {
      if (!o) setAdviceTarget(null);
    },
    onAskAi: askAiHandler,
    typeId: adviceTarget?.typeId ?? 0,
    itemName: adviceTarget?.name ?? "",
    region: hub,
  };

  return (
    <div className="flex flex-col w-full h-full p-1.5 gap-1 bg-[var(--bg-dark)] text-[var(--text-primary)]">
      {/* 1. 单行自适应折行工具栏 */}
      <MfgToolbar
        embedded={embedded}
        onPopOut={onPopOut}
        loading={loading}
        onRefresh={() => void loadManufacturable()}
        search={search}
        onSearchChange={setSearch}
        onSearchSubmit={() => void loadManufacturable()}
        categories={categories}
        category={category}
        onCategoryChange={setCategory}
        stockFilters={stockFilters}
        stockFilter={stockFilter}
        onStockFilterChange={setStockFilter}
        salesFilters={salesFilters}
        salesFilter={salesFilter}
        onSalesFilterChange={setSalesFilter}
        minMarginText={minMarginText}
        onMinMarginTextChange={setMinMarginText}
        limit={limit}
        onLimitChange={setLimit}
        hub={hub}
        onHubChange={setHub}
        charNames={charNames}
        charName={charName}
        onCharNameChange={setCharName}
        tax={tax}
        onTaxChange={setTax}
        priceTypeMat={priceTypeMat}
        onPriceTypeMatChange={setPriceTypeMat}
        onOpenScoreParams={() => setScoreParamsOpen(true)}
        selectedCount={selectedIds.size}
        onBatchAddPlans={openBatchAddDialog}
        totalMatched={totalMatched}
        rowCount={rows.length}
        selectedTreeName={selectedTreeName}
        onAskAi={askAiHandler}
        pinned={onTop}
        onToggleTop={() => void toggleTop(!onTop)}
      />

      {/* 2. 3px 进度条 */}
      <div className="w-full h-[3px] shrink-0 bg-[var(--bg-surface)] overflow-hidden">
        {loading && <div className="w-1/2 h-full bg-[var(--primary)] animate-pulse" />}
      </div>

      {/* 3. 左树 + 右 12 列评分表 */}
      <div className="flex-1 min-h-0">
        <RhineSplitView
          direction="horizontal"
          initialRatio={0.14}
          minFirstPx={120}
          maxFirstPx={280}
          persistKey="mfg_browser_split"
          first={
            <MfgTreePanel
              nodes={visibleTreeRows}
              selectedId={selectedTreeId}
              onClear={() => {
                setSelectedTreeId(null);
                setSelectedTreeName("");
              }}
              onSelect={(id, name) => {
                setSelectedTreeId(id);
                setSelectedTreeName(name);
              }}
              onToggleExpand={(id) => {
                setExpandedIds((prev) => {
                  const next = new Set(prev);
                  if (next.has(id)) next.delete(id);
                  else next.add(id);
                  return next;
                });
              }}
            />
          }
          second={
            <div className="w-full h-full border border-[var(--border)] bg-[var(--bg-dark)] overflow-hidden">
              <RhineDataTable
                data={rows}
                columns={columns}
                persistKey="win_manufacturable_v4"
                rowHeight={26}
                getRowId={(r) => String(r.type_id)}
                emptyText={emptyText}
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
              />
            </div>
          }
        />
      </div>

      {/* 4. 底部细脚注状态行 */}
      <div className="h-[20px] shrink-0 px-2 flex items-center justify-end gap-2 text-[11px] text-[var(--text-secondary)]">
        <span className="truncate">{statusText}</span>
        {!loading && limit > 0 && totalMatched > rows.length && (
          <button
            type="button"
            onClick={() => setLimit(0)}
            className="shrink-0 text-[var(--primary)] hover:underline cursor-pointer"
          >
            {t("windows.commerce.mfg.status.loadAll", { total: totalMatched })}
          </button>
        )}
      </div>

      {/* 弹窗集合 */}
      <ScoreParamsDialog
        open={scoreParamsOpen}
        onOpenChange={setScoreParamsOpen}
        onSaved={() => void loadManufacturable()}
      />

      <CompareItemsDialog open={compareOpen} onOpenChange={setCompareOpen} />

      <MarketAdviceDialog {...adviceDialogProps} />

      <MfgBreakdownDialog target={breakdownTarget} onClose={() => setBreakdownTarget(null)} />

      <MfgMaterialsDialog
        target={materialsTarget}
        bpMe={bpMe}
        hub={hub}
        onClose={() => setMaterialsTarget(null)}
      />

      <MfgAddPlanDialog
        target={addPlanTarget}
        onChange={setAddPlanTarget}
        onClose={() => setAddPlanTarget(null)}
        onSubmit={() => void submitAddPlan()}
      />

      <MfgBatchAddPlanDialog
        target={batchAddTarget}
        submitting={batchSubmitting}
        onChange={setBatchAddTarget}
        onClose={() => setBatchAddTarget(null)}
        onSubmit={() => void submitBatchAddPlans()}
      />
    </div>
  );
};
