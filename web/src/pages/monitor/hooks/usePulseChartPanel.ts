/** 市场脉搏趋势/K 线面板的状态、目录请求与图表交互行为。 */

import { useCallback, useEffect, useMemo, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import type * as echarts from "echarts";
import { apiGet, apiSend, fmtIsk } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import type { ChartRangeSelection } from "../../../components/chart/RhineEChart";
import type { TableContextItem } from "../../../components/table/RhineDataTable";
import { useShellStore } from "../../../stores/useShellStore";
import type { CatalogRow, ItemDetailPayload, PulseChartPanelProps, PulseOverviewData } from "../types/pulse";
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

  const activeChain = useMemo<Record<string, unknown> | null>(() => {
    if (!overview) return null;
    if (overview.active_chain) return overview.active_chain;
    const chains = Array.isArray(overview.chains) ? overview.chains : [];
    return chains.length > 0 ? chains[0] : null;
  }, [overview]);

  const activeChainKey = strOr(activeChain?.key || overview?.selected_chain_key, "");
  const activeChainName = strOr(activeChain?.name || activeChain?.label, "未选择板块");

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
      setCatalogLoading(true);
      try {
        const params = new URLSearchParams({
          region_id: String(regionId),
          days: String(days),
          chain_key: activeChainKey,
          catalog_role: role,
          catalog_query: q.trim(),
        });
        const res = await apiGet<PulseOverviewData>(`/api/pulse/overview?${params.toString()}`);
        setLocalCatalog((res.catalog || []) as unknown as CatalogRow[]);
      } catch {
        setLocalCatalog([]);
      } finally {
        setCatalogLoading(false);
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
      onSearchCatalog(q);
      if (roleFilter === "material") {
        void fetchCatalogForRole("material", q);
      }
    },
    [onSearchCatalog, roleFilter, fetchCatalogForRole]
  );

  const loadKlineForItem = useCallback(
    async (typeId: number, name: string) => {
      setFocusItem({ type_id: typeId, name });
      setChartMode("kline");
      setSelectionRange(null);
      setKlineLoading(true);
      try {
        const res = await apiGet<ItemDetailPayload>(
          `/api/pulse/item/${typeId}/detail?region_id=${regionId}&days=${days}`
        );
        setKlinePayload(res);
        if (res.name) setFocusItem({ type_id: typeId, name: res.name });
      } catch (err) {
        pushToast("加载 K 线失败", String(err), "error");
        setKlinePayload(null);
      } finally {
        setKlineLoading(false);
      }
    },
    [regionId, days, pushToast]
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
    () => buildPulseTrendOption(activeChain, showScissors),
    [activeChain, showScissors]
  );

  const klineOption = useMemo<echarts.EChartsOption>(
    () => buildPulseKlineOption(klinePayload, showMa5, showMa10, showMa20),
    [klinePayload, showMa5, showMa10, showMa20]
  );

  const handleAskSelectedRange = () => {
    if (!selectionRange) return;
    const subject =
      chartMode === "kline" && focusItem
        ? `物品「${focusItem.name}」(type_id=${focusItem.type_id})`
        : `产业链板块「${activeChainName}」`;
    const prompt = `请分析 ${subject} 在区间 ${selectionRange.fromLabel} ~ ${selectionRange.toLabel} 的价格走势、波动驱动因素及后续操作建议。`;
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
    () => buildCatalogColumns({ roleFilter, loadKlineForItem, onSelectItem }),
    [roleFilter, loadKlineForItem, onSelectItem]
  );

  const prod7 = numOrNull(activeChain?.product_chg_7d);
  const cost7 = numOrNull(activeChain?.cost_chg_7d);
  const spread7 = numOrNull(activeChain?.spread_7d);
  const spreadSummary =
    spread7 === null
      ? "选择上方产业链卡片，查看成品价格与上游原料价格的剪刀差变化。"
      : `近7日：成品 ${fmtPct(prod7)} vs 上游原料 ${fmtPct(cost7)}（剪刀差 ${fmtPct(spread7)}）→ ${
          spread7 > 0 ? "制造毛利扩张" : spread7 < 0 ? "制造毛利收窄" : "制造毛利持平"
        }`;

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
      .then(() => pushToast("已加入制造列表", row.name, "success"))
      .catch((err) => pushToast("加入制造列表失败", String(err), "error"));
  };

  const handleCopyMultibuy = (row: CatalogRow) => {
    const line = formatMultibuyClean(row.name, 1);
    if (line) {
      void copyToClipboard(line);
      pushToast("已复制 Multibuy", line, "success");
    }
  };

  const handleAskCatalogItem = (row: CatalogRow) => {
    dispatchAi(
      `请分析物品「${row.name}」(type_id=${row.type_id}) 当前价格 ${fmtIsk(row.price, 2)} 与 7日涨跌 ${fmtPct(row.chg_7d)}。`,
      [{ id: `item:${row.type_id}`, label: row.name, type: "item" }]
    );
  };

  const getCatalogContextMenu = (row: CatalogRow): TableContextItem<CatalogRow>[] => [
    {
      label: "查看单品 K 线",
      onClick: () => handleCatalogRowClick(row),
    },
    {
      label: "打开详情抽屉",
      onClick: () => onSelectItem(row.type_id, row.name),
    },
    {
      label: "加入制造列表",
      onClick: () => handleAddToPlan(row),
    },
    {
      label: "复制 Multibuy",
      onClick: () => handleCopyMultibuy(row),
    },
    {
      label: "问 AI",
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
