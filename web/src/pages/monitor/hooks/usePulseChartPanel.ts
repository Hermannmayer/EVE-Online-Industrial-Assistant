/** 市场脉搏趋势/K 线面板的状态、目录请求与图表交互行为。 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import type * as echarts from "echarts";
import { apiGet, apiSend, fmtIsk } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import type { ChartRangeSelection } from "../../../components/chart/RhineEChart";
import type { TableContextItem } from "../../../components/table/RhineDataTable";
import { useShellStore } from "../../../stores/useShellStore";
import type { CatalogRow, ItemDetailPayload, PulseChartPanelProps } from "../types/pulse";
import {
  buildPulseKlineOption,
  buildPulseTrendOption,
} from "../components/pulse/pulseChartOptions";
import { buildCatalogColumns } from "../components/pulse/pulseCatalogColumns";
import { formatMultibuyClean, fmtPct, numOrNull, strOr } from "../components/pulse/pulseFormat";

/** 提供图表模式、目录筛选、K 线加载与板块目录表交互所需的数据和回调。 */
export const usePulseChartPanel = ({
  regionId,
  days,
  overview,
  onSelectItem,
  onSearchCatalog,
  onAskAi,
}: Pick<PulseChartPanelProps, "regionId" | "days" | "overview" | "onSelectItem" | "onSearchCatalog" | "onAskAi">) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const storeAskAi = useShellStore((s) => s.askAi);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);

  const [chartMode, setChartMode] = useState<"trend" | "kline">("trend");
  const [showScissors, setShowScissors] = useState(true);
  const [showMa5, setShowMa5] = useState(true);
  const [showMa10, setShowMa10] = useState(false);
  const [showMa20, setShowMa20] = useState(true);
  const [fullscreen, setFullscreen] = useState(false);

  const [roleFilter, setRoleFilter] = useState<"product" | "material">("product");
  const [catalogQuery, setCatalogQuery] = useState("");
  const [localCatalog, setLocalCatalog] = useState<CatalogRow[] | null>(null);
  const [catalogLoading, setCatalogLoading] = useState(false);

  const [focusItem, setFocusItem] = useState<{ type_id: number; name: string } | null>(null);
  const [klinePayload, setKlinePayload] = useState<ItemDetailPayload | null>(null);
  const [klineLoading, setKlineLoading] = useState(false);

  const [selectionRange, setSelectionRange] = useState<ChartRangeSelection | null>(null);
  const catalogReqRef = useRef(0);
  const klineReqRef = useRef(0);

  const activeChain = useMemo<Record<string, unknown> | null>(() => {
    if (!overview) return null;
    if (overview.active_chain) return overview.active_chain;
    const chains = Array.isArray(overview.chains) ? overview.chains : [];
    return chains.length > 0 ? chains[0] : null;
  }, [overview]);

  const activeChainKey = strOr(activeChain?.key || overview?.selected_chain_key, "");
  const activeChainName = strOr(activeChain?.name || activeChain?.label, t("monitor.pulse.noChainSelected"));

  const dispatchAi = useCallback(
    (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => {
      if (onAskAi) {
        onAskAi(prompt, pills);
        return;
      }
      if (pills) {
        for (const p of pills) addAiContextPill(p);
      }
      storeAskAi(prompt);
    },
    [onAskAi, addAiContextPill, storeAskAi]
  );

  useEffect(() => {
    setLocalCatalog(null);
  }, [overview?.catalog, activeChainKey]);

  const fetchCatalogForRole = useCallback(
    async (role: "product" | "material", q: string) => {
      if (!activeChainKey) return;
      const reqId = ++catalogReqRef.current;
      setCatalogLoading(true);
      try {
        const params = new URLSearchParams({
          region_id: String(regionId),
          days: String(days),
          catalog_role: role,
          catalog_query: q.trim(),
        });
        const res = await apiGet<{ catalog?: Array<Record<string, unknown>> }>(
          `/api/pulse/chain/${encodeURIComponent(activeChainKey)}?${params.toString()}`
        );
        if (reqId !== catalogReqRef.current) return;
        setLocalCatalog((res.catalog || []) as unknown as CatalogRow[]);
      } catch {
        if (reqId !== catalogReqRef.current) return;
        setLocalCatalog([]);
      } finally {
        if (reqId === catalogReqRef.current) setCatalogLoading(false);
      }
    },
    [activeChainKey, regionId, days]
  );

  const handleRoleSwitch = (nextRole: "product" | "material") => {
    setRoleFilter(nextRole);
    void fetchCatalogForRole(nextRole, catalogQuery);
  };

  const handleDebouncedSearch = useCallback(
    (q: string) => {
      if (roleFilter === "material") {
        void fetchCatalogForRole("material", q);
      } else {
        onSearchCatalog(q);
      }
    },
    [onSearchCatalog, roleFilter, fetchCatalogForRole]
  );

  const loadKlineForItem = useCallback(
    async (typeId: number, name: string) => {
      const reqId = ++klineReqRef.current;
      setFocusItem({ type_id: typeId, name });
      setChartMode("kline");
      setSelectionRange(null);
      setKlineLoading(true);
      try {
        const res = await apiGet<ItemDetailPayload>(
          `/api/pulse/item/${typeId}/detail?region_id=${regionId}&days=${days}`
        );
        if (reqId !== klineReqRef.current) return;
        setKlinePayload(res);
        if (res.name) setFocusItem({ type_id: typeId, name: res.name });
      } catch (err) {
        if (reqId !== klineReqRef.current) return;
        pushToast(t("monitor.pulse.loadKlineFailed"), String(err), "error");
        setKlinePayload(null);
      } finally {
        if (reqId === klineReqRef.current) setKlineLoading(false);
      }
    },
    [regionId, days, pushToast, t]
  );

  useEffect(() => {
    if (chartMode === "kline" && focusItem) {
      void loadKlineForItem(focusItem.type_id, focusItem.name);
    }
  }, [regionId, days]);

  useEffect(() => {
    if (!fullscreen) return;
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") setFullscreen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [fullscreen]);

  const catalogRows = useMemo<CatalogRow[]>(() => {
    if (localCatalog !== null) return localCatalog;
    const raw = (overview?.catalog || activeChain?.components || []) as CatalogRow[];
    const q = catalogQuery.trim().toLowerCase();
    return raw.filter((r) => {
      const rRole = String(r.role || "product");
      if (roleFilter === "material" && rRole !== "material") return false;
      if (roleFilter === "product" && rRole === "material") return false;
      if (q && !String(r.name || "").toLowerCase().includes(q) && !String(r.en_name || "").toLowerCase().includes(q)) {
        return false;
      }
      return true;
    });
  }, [localCatalog, overview?.catalog, activeChain?.components, catalogQuery, roleFilter]);

  const trendOption = useMemo<echarts.EChartsOption>(
    () => buildPulseTrendOption(activeChain, showScissors, t),
    [activeChain, showScissors, t]
  );

  const klineOption = useMemo<echarts.EChartsOption>(
    () => buildPulseKlineOption(klinePayload, showMa5, showMa10, showMa20, t),
    [klinePayload, showMa5, showMa10, showMa20, t]
  );

  const handleAskSelectedRange = () => {
    if (!selectionRange) return;
    const subject =
      chartMode === "kline" && focusItem
        ? t("monitor.pulse.aiSubjectItem", { name: focusItem.name, typeId: focusItem.type_id })
        : t("monitor.pulse.aiSubjectChain", { name: activeChainName });
    const prompt = t("monitor.pulse.aiPromptRange", {
      subject,
      from: selectionRange.fromLabel,
      to: selectionRange.toLabel,
    });
    const pills =
      chartMode === "kline" && focusItem
        ? [{ id: `item:${focusItem.type_id}`, label: focusItem.name, type: "item" }]
        : undefined;
    dispatchAi(prompt, pills);
  };

  const handleShowTrend = () => {
    setChartMode("trend");
    setSelectionRange(null);
  };

  const handleShowKline = () => setChartMode("kline");

  const handleBackToTrend = () => setChartMode("trend");

  const handleToggleScissors = () => setShowScissors((v) => !v);

  const handleClearSelection = () => setSelectionRange(null);

  const handleCloseFullscreen = () => setFullscreen(false);

  const handleExpandDetail = () => {
    if (focusItem) onSelectItem(focusItem.type_id, focusItem.name);
  };

  const catalogColumns = useMemo<ColumnDef<CatalogRow, unknown>[]>(
    () => buildCatalogColumns({ roleFilter, loadKlineForItem, onSelectItem, t }),
    [roleFilter, loadKlineForItem, onSelectItem, t]
  );

  const prod7 = numOrNull(activeChain?.product_chg_7d);
  const cost7 = numOrNull(activeChain?.cost_chg_7d);
  const spread7 = numOrNull(activeChain?.spread_7d);
  const isPriceOnly = Boolean(activeChain?.price_only);
  const spreadSummary = isPriceOnly
    ? t("monitor.pulse.priceOnlySummary", { product: fmtPct(prod7) })
    : spread7 === null
    ? t("monitor.pulse.spreadSummaryEmpty")
    : t("monitor.pulse.spreadSummary", {
        product: fmtPct(prod7),
        material: fmtPct(cost7),
        spread: fmtPct(spread7),
        trend:
          spread7 > 0
            ? t("monitor.pulse.trendExpanding")
            : spread7 < 0
            ? t("monitor.pulse.trendContracting")
            : t("monitor.pulse.trendFlat"),
      });

  const handleCatalogRowClick = (row: CatalogRow) => {
    void loadKlineForItem(row.type_id, row.name);
  };

  const handleAddToPlan = (row: CatalogRow) => {
    void apiSend("POST", "/api/industry/plans", {
      product_type_id: row.type_id,
      product_name: row.name,
      runs: 1,
      parallels: 1,
    })
      .then(() => pushToast(t("monitor.common.addedToIndustryList"), row.name, "success"))
      .catch((err) => pushToast(t("monitor.common.addToIndustryListFailed"), String(err), "error"));
  };

  const handleCopyMultibuy = (row: CatalogRow) => {
    const line = formatMultibuyClean(row.name, 1);
    if (line) {
      void copyToClipboard(line);
      pushToast(t("monitor.common.copiedMultibuy"), line, "success");
    }
  };

  const handleAskCatalogItem = (row: CatalogRow) => {
    dispatchAi(
      t("monitor.pulse.aiPromptCatalogItem", {
        name: row.name,
        typeId: row.type_id,
        price: fmtIsk(row.price, 2),
        change: fmtPct(row.chg_7d),
      }),
      [{ id: `item:${row.type_id}`, label: row.name, type: "item" }]
    );
  };

  const getCatalogContextMenu = (row: CatalogRow): TableContextItem<CatalogRow>[] => [
    {
      label: t("monitor.pulse.viewItemKline"),
      onClick: () => handleCatalogRowClick(row),
    },
    {
      label: t("monitor.common.openDetailDrawer"),
      onClick: () => onSelectItem(row.type_id, row.name),
    },
    {
      label: t("monitor.common.addToIndustryList"),
      onClick: () => handleAddToPlan(row),
    },
    {
      label: t("monitor.common.copyMultibuy"),
      onClick: () => handleCopyMultibuy(row),
    },
    {
      label: t("monitor.common.askAi"),
      onClick: () => handleAskCatalogItem(row),
    },
  ];

  return {
    chartMode,
    setChartMode,
    showScissors,
    setShowScissors,
    showMa5,
    setShowMa5,
    showMa10,
    setShowMa10,
    showMa20,
    setShowMa20,
    fullscreen,
    setFullscreen,
    roleFilter,
    catalogQuery,
    setCatalogQuery,
    catalogLoading,
    focusItem,
    klinePayload,
    klineLoading,
    selectionRange,
    setSelectionRange,
    activeChainName,
    catalogRows,
    trendOption,
    klineOption,
    catalogColumns,
    spreadSummary,
    handleRoleSwitch,
    handleDebouncedSearch,
    handleAskSelectedRange,
    handleShowTrend,
    handleShowKline,
    handleBackToTrend,
    handleToggleScissors,
    handleClearSelection,
    handleCloseFullscreen,
    handleExpandDetail,
    handleCatalogRowClick,
    getCatalogContextMenu,
  };
};
