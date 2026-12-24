/**
 * 市场监控与市场脉冲终端 MarketMonitorPage：6 页签 Keep-Alive + 右侧滑出 PulseDetailDrawer（单品 K 线 + MA5/10/20 + 成交量）。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard } from "../../lib/desktop";
import { RhineBadge, RhineButton, RhineCard, RhineInput, RhineSearchField } from "../../components/ui/RhineControls";
import { RhineDialog } from "../../components/ui/RhineDialog";
import { ScoreParamsDialog } from "../../components/dialogs/AdvancedDialogs";
import { MarketAdviceDialog } from "../../components/dialogs/ExtendedDialogs";
import { RhineDataTable } from "../../components/table/RhineDataTable";
import { RhineEChart } from "../../components/chart/RhineEChart";
import { RhineIcon } from "../../components/ui/RhineIcon";
import { useShellStore } from "../../stores/useShellStore";

type PulseTab = "chains" | "watchlist" | "plex_sp" | "lp" | "macro" | "ai_brief";

interface HistoryPoint {
  date: string;
  average: number;
  volume: number;
}

interface KlineCandle {
  date: string;
  open: number;
  close: number;
  low: number;
  high: number;
  average: number;
  volume: number;
  ma5: number | null;
  ma10: number | null;
  ma20: number | null;
}

interface WatchItem {
  id?: number;
  type_id: number;
  name?: string;
  region?: string;
  region_id?: number;
  note?: string;
  buy_threshold?: number | null;
  sell_threshold?: number | null;
  price_threshold_buy?: number | null;
  price_threshold_sell?: number | null;
  volume_ratio_threshold?: number | null;
  min_net_spread_pct?: number | null;
  last_buy_price?: number | null;
  last_sell_price?: number | null;
}

interface SuggestItem {
  type_id: number;
  zh_name: string;
  en_name?: string;
}

interface MacroBenchmark {
  type_id: number;
  name: string;
  price: number;
  chg_1d: number | null;
  chg_7d: number | null;
  chg_30d: number | null;
  weight_pct: number;
}

interface MacroSector {
  key: string;
  name: string;
  item_count: number;
  daily_isk_30d: number;
  chg_1d: number | null;
  chg_7d: number | null;
  chg_30d: number | null;
  chg_90d: number | null;
  benchmarks?: MacroBenchmark[];
}

interface LpOffer {
  corp_id: number;
  corp_name: string;
  offer_id: number;
  type_id: number;
  name: string;
  quantity: number;
  lp_cost: number;
  isk_cost: number;
  sell_price: number | null;
  buy_price?: number | null;
  net_profit: number | null;
  isk_per_lp: number | null;
}

interface DrawerTarget {
  type_id: number;
  name: string;
  subtitle?: string;
}

function heatBg(pct: number | null | undefined): string {
  if (pct === null || pct === undefined || Number.isNaN(Number(pct))) return "transparent";
  const v = Number(pct);
  const alpha = Math.min(0.45, Math.max(0.08, Math.abs(v) / 25));
  if (v > 0.05) return `rgba(52, 211, 153, ${alpha.toFixed(2)})`;
  if (v < -0.05) return `rgba(248, 113, 113, ${alpha.toFixed(2)})`;
  return "rgba(148, 163, 184, 0.12)";
}

function fmtPct(pct: number | null | undefined): string {
  if (pct === null || pct === undefined || Number.isNaN(Number(pct))) return "—";
  const n = Number(pct);
  return `${n > 0 ? "+" : ""}${n.toFixed(2)}%`;
}

export const MarketMonitorPage: React.FC = () => {
  const askAi = useShellStore((s) => s.askAi);
  const pushToast = useShellStore((s) => s.pushToast);
  const watchTick = useShellStore((s) => s.eventVersion.watchlist_changed || 0);
  const pricesTick = useShellStore((s) => s.eventVersion.prices_updated || 0);
  const prevWatchTick = useRef(watchTick);
  const prevPricesTick = useRef(pricesTick);

  const [tab, setTab] = useState<PulseTab>("chains");
  const [overview, setOverview] = useState<{
    parquet_ready: boolean;
    latest_date: string | null;
    indices: Record<string, unknown>[];
    chains?: Record<string, unknown>[];
  } | null>(null);

  const [plexDays, setPlexDays] = useState(120);
  const [plexHistory, setPlexHistory] = useState<HistoryPoint[]>([]);
  const [injectorHistory, setInjectorHistory] = useState<HistoryPoint[]>([]);
  const [extractorHistory, setExtractorHistory] = useState<HistoryPoint[]>([]);

  const [watchlist, setWatchlist] = useState<WatchItem[]>([]);
  const [watchQuery, setWatchQuery] = useState("");
  const [watchSuggest, setWatchSuggest] = useState<SuggestItem[]>([]);
  const [newTypeId, setNewTypeId] = useState("");
  const [newRegion, setNewRegion] = useState("Jita");
  const [newBuyTh, setNewBuyTh] = useState("");
  const [newSellTh, setNewSellTh] = useState("");
  const [newVolRatio, setNewVolRatio] = useState("");
  const [newMinSpread, setNewMinSpread] = useState("");
  const [newNote, setNewNote] = useState("");
  const [editingTid, setEditingTid] = useState<number | null>(null);
  const [editBuy, setEditBuy] = useState("");
  const [editSell, setEditSell] = useState("");
  const [editVolRatio, setEditVolRatio] = useState("");
  const [editMinSpread, setEditMinSpread] = useState("");
  const [editNote, setEditNote] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<WatchItem | null>(null);

  const [macroSectors, setMacroSectors] = useState<MacroSector[]>([]);
  const [macroDate, setMacroDate] = useState<string | null>(null);
  const [selectedSectorKey, setSelectedSectorKey] = useState<string | null>(null);

  const [lpOffers, setLpOffers] = useState<LpOffer[]>([]);
  const [lpHint, setLpHint] = useState<string | null>(null);
  const [lpQuery, setLpQuery] = useState("");
  const [lpPriceBasis, setLpPriceBasis] = useState<"sell" | "buy">("sell");
  const [lpOfferType, setLpOfferType] = useState<"all" | "item" | "bpc">("all");
  const [lpMinProfit, setLpMinProfit] = useState("");

  const [scoreDlgOpen, setScoreDlgOpen] = useState(false);
  const [adviceDlgOpen, setAdviceDlgOpen] = useState(false);
  const [drawer, setDrawer] = useState<DrawerTarget | null>(null);
  const [klineDays, setKlineDays] = useState(120);
  const [klineData, setKlineData] = useState<KlineCandle[]>([]);
  const [klineMeta, setKlineMeta] = useState<{ source?: string; buy?: number | null; sell?: number | null }>({});
  const [klineLoading, setKlineLoading] = useState(false);

  const loadWatchlist = useCallback(() => {
    void apiGet<{ items: WatchItem[] }>("/api/pulse/watchlist")
      .then((res) => setWatchlist(res.items || []))
      .catch(() => {});
  }, []);

  const loadLp = useCallback(
    (q = lpQuery, basis = lpPriceBasis, offerType = lpOfferType, minProf = lpMinProfit) => {
      const params = new URLSearchParams({
        limit: "150",
        price_basis: basis,
        offer_type: offerType,
      });
      if (q.trim()) params.set("q", q.trim());
      if (minProf.trim() && !Number.isNaN(Number(minProf))) params.set("min_profit", minProf.trim());
      void apiGet<{ items: LpOffer[]; hint?: string | null }>(`/api/pulse/lp?${params.toString()}`)
        .then((res) => {
          setLpOffers(res.items || []);
          setLpHint(res.hint ?? null);
        })
        .catch(() => {
          setLpOffers([]);
          setLpHint("加载 LP 商店数据失败，请稍后重试。");
        });
    },
    [lpQuery, lpPriceBasis, lpOfferType, lpMinProfit]
  );

  const loadPlex = useCallback((days: number) => {
    void apiGet<{
      history: HistoryPoint[];
      sp?: { injector_history?: HistoryPoint[]; extractor_history?: HistoryPoint[] };
    }>(`/api/pulse/plex?days=${days}`)
      .then((res) => {
        setPlexHistory(res.history || []);
        setInjectorHistory(res.sp?.injector_history || []);
        setExtractorHistory(res.sp?.extractor_history || []);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    void apiGet<{
      parquet_ready: boolean;
      latest_date: string | null;
      indices: Record<string, unknown>[];
      chains?: Record<string, unknown>[];
    }>("/api/pulse/overview")
      .then(setOverview)
      .catch(() => {});
    loadWatchlist();
    void apiGet<{ updated_date?: string | null; sectors?: MacroSector[] }>("/api/pulse/macro")
      .then((res) => {
        const list = res.sectors || [];
        setMacroSectors(list);
        setMacroDate(res.updated_date ?? null);
        if (list.length > 0) setSelectedSectorKey(list[0].key);
      })
      .catch(() => {});
  }, [loadWatchlist]);

  useEffect(() => {
    if (prevWatchTick.current === watchTick) return;
    prevWatchTick.current = watchTick;
    loadWatchlist();
  }, [watchTick, loadWatchlist]);

  useEffect(() => {
    if (prevPricesTick.current === pricesTick) return;
    prevPricesTick.current = pricesTick;
    void apiGet<{
      parquet_ready: boolean;
      latest_date: string | null;
      indices: Record<string, unknown>[];
      chains?: Record<string, unknown>[];
    }>("/api/pulse/overview")
      .then(setOverview)
      .catch(() => {});
    loadWatchlist();
    loadPlex(plexDays);
    loadLp(lpQuery, lpPriceBasis, lpOfferType, lpMinProfit);
    void apiGet<{ updated_date?: string | null; sectors?: MacroSector[] }>("/api/pulse/macro")
      .then((res) => {
        const list = res.sectors || [];
        setMacroSectors(list);
        setMacroDate(res.updated_date ?? null);
      })
      .catch(() => {});
  }, [pricesTick]);

  useEffect(() => {
    loadPlex(plexDays);
  }, [plexDays, loadPlex]);

  useEffect(() => {
    loadLp(lpQuery, lpPriceBasis, lpOfferType, lpMinProfit);
  }, [lpPriceBasis, lpOfferType]);

  // 关注物品名称自动补全
  useEffect(() => {
    const q = watchQuery.trim();
    if (!q || /^\d+$/.test(q)) {
      setWatchSuggest([]);
      if (/^\d+$/.test(q)) setNewTypeId(q);
      return;
    }
    const timer = window.setTimeout(() => {
      void apiGet<SuggestItem[] | { items?: SuggestItem[] }>(`/api/query/suggest?q=${encodeURIComponent(q)}&limit=8`)
        .then((res) => setWatchSuggest(Array.isArray(res) ? res : res?.items || []))
        .catch(() => setWatchSuggest([]));
    }, 180);
    return () => window.clearTimeout(timer);
  }, [watchQuery]);

  useEffect(() => {
    if (!drawer) return;
    setKlineLoading(true);
    void apiGet<{
      name?: string;
      source?: string;
      latest_buy_price?: number | null;
      latest_sell_price?: number | null;
      items?: KlineCandle[];
    }>(`/api/pulse/item/${drawer.type_id}/kline?days=${klineDays}`)
      .then((res) => {
        setKlineData(res.items || []);
        setKlineMeta({
          source: res.source,
          buy: res.latest_buy_price ?? null,
          sell: res.latest_sell_price ?? null,
        });
      })
      .catch(() => setKlineData([]))
      .finally(() => setKlineLoading(false));
  }, [drawer, klineDays]);

  const handleAddWatch = async () => {
    const tid = Number(newTypeId.trim() || (/^\d+$/.test(watchQuery.trim()) ? watchQuery.trim() : ""));
    if (!Number.isInteger(tid) || tid <= 0) {
      pushToast("关注物品", "请从下拉建议选择物品或输入有效 Type ID", "warning");
      return;
    }
    try {
      await apiSend("POST", "/api/pulse/watchlist", {
        type_id: tid,
        region: newRegion,
        buy_threshold: newBuyTh.trim() ? Number(newBuyTh) : null,
        sell_threshold: newSellTh.trim() ? Number(newSellTh) : null,
        volume_ratio_threshold: newVolRatio.trim() ? Number(newVolRatio) : null,
        min_net_spread_pct: newMinSpread.trim() ? Number(newMinSpread) : null,
        note: newNote.trim(),
      });
      setWatchQuery("");
      setWatchSuggest([]);
      setNewTypeId("");
      setNewBuyTh("");
      setNewSellTh("");
      setNewVolRatio("");
      setNewMinSpread("");
      setNewNote("");
      loadWatchlist();
      pushToast("关注物品", `已添加 Type #${tid}`, "success");
    } catch (err) {
      pushToast("关注物品", `添加失败：${String(err)}`, "error");
    }
  };

  const handleSaveThreshold = async (typeId: number) => {
    try {
      await apiSend("PATCH", `/api/pulse/watchlist/${typeId}`, {
        buy_threshold: editBuy.trim() ? Number(editBuy) : null,
        sell_threshold: editSell.trim() ? Number(editSell) : null,
        volume_ratio_threshold: editVolRatio.trim() ? Number(editVolRatio) : null,
        min_net_spread_pct: editMinSpread.trim() ? Number(editMinSpread) : null,
        note: editNote,
      });
      setEditingTid(null);
      loadWatchlist();
      pushToast("关注物品", `已更新 #${typeId} 预警参数`, "success");
    } catch (err) {
      pushToast("关注物品", `更新失败：${String(err)}`, "error");
    }
  };

  const confirmDeleteWatch = async () => {
    if (!deleteTarget) return;
    const tid = deleteTarget.type_id;
    try {
      await apiSend("DELETE", `/api/pulse/watchlist/${tid}`);
      setDeleteTarget(null);
      loadWatchlist();
      pushToast("关注物品", `已移除 #${tid}`, "info");
    } catch (err) {
      pushToast("关注物品", `移除失败：${String(err)}`, "error");
    }
  };

  // PLEX & SP 关键指标汇总
  const plexKpi = useMemo(() => {
    const latestPlex = plexHistory.length ? plexHistory[plexHistory.length - 1].average : 0;
    const latestInj = injectorHistory.length ? injectorHistory[injectorHistory.length - 1].average : 0;
    const latestExt = extractorHistory.length ? extractorHistory[extractorHistory.length - 1].average : 0;
    const omega500 = latestPlex * 500;
    const extractNet = latestInj > 0 && latestExt > 0 ? latestInj - latestExt : 0;
    return { latestPlex, omega500, latestInj, latestExt, extractNet };
  }, [plexHistory, injectorHistory, extractorHistory]);

  const plexOption = useMemo(
    () => ({
      tooltip: {
        trigger: "axis" as const,
        valueFormatter: (v: unknown) => (typeof v === "number" ? `${fmtIsk(v, 2)} ISK` : String(v ?? "")),
      },
      legend: { top: 0, right: 16, textStyle: { fontSize: 11 } },
      dataZoom: [
        { type: "inside" as const, xAxisIndex: [0, 1] },
        { type: "slider" as const, xAxisIndex: [0, 1], bottom: 2, height: 14 },
      ],
      grid: [
        { left: 72, right: 24, top: 26, height: "46%" },
        { left: 72, right: 24, top: "60%", height: "18%" },
      ],
      xAxis: [
        { type: "category" as const, data: plexHistory.map((r) => r.date), gridIndex: 0, axisLabel: { show: false }, axisTick: { show: false } },
        { type: "category" as const, data: plexHistory.map((r) => r.date), gridIndex: 1, axisLabel: { show: true, fontSize: 10 } },
      ],
      yAxis: [
        { type: "value" as const, scale: true, gridIndex: 0 },
        { type: "value" as const, gridIndex: 1, splitNumber: 2, axisLabel: { show: false } },
      ],
      series: [
        {
          name: "PLEX 均价",
          type: "line" as const,
          data: plexHistory.map((r) => r.average),
          smooth: true,
          showSymbol: false,
          lineStyle: { color: "#ff6b2b", width: 2 },
          areaStyle: { color: "rgba(255,107,43,0.12)" },
          xAxisIndex: 0,
          yAxisIndex: 0,
        },
        {
          name: "成交量",
          type: "bar" as const,
          data: plexHistory.map((r) => r.volume),
          itemStyle: { color: "rgba(52,211,153,0.45)" },
          xAxisIndex: 1,
          yAxisIndex: 1,
        },
      ],
    }),
    [plexHistory]
  );

  const spOption = useMemo(() => {
    const dates = injectorHistory.length ? injectorHistory.map((r) => r.date) : extractorHistory.map((r) => r.date);
    return {
      tooltip: {
        trigger: "axis" as const,
        valueFormatter: (v: unknown) => (typeof v === "number" ? `${fmtIsk(v, 2)} ISK` : String(v ?? "")),
      },
      legend: { top: 0, right: 16, textStyle: { fontSize: 11 } },
      dataZoom: [{ type: "inside" as const }],
      grid: { left: 72, right: 24, top: 32, bottom: 28 },
      xAxis: { type: "category" as const, data: dates },
      yAxis: { type: "value" as const, scale: true },
      series: [
        {
          name: "大型技能注入器",
          type: "line" as const,
          data: injectorHistory.map((r) => r.average),
          smooth: true,
          showSymbol: false,
          lineStyle: { color: "#38bdf8", width: 2 },
        },
        {
          name: "技能提取器",
          type: "line" as const,
          data: extractorHistory.map((r) => r.average),
          smooth: true,
          showSymbol: false,
          lineStyle: { color: "#f59e0b", width: 2 },
        },
      ],
    };
  }, [injectorHistory, extractorHistory]);

  const klineOption = useMemo(() => {
    const markData: { name: string; yAxis: number; lineStyle: { color: string; type: "dashed" } }[] = [];
    if (klineMeta.sell && klineMeta.sell > 0) {
      markData.push({ name: "最新卖价", yAxis: klineMeta.sell, lineStyle: { color: "#ff6b2b", type: "dashed" } });
    }
    if (klineMeta.buy && klineMeta.buy > 0) {
      markData.push({ name: "最新买价", yAxis: klineMeta.buy, lineStyle: { color: "#34d399", type: "dashed" } });
    }
    return {
      legend: { top: 0, left: 8, textStyle: { fontSize: 10 } },
      dataZoom: [
        { type: "inside" as const, xAxisIndex: [0, 1], start: 20, end: 100 },
        { type: "slider" as const, xAxisIndex: [0, 1], bottom: 4, height: 14, start: 20, end: 100 },
      ],
      grid: [
        { left: 66, right: 16, top: 26, height: "50%" },
        { left: 66, right: 16, top: "64%", height: "16%" },
      ],
      xAxis: [
        { type: "category" as const, data: klineData.map((r) => r.date), gridIndex: 0, axisLabel: { show: false }, axisTick: { show: false } },
        { type: "category" as const, data: klineData.map((r) => r.date), gridIndex: 1, axisLabel: { show: true, fontSize: 10 } },
      ],
      yAxis: [
        { type: "value" as const, scale: true, gridIndex: 0 },
        { type: "value" as const, gridIndex: 1, splitNumber: 2, axisLabel: { show: false } },
      ],
      series: [
        {
          name: "K线",
          type: "candlestick" as const,
          data: klineData.map((r) => [r.open, r.close, r.low, r.high]),
          itemStyle: {
            color: "#34d399",
            color0: "#f87171",
            borderColor: "#34d399",
            borderColor0: "#f87171",
          },
          markLine: markData.length > 0 ? { symbol: "none", label: { formatter: "{b}" }, data: markData } : undefined,
          xAxisIndex: 0,
          yAxisIndex: 0,
        },
        {
          name: "MA5",
          type: "line" as const,
          data: klineData.map((r) => r.ma5),
          smooth: true,
          showSymbol: false,
          lineStyle: { width: 1.3, color: "#f59e0b" },
          xAxisIndex: 0,
          yAxisIndex: 0,
        },
        {
          name: "MA10",
          type: "line" as const,
          data: klineData.map((r) => r.ma10),
          smooth: true,
          showSymbol: false,
          lineStyle: { width: 1.3, color: "#38bdf8" },
          xAxisIndex: 0,
          yAxisIndex: 0,
        },
        {
          name: "MA20",
          type: "line" as const,
          data: klineData.map((r) => r.ma20),
          smooth: true,
          showSymbol: false,
          lineStyle: { width: 1.3, color: "#a78bfa" },
          xAxisIndex: 0,
          yAxisIndex: 0,
        },
        {
          name: "成交量",
          type: "bar" as const,
          data: klineData.map((r) => r.volume),
          itemStyle: { color: "rgba(255,107,43,0.45)" },
          xAxisIndex: 1,
          yAxisIndex: 1,
        },
      ],
    };
  }, [klineData, klineMeta.buy, klineMeta.sell]);

  const watchCols = useMemo<ColumnDef<WatchItem, unknown>[]>(
    () => [
      { header: "Type ID", accessorKey: "type_id", size: 75 },
      {
        header: "物品名称",
        accessorKey: "name",
        size: 160,
        cell: (c) => (
          <button
            type="button"
            className="text-left text-[var(--primary)] hover:underline cursor-pointer"
            onClick={() => setDrawer({ type_id: c.row.original.type_id, name: String(c.getValue() || `Type #${c.row.original.type_id}`), subtitle: c.row.original.region })}
          >
            {String(c.getValue() || `Type #${c.row.original.type_id}`)}
          </button>
        ),
      },
      { header: "区域", accessorKey: "region", size: 72 },
      { header: "最新买价", accessorKey: "last_buy_price", size: 100, cell: (c) => fmtIsk(c.getValue() as number) },
      { header: "最新卖价", accessorKey: "last_sell_price", size: 100, cell: (c) => fmtIsk(c.getValue() as number) },
      { header: "买价阈值", accessorKey: "buy_threshold", size: 95, cell: (c) => fmtIsk(c.getValue() as number) },
      { header: "卖价阈值", accessorKey: "sell_threshold", size: 95, cell: (c) => fmtIsk(c.getValue() as number) },
      { header: "量比阈值", accessorKey: "volume_ratio_threshold", size: 78, cell: (c) => (c.getValue() != null ? `${c.getValue()}x` : "—") },
      { header: "净价差%", accessorKey: "min_net_spread_pct", size: 78, cell: (c) => (c.getValue() != null ? `${c.getValue()}%` : "—") },
      { header: "备注", accessorKey: "note", size: 140 },
      {
        header: "操作",
        id: "actions",
        size: 165,
        enableSorting: false,
        cell: (c) => {
          const item = c.row.original;
          return (
            <div className="flex items-center gap-1">
              <RhineButton
                size="compact"
                onClick={(e) => {
                  e.stopPropagation();
                  setDrawer({ type_id: item.type_id, name: item.name || `Type #${item.type_id}`, subtitle: item.region });
                }}
              >
                K线
              </RhineButton>
              <RhineButton
                size="compact"
                onClick={(e) => {
                  e.stopPropagation();
                  setEditingTid(item.type_id);
                  setEditBuy(item.buy_threshold != null ? String(item.buy_threshold) : "");
                  setEditSell(item.sell_threshold != null ? String(item.sell_threshold) : "");
                  setEditVolRatio(item.volume_ratio_threshold != null ? String(item.volume_ratio_threshold) : "");
                  setEditMinSpread(item.min_net_spread_pct != null ? String(item.min_net_spread_pct) : "");
                  setEditNote(item.note || "");
                }}
              >
                阈值
              </RhineButton>
              <RhineButton
                size="compact"
                variant="danger"
                onClick={(e) => {
                  e.stopPropagation();
                  setDeleteTarget(item);
                }}
              >
                删
              </RhineButton>
            </div>
          );
        },
      },
    ],
    []
  );

  const indexCols = useMemo<ColumnDef<Record<string, unknown>, unknown>[]>(
    () => [
      { header: "日期", accessorKey: "date", size: 110 },
      { header: "指数 Type ID", accessorKey: "type_id", size: 110 },
      { header: "星域", accessorKey: "region_id", size: 100 },
      { header: "价格", accessorKey: "price", size: 120, cell: (c) => fmtIsk(c.getValue() as number, 2) },
      { header: "成交量", accessorKey: "volume", size: 170, cell: (c) => fmtNum(c.getValue() as number) },
    ],
    []
  );

  const lpCols = useMemo<ColumnDef<LpOffer, unknown>[]>(
    () => [
      { header: "军团", accessorKey: "corp_name", size: 140 },
      {
        header: "兑换物品",
        accessorKey: "name",
        size: 175,
        cell: (c) => (
          <button
            type="button"
            className="text-left text-[var(--primary)] hover:underline cursor-pointer"
            onClick={() => setDrawer({ type_id: c.row.original.type_id, name: c.row.original.name, subtitle: c.row.original.corp_name })}
          >
            {c.row.original.name}
          </button>
        ),
      },
      { header: "数量", accessorKey: "quantity", size: 60, cell: (c) => fmtNum(c.getValue() as number) },
      { header: "LP 消耗", accessorKey: "lp_cost", size: 85, cell: (c) => fmtNum(c.getValue() as number) },
      { header: "ISK 成本", accessorKey: "isk_cost", size: 100, cell: (c) => fmtIsk(c.getValue() as number) },
      { header: lpPriceBasis === "buy" ? "单件买价" : "单件卖价", accessorKey: lpPriceBasis === "buy" ? "buy_price" : "sell_price", size: 100, cell: (c) => fmtIsk(c.getValue() as number) },
      { header: "净利润", accessorKey: "net_profit", size: 105, cell: (c) => fmtIsk(c.getValue() as number) },
      {
        header: "ISK / LP",
        accessorKey: "isk_per_lp",
        size: 100,
        cell: (c) => {
          const val = c.getValue() as number | null;
          if (val === null || val === undefined) return "—";
          return (
            <span className={val >= 1500 ? "text-[var(--accent-green)] font-semibold" : val < 0 ? "text-[var(--accent-red)]" : ""}>
              {fmtNum(val, 0)}
            </span>
          );
        },
      },
      {
        header: "操作",
        id: "lp_actions",
        size: 130,
        enableSorting: false,
        cell: (c) => {
          const row = c.row.original;
          return (
            <div className="flex items-center gap-1">
              <RhineButton
                size="compact"
                onClick={(e) => {
                  e.stopPropagation();
                  void copyToClipboard(`${row.name}* ${row.quantity}`);
                  pushToast("已复制 Multibuy", `${row.name}* ${row.quantity}`, "success");
                }}
              >
                复制
              </RhineButton>
              <RhineButton
                size="compact"
                onClick={(e) => {
                  e.stopPropagation();
                  askAi(`请评估 LP 商店兑换项 ${row.name}（军团 ${row.corp_name}，${row.lp_cost} LP，ISK/LP=${row.isk_per_lp ?? "未知"}）的流动性和风险`);
                }}
              >
                问AI
              </RhineButton>
            </div>
          );
        },
      },
    ],
    [lpPriceBasis, askAi, pushToast]
  );

  const macroCols = useMemo<ColumnDef<MacroSector, unknown>[]>(
    () => [
      { header: "板块名称", accessorKey: "name", size: 170 },
      { header: "成分数", accessorKey: "item_count", size: 80, cell: (c) => fmtNum(c.getValue() as number) },
      { header: "日均成交额 (30d)", accessorKey: "daily_isk_30d", size: 140, cell: (c) => fmtIsk(c.getValue() as number) },
      ...(["chg_1d", "chg_7d", "chg_30d", "chg_90d"] as const).map((field, idx) => ({
        header: ["1 日", "7 日", "30 日", "90 日"][idx],
        accessorKey: field,
        size: 95,
        cell: (c: { getValue: () => unknown }) => {
          const val = c.getValue() as number | null | undefined;
          return (
            <span
              className="inline-block w-full text-center px-1 py-0.5 rounded-[1px] font-medium tabular-nums"
              style={{ backgroundColor: heatBg(val) }}
            >
              {fmtPct(val)}
            </span>
          );
        },
      })),
    ],
    []
  );

  const selectedMacroSector = useMemo(
    () => macroSectors.find((s) => s.key === selectedSectorKey) ?? macroSectors[0] ?? null,
    [macroSectors, selectedSectorKey]
  );

  const tabs: { key: PulseTab; label: string }[] = [
    { key: "chains", label: "产业链大盘" },
    { key: "watchlist", label: `关注物品 (${watchlist.length})` },
    { key: "plex_sp", label: "PLEX 与 SP" },
    { key: "lp", label: "LP 商店排行" },
    { key: "macro", label: "宏观风向" },
    { key: "ai_brief", label: "AI 投资建议" },
  ];

  const briefPrompts = [
    { title: "今日综合大盘与工业研判", prompt: "请给我一份今日综合市场大盘、PLEX 走势与我的工业机会研判简报" },
    { title: "关注物品预警诊断", prompt: "请检查我的关注物品列表，给出当前值得关注的买卖点分析" },
    { title: "LP 商店高汇率推荐", prompt: "请分析当前 LP 商店汇率排行，给出兑换优先级建议" },
    { title: "异动商品风险提示", prompt: "请列出近期价格异动最明显的商品并分析风险与机会" },
  ];

  return (
    <div className="relative flex w-full h-full min-h-0 overflow-hidden">
      <div className="flex flex-col flex-1 p-3 gap-3 min-w-0 min-h-0">
        <div className="flex items-center justify-between gap-2 flex-wrap shrink-0">
          <div className="flex items-center gap-1.5 flex-wrap">
            {tabs.map((t) => (
              <RhineButton key={t.key} variant={tab === t.key ? "primary" : "default"} onClick={() => setTab(t.key)}>
                {t.label}
              </RhineButton>
            ))}
          </div>
          <div className="flex items-center gap-2">
            <RhineButton size="compact" onClick={() => setAdviceDlgOpen(true)}>
              市场建议
            </RhineButton>
            <RhineButton size="compact" onClick={() => setScoreDlgOpen(true)}>
              评分参数
            </RhineButton>
            <RhineBadge tone={overview?.parquet_ready ? "green" : "yellow"}>
              {overview?.parquet_ready ? `Parquet 最新: ${overview.latest_date ?? "—"}` : "SQLite 模式"}
            </RhineBadge>
          </div>
        </div>

        {/* Keep-Alive 6 页签 */}
        <div className="flex-1 min-h-0 relative">
          {/* 1. 产业链大盘 */}
          <div className={tab === "chains" ? "flex flex-col gap-3 h-full min-h-0" : "hidden"}>
            <RhineCard title="市场脉冲 · 产业链大盘" className="shrink-0" rhineFrame>
              <div className="p-2 text-[12px] text-[var(--text-secondary)] flex items-center justify-between flex-wrap gap-2">
                <span>
                  DuckDB + Parquet 切片 {fmtNum(plexHistory.length)} 日 · 指数记录 {overview?.indices.length ?? 0} 条 · 产业链记录{" "}
                  {overview?.chains?.length ?? 0} 条
                </span>
                <RhineButton size="compact" onClick={() => setDrawer({ type_id: 44992, name: "伊甸币 (PLEX)", subtitle: "Jita" })}>
                  查看 PLEX K 线
                </RhineButton>
              </div>
              <RhineEChart option={plexOption} height={240} />
            </RhineCard>
            <RhineCard title="最新指数快照（点击行查看单品 K 线）" className="flex-1 min-h-0" rhineFrame>
              <RhineDataTable
                data={overview?.indices || []}
                columns={indexCols}
                persistKey="pulse_indices_table"
                emptyText="暂无 market_index_daily 数据"
                onRowClick={(row) => {
                  const tid = Number(row.type_id || 0);
                  if (tid > 0) setDrawer({ type_id: tid, name: `指数成分 #${tid}`, subtitle: `星域 ${row.region_id}` });
                }}
              />
            </RhineCard>
          </div>

          {/* 2. 关注物品 */}
          <div className={tab === "watchlist" ? "flex flex-col gap-3 h-full min-h-0" : "hidden"}>
            <RhineCard title="新增关注物品（支持名称联想或直接输入 Type ID）" className="shrink-0">
              <div className="flex items-end gap-2 flex-wrap p-2 relative">
                <div className="relative w-52">
                  <RhineInput
                    label="物品名称 / Type ID"
                    placeholder="输入名称搜索或 Type ID"
                    value={watchQuery}
                    onChange={(e) => {
                      setWatchQuery(e.target.value);
                      if (/^\d+$/.test(e.target.value.trim())) setNewTypeId(e.target.value.trim());
                    }}
                  />
                  {watchSuggest.length > 0 && (
                    <div className="absolute left-0 right-0 top-full mt-0.5 z-30 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] shadow-xl max-h-48 overflow-auto">
                      {watchSuggest.map((s) => (
                        <button
                          key={s.type_id}
                          type="button"
                          className="w-full px-2.5 py-1.5 text-left text-[12px] hover:bg-[var(--bg-hover)] flex items-center justify-between gap-2 cursor-pointer"
                          onClick={() => {
                            setNewTypeId(String(s.type_id));
                            setWatchQuery(`${s.zh_name} (#${s.type_id})`);
                            setWatchSuggest([]);
                          }}
                        >
                          <span className="truncate">{s.zh_name}</span>
                          <span className="text-[10px] text-[var(--text-secondary)] shrink-0">#{s.type_id}</span>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
                <RhineInput label="区域" value={newRegion} onChange={(e) => setNewRegion(e.target.value)} className="w-20" />
                <RhineInput label="买价阈值" placeholder="可选" value={newBuyTh} onChange={(e) => setNewBuyTh(e.target.value)} className="w-24" />
                <RhineInput label="卖价阈值" placeholder="可选" value={newSellTh} onChange={(e) => setNewSellTh(e.target.value)} className="w-24" />
                <RhineInput label="量比阈值" placeholder="如 2.0" value={newVolRatio} onChange={(e) => setNewVolRatio(e.target.value)} className="w-20" />
                <RhineInput label="净价差%" placeholder="如 8" value={newMinSpread} onChange={(e) => setNewMinSpread(e.target.value)} className="w-20" />
                <RhineInput label="备注" placeholder="可选" value={newNote} onChange={(e) => setNewNote(e.target.value)} className="w-32" />
                <RhineButton variant="primary" onClick={() => void handleAddWatch()}>
                  添加关注
                </RhineButton>
              </div>
              {editingTid !== null && (
                <div className="flex items-end gap-2 flex-wrap px-2 pb-2 pt-1 border-t border-[var(--border)] bg-[var(--bg-surface-light)]/40">
                  <RhineBadge tone="primary">编辑 #{editingTid}</RhineBadge>
                  <RhineInput label="买价阈值" value={editBuy} onChange={(e) => setEditBuy(e.target.value)} className="w-24" />
                  <RhineInput label="卖价阈值" value={editSell} onChange={(e) => setEditSell(e.target.value)} className="w-24" />
                  <RhineInput label="量比阈值" value={editVolRatio} onChange={(e) => setEditVolRatio(e.target.value)} className="w-20" />
                  <RhineInput label="净价差%" value={editMinSpread} onChange={(e) => setEditMinSpread(e.target.value)} className="w-20" />
                  <RhineInput label="备注" value={editNote} onChange={(e) => setEditNote(e.target.value)} className="w-36" />
                  <RhineButton size="compact" variant="primary" onClick={() => void handleSaveThreshold(editingTid)}>
                    保存
                  </RhineButton>
                  <RhineButton size="compact" variant="ghost" onClick={() => setEditingTid(null)}>
                    取消
                  </RhineButton>
                </div>
              )}
            </RhineCard>
            <RhineCard title="关注物品与预警阈值（点击物品查看 K 线 + MA5/10/20）" className="flex-1 min-h-0" rhineFrame>
              <RhineDataTable
                data={watchlist}
                columns={watchCols}
                persistKey="watchlist_table_v3"
                emptyText="暂无关注物品，请在上方搜索添加"
                onRowClick={(row) =>
                  setDrawer({ type_id: row.type_id, name: row.name || `Type #${row.type_id}`, subtitle: row.region })
                }
              />
            </RhineCard>
          </div>

          {/* 3. PLEX 与 SP */}
          <div className={tab === "plex_sp" ? "flex flex-col gap-3 h-full min-h-0 overflow-auto" : "hidden"}>
            <div className="flex items-center justify-between gap-2 flex-wrap shrink-0">
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-2 flex-1 min-w-[280px]">
                <div className="p-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">PLEX 单价 / 500 Omega</div>
                  <div className="text-[14px] font-semibold text-[var(--primary)] tabular-nums mt-0.5">
                    {fmtIsk(plexKpi.latestPlex, 2)} / {fmtIsk(plexKpi.omega500)}
                  </div>
                </div>
                <div className="p-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">技能提取器均价</div>
                  <div className="text-[14px] font-semibold text-[var(--accent-yellow)] tabular-nums mt-0.5">
                    {fmtIsk(plexKpi.latestExt)}
                  </div>
                </div>
                <div className="p-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">大型技能注入器均价</div>
                  <div className="text-[14px] font-semibold text-[var(--accent-cyan)] tabular-nums mt-0.5">
                    {fmtIsk(plexKpi.latestInj)}
                  </div>
                </div>
                <div className="p-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">单管拔脑毛差 (注−提)</div>
                  <div
                    className={`text-[14px] font-semibold tabular-nums mt-0.5 ${
                      plexKpi.extractNet >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
                    }`}
                  >
                    {fmtIsk(plexKpi.extractNet)}
                  </div>
                </div>
              </div>
              <div className="flex items-center gap-1 shrink-0">
                {[30, 90, 180, 365].map((d) => (
                  <RhineButton key={d} size="compact" variant={plexDays === d ? "primary" : "default"} onClick={() => setPlexDays(d)}>
                    {d}d
                  </RhineButton>
                ))}
              </div>
            </div>
            <RhineCard title={`伊甸币 (PLEX) ${plexDays} 日走势与成交量`} className="min-h-[300px]" rhineFrame>
              <RhineEChart option={plexOption} height={260} />
            </RhineCard>
            <RhineCard title="技能注入器 / 提取器价格对照（SP 生态）" className="min-h-[260px]" rhineFrame>
              {injectorHistory.length || extractorHistory.length ? (
                <RhineEChart option={spOption} height={220} />
              ) : (
                <div className="p-6 text-center text-[12px] text-[var(--text-secondary)]">本地暂无技能注入器/提取器历史切片数据</div>
              )}
            </RhineCard>
          </div>

          {/* 4. LP 商店排行 */}
          <div className={tab === "lp" ? "flex flex-col gap-3 h-full min-h-0" : "hidden"}>
            <RhineCard title="LP 商店兑换排行（按 ISK/LP 降序）" className="flex-1 min-h-0 flex flex-col" rhineFrame>
              <div className="flex items-center gap-2 p-2 shrink-0 border-b border-[var(--border)] flex-wrap">
                <RhineSearchField
                  value={lpQuery}
                  onChange={setLpQuery}
                  onSubmit={(v) => loadLp(v)}
                  placeholder="搜索军团名、物品名或 Type ID..."
                  className="w-60"
                />
                <select
                  value={lpPriceBasis}
                  onChange={(e) => setLpPriceBasis(e.target.value as "sell" | "buy")}
                  className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
                >
                  <option value="sell">按卖单估值</option>
                  <option value="buy">按买单估值</option>
                </select>
                <select
                  value={lpOfferType}
                  onChange={(e) => setLpOfferType(e.target.value as "all" | "item" | "bpc")}
                  className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
                >
                  <option value="all">全部类型</option>
                  <option value="item">仅成品物品</option>
                  <option value="bpc">仅蓝图 (BPC)</option>
                </select>
                <RhineInput
                  placeholder="最低净利润 ISK"
                  type="number"
                  value={lpMinProfit}
                  onChange={(e) => setLpMinProfit(e.target.value)}
                  className="w-32"
                />
                <RhineButton size="compact" variant="primary" onClick={() => loadLp(lpQuery)}>
                  刷新排行
                </RhineButton>
                {lpHint && <RhineBadge tone="yellow">{lpHint}</RhineBadge>}
              </div>
              <div className="flex-1 min-h-0">
                <RhineDataTable
                  data={lpOffers}
                  columns={lpCols}
                  persistKey="pulse_lp_table_v2"
                  emptyText={lpHint || "暂无 LP 商店记录"}
                  onRowClick={(row) => setDrawer({ type_id: row.type_id, name: row.name, subtitle: row.corp_name })}
                />
              </div>
            </RhineCard>
          </div>

          {/* 5. 宏观风向多周期染色矩阵 */}
          <div className={tab === "macro" ? "flex flex-col gap-3 h-full min-h-0" : "hidden"}>
            <RhineCard
              title={`宏观风向多周期涨跌幅矩阵${macroDate ? ` · 截至 ${macroDate}` : ""}（可点击表头排序）`}
              className="flex-[3] min-h-0"
              rhineFrame
            >
              <RhineDataTable
                data={macroSectors}
                columns={macroCols}
                persistKey="pulse_macro_table"
                emptyText="暂无宏观板块矩阵数据"
                onRowClick={(row) => setSelectedSectorKey(row.key)}
              />
            </RhineCard>
            <RhineCard
              title={
                selectedMacroSector
                  ? `代表基准商品 · ${selectedMacroSector.name} (${selectedMacroSector.benchmarks?.length ?? 0})`
                  : "代表基准商品（点击上方板块查看）"
              }
              className="flex-[2] min-h-0 overflow-auto"
            >
              {selectedMacroSector?.benchmarks && selectedMacroSector.benchmarks.length > 0 ? (
                <div className="flex flex-wrap gap-2 p-2">
                  {selectedMacroSector.benchmarks.map((b) => (
                    <button
                      key={b.type_id}
                      type="button"
                      onClick={() =>
                        setDrawer({
                          type_id: b.type_id,
                          name: b.name,
                          subtitle: `${selectedMacroSector.name} · 权重 ${b.weight_pct}%`,
                        })
                      }
                      className="px-2.5 py-1.5 text-[12px] rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)]/50 hover:border-[var(--primary)] cursor-pointer flex items-center gap-2"
                    >
                      <span className="font-medium text-[var(--text-bright)]">{b.name}</span>
                      <span className="text-[var(--text-secondary)] tabular-nums">{fmtIsk(b.price, 1)}</span>
                      <span
                        className={`tabular-nums ${(b.chg_7d ?? 0) >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}`}
                      >
                        7d {fmtPct(b.chg_7d)}
                      </span>
                    </button>
                  ))}
                </div>
              ) : (
                <div className="p-6 text-center text-[12px] text-[var(--text-secondary)]">该板块暂无代表基准商品</div>
              )}
            </RhineCard>
          </div>

          {/* 6. AI 投资建议 */}
          <div className={tab === "ai_brief" ? "flex flex-col gap-3 h-full min-h-0" : "hidden"}>
            <RhineCard title="AI 市场研判与投资简报" className="h-full" rhineFrame>
              <div className="p-6 max-w-2xl mx-auto space-y-4 text-[13px] text-[var(--text-secondary)]">
                <div>结合 DuckDB 历史行情、关注列表阈值、LP 商店汇率与工业计划，一键唤醒右侧 AI 流式助手生成结构化研判简报。</div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                  {briefPrompts.map((item) => (
                    <button
                      key={item.title}
                      type="button"
                      onClick={() => askAi(item.prompt)}
                      className="p-3 text-left rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)]/50 hover:border-[var(--primary)] hover:bg-[var(--bg-hover)] transition-colors cursor-pointer space-y-1"
                    >
                      <div className="text-[12px] font-semibold text-[var(--text-bright)]">{item.title}</div>
                      <div className="text-[11px] text-[var(--text-secondary)] line-clamp-2">{item.prompt}</div>
                    </button>
                  ))}
                </div>
              </div>
            </RhineCard>
          </div>
        </div>
      </div>

      {/* 删除关注确认弹窗 */}
      <RhineDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(o) => !o && setDeleteTarget(null)}
        title="确认移除关注物品"
        width={380}
      >
        <div className="space-y-3 text-[12px]">
          <div>
            确定要将 <strong>{deleteTarget?.name || `#${deleteTarget?.type_id}`}</strong> 从关注列表中移除吗？
          </div>
          <div className="flex justify-end gap-2">
            <RhineButton size="compact" onClick={() => setDeleteTarget(null)}>
              取消
            </RhineButton>
            <RhineButton size="compact" variant="danger" onClick={() => void confirmDeleteWatch()}>
              确认移除
            </RhineButton>
          </div>
        </div>
      </RhineDialog>
      <MarketAdviceDialog
        open={adviceDlgOpen}
        onOpenChange={setAdviceDlgOpen}
        onAskAi={(prompt) => askAi(prompt)}
      />
      <ScoreParamsDialog open={scoreDlgOpen} onOpenChange={setScoreDlgOpen} onSaved={() => pushToast("评分参数已保存", "已更新市场监控与 LP 评分权重", "success")} />


      {/* 右侧滑出 PulseDetailDrawer：单品 ECharts K线 + MA5/10/20 + 成交量 */}
      {drawer && (
        <aside className="w-[460px] max-w-[48vw] shrink-0 h-full border-l border-[var(--border)] bg-[var(--bg-surface)] flex flex-col shadow-xl z-20">
          <div className="h-11 px-3 flex items-center justify-between border-b border-[var(--border)] bg-[var(--bg-surface-light)]/50 shrink-0">
            <div className="min-w-0">
              <div className="text-[13px] font-semibold text-[var(--text-bright)] truncate">{drawer.name}</div>
              <div className="text-[10px] text-[var(--text-secondary)] truncate">
                #{drawer.type_id} {drawer.subtitle ? `· ${drawer.subtitle}` : ""}
                {klineMeta.source ? ` · ${klineMeta.source.toUpperCase()}` : ""}
              </div>
            </div>
            <button
              type="button"
              onClick={() => setDrawer(null)}
              className="p-1 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
              aria-label="关闭抽屉"
            >
              <RhineIcon name="x" size={14} />
            </button>
          </div>

          <div className="px-3 py-2 flex items-center justify-between gap-2 border-b border-[var(--border)] shrink-0 text-[11px]">
            <div className="flex items-center gap-3">
              <span>
                买价: <strong className="text-[var(--accent-green)]">{fmtIsk(klineMeta.buy, 2)}</strong>
              </span>
              <span>
                卖价: <strong className="text-[var(--primary)]">{fmtIsk(klineMeta.sell, 2)}</strong>
              </span>
            </div>
            <div className="flex items-center gap-1">
              {[30, 90, 120, 180].map((d) => (
                <RhineButton key={d} size="compact" variant={klineDays === d ? "primary" : "ghost"} onClick={() => setKlineDays(d)}>
                  {d}d
                </RhineButton>
              ))}
            </div>
          </div>

          <div className="flex-1 min-h-0 p-2 flex flex-col">
            {klineLoading ? (
              <div className="flex-1 flex items-center justify-center text-[12px] text-[var(--text-secondary)]">加载 K 线中...</div>
            ) : klineData.length === 0 ? (
              <div className="flex-1 flex items-center justify-center text-[12px] text-[var(--text-secondary)]">暂无该物品历史日线数据</div>
            ) : (
              <RhineEChart option={klineOption} height="100%" />
            )}
          </div>

          <div className="p-2.5 border-t border-[var(--border)] flex items-center justify-between gap-2 shrink-0 flex-wrap">
            <div className="flex items-center gap-1.5">
              <RhineButton
                size="compact"
                onClick={() => {
                  setNewTypeId(String(drawer.type_id));
                  setWatchQuery(`${drawer.name} (#${drawer.type_id})`);
                  if (drawer.subtitle && ["Jita", "Amarr", "Dodixie", "Rens", "Hek"].includes(drawer.subtitle)) setNewRegion(drawer.subtitle);
                  setTab("watchlist");
                  pushToast("关注物品", `已填入 #${drawer.type_id}，可补充阈值后添加`, "info");
                }}
              >
                加入关注
              </RhineButton>
              <RhineButton
                size="compact"
                icon="copy"
                onClick={() => {
                  void copyToClipboard(`${drawer.name}* 1`);
                  pushToast("已复制 Multibuy", `${drawer.name}* 1`, "success");
                }}
              >
                复制 Multibuy
              </RhineButton>
            </div>
            <RhineButton
              size="compact"
              variant="primary"
              icon="star"
              onClick={() => askAi(`请分析 ${drawer.name} (type_id=${drawer.type_id}) 的近期价格走势与买卖机会`)}
            >
              问 AI
            </RhineButton>
          </div>
        </aside>
      )}
    </div>
  );
};
