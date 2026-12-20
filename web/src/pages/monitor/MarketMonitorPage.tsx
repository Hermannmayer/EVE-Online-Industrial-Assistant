/**
 * 市场监控与市场脉冲终端 MarketMonitorPage：6 页签 Keep-Alive + 右侧滑出 PulseDetailDrawer（单品 K 线 + MA5/10/20 + 成交量）。
 */

import React, { useCallback, useEffect, useMemo, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { RhineBadge, RhineButton, RhineCard, RhineInput, RhineSearchField } from "../../components/ui/RhineControls";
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
  last_buy_price?: number | null;
  last_sell_price?: number | null;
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

  const [tab, setTab] = useState<PulseTab>("chains");
  const [overview, setOverview] = useState<{
    parquet_ready: boolean;
    latest_date: string | null;
    indices: Record<string, unknown>[];
    chains?: Record<string, unknown>[];
  } | null>(null);

  const [plexHistory, setPlexHistory] = useState<HistoryPoint[]>([]);
  const [injectorHistory, setInjectorHistory] = useState<HistoryPoint[]>([]);
  const [extractorHistory, setExtractorHistory] = useState<HistoryPoint[]>([]);

  const [watchlist, setWatchlist] = useState<WatchItem[]>([]);
  const [newTypeId, setNewTypeId] = useState("");
  const [newRegion, setNewRegion] = useState("Jita");
  const [newBuyTh, setNewBuyTh] = useState("");
  const [newSellTh, setNewSellTh] = useState("");
  const [newNote, setNewNote] = useState("");
  const [editingTid, setEditingTid] = useState<number | null>(null);
  const [editBuy, setEditBuy] = useState("");
  const [editSell, setEditSell] = useState("");
  const [editNote, setEditNote] = useState("");

  const [macroSectors, setMacroSectors] = useState<MacroSector[]>([]);
  const [macroDate, setMacroDate] = useState<string | null>(null);
  const [expandedSector, setExpandedSector] = useState<string | null>(null);

  const [lpOffers, setLpOffers] = useState<LpOffer[]>([]);
  const [lpHint, setLpHint] = useState<string | null>(null);
  const [lpQuery, setLpQuery] = useState("");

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

  const loadLp = useCallback((q = "") => {
    const qs = q.trim() ? `&q=${encodeURIComponent(q.trim())}` : "";
    void apiGet<{ items: LpOffer[]; hint?: string | null }>(`/api/pulse/lp?limit=120${qs}`)
      .then((res) => {
        setLpOffers(res.items || []);
        setLpHint(res.hint ?? null);
      })
      .catch(() => {
        setLpOffers([]);
        setLpHint("加载 LP 商店数据失败，请稍后重试。");
      });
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
    void apiGet<{
      history: HistoryPoint[];
      sp?: { injector_history?: HistoryPoint[]; extractor_history?: HistoryPoint[] };
    }>("/api/pulse/plex?days=120")
      .then((res) => {
        setPlexHistory(res.history || []);
        setInjectorHistory(res.sp?.injector_history || []);
        setExtractorHistory(res.sp?.extractor_history || []);
      })
      .catch(() => {});
    loadWatchlist();
    void apiGet<{ updated_date?: string | null; sectors?: MacroSector[] }>("/api/pulse/macro")
      .then((res) => {
        setMacroSectors(res.sectors || []);
        setMacroDate(res.updated_date ?? null);
      })
      .catch(() => {});
    loadLp("");
  }, [loadWatchlist, loadLp]);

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
    const tid = Number(newTypeId.trim());
    if (!Number.isInteger(tid) || tid <= 0) {
      pushToast("关注物品", "请输入有效的正整数 Type ID", "warning");
      return;
    }
    try {
      await apiSend("POST", "/api/pulse/watchlist", {
        type_id: tid,
        region: newRegion,
        buy_threshold: newBuyTh.trim() ? Number(newBuyTh) : null,
        sell_threshold: newSellTh.trim() ? Number(newSellTh) : null,
        note: newNote.trim(),
      });
      setNewTypeId("");
      setNewBuyTh("");
      setNewSellTh("");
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
        note: editNote,
      });
      setEditingTid(null);
      loadWatchlist();
      pushToast("关注物品", `已更新 #${typeId} 阈值与备注`, "success");
    } catch (err) {
      pushToast("关注物品", `更新失败：${String(err)}`, "error");
    }
  };

  const handleDeleteWatch = async (typeId: number) => {
    try {
      await apiSend("DELETE", `/api/pulse/watchlist/${typeId}`);
      loadWatchlist();
      pushToast("关注物品", `已移除 #${typeId}`, "info");
    } catch (err) {
      pushToast("关注物品", `移除失败：${String(err)}`, "error");
    }
  };

  const plexOption = useMemo(
    () => ({
      legend: { top: 0, right: 16, textStyle: { fontSize: 11 } },
      grid: [
        { left: 64, right: 24, top: 32, height: "54%" },
        { left: 64, right: 24, top: "74%", height: "18%" },
      ],
      xAxis: [
        { type: "category" as const, data: plexHistory.map((r) => r.date), gridIndex: 0 },
        { type: "category" as const, data: plexHistory.map((r) => r.date), gridIndex: 1, axisLabel: { show: false } },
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
      legend: { top: 0, right: 16, textStyle: { fontSize: 11 } },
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

  const klineOption = useMemo(
    () => ({
      legend: { top: 0, left: 8, textStyle: { fontSize: 10 } },
      dataZoom: [
        { type: "inside" as const, xAxisIndex: [0, 1], start: 20, end: 100 },
        { type: "slider" as const, xAxisIndex: [0, 1], bottom: 4, height: 14, start: 20, end: 100 },
      ],
      grid: [
        { left: 62, right: 16, top: 30, height: "54%" },
        { left: 62, right: 16, top: "73%", height: "15%" },
      ],
      xAxis: [
        { type: "category" as const, data: klineData.map((r) => r.date), gridIndex: 0 },
        { type: "category" as const, data: klineData.map((r) => r.date), gridIndex: 1, axisLabel: { show: false } },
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
    }),
    [klineData]
  );

  const watchCols = useMemo<ColumnDef<WatchItem, unknown>[]>(
    () => [
      { header: "Type ID", accessorKey: "type_id", size: 80 },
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
      { header: "区域", accessorKey: "region", size: 78 },
      { header: "最新买价", accessorKey: "last_buy_price", size: 105, cell: (c) => fmtIsk(c.getValue() as number) },
      { header: "最新卖价", accessorKey: "last_sell_price", size: 105, cell: (c) => fmtIsk(c.getValue() as number) },
      { header: "买价阈值", accessorKey: "buy_threshold", size: 100, cell: (c) => fmtIsk(c.getValue() as number) },
      { header: "卖价阈值", accessorKey: "sell_threshold", size: 100, cell: (c) => fmtIsk(c.getValue() as number) },
      { header: "备注", accessorKey: "note", size: 170 },
      {
        header: "操作",
        id: "actions",
        size: 175,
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
                  void handleDeleteWatch(item.type_id);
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
      { header: "成交量", accessorKey: "volume", size: 120, cell: (c) => fmtNum(c.getValue() as number) },
    ],
    []
  );

  const lpCols = useMemo<ColumnDef<LpOffer, unknown>[]>(
    () => [
      { header: "军团", accessorKey: "corp_name", size: 150 },
      {
        header: "兑换物品",
        accessorKey: "name",
        size: 180,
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
      { header: "数量", accessorKey: "quantity", size: 65, cell: (c) => fmtNum(c.getValue() as number) },
      { header: "LP 消耗", accessorKey: "lp_cost", size: 90, cell: (c) => fmtNum(c.getValue() as number) },
      { header: "ISK 成本", accessorKey: "isk_cost", size: 105, cell: (c) => fmtIsk(c.getValue() as number) },
      { header: "单件卖价", accessorKey: "sell_price", size: 105, cell: (c) => fmtIsk(c.getValue() as number) },
      { header: "净利润", accessorKey: "net_profit", size: 110, cell: (c) => fmtIsk(c.getValue() as number) },
      {
        header: "ISK / LP",
        accessorKey: "isk_per_lp",
        size: 110,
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
    ],
    []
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
          <RhineBadge tone={overview?.parquet_ready ? "green" : "yellow"}>
            {overview?.parquet_ready ? `Parquet 最新: ${overview.latest_date ?? "—"}` : "SQLite 模式"}
          </RhineBadge>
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
            <RhineCard title="新增关注物品" className="shrink-0">
              <div className="flex items-end gap-2 flex-wrap p-2">
                <RhineInput label="Type ID" placeholder="如 34 / 44992" value={newTypeId} onChange={(e) => setNewTypeId(e.target.value)} className="w-28" />
                <RhineInput label="区域" value={newRegion} onChange={(e) => setNewRegion(e.target.value)} className="w-24" />
                <RhineInput label="目标买价" placeholder="可选" value={newBuyTh} onChange={(e) => setNewBuyTh(e.target.value)} className="w-28" />
                <RhineInput label="目标卖价" placeholder="可选" value={newSellTh} onChange={(e) => setNewSellTh(e.target.value)} className="w-28" />
                <RhineInput label="备注" placeholder="可选" value={newNote} onChange={(e) => setNewNote(e.target.value)} className="w-40" />
                <RhineButton variant="primary" onClick={() => void handleAddWatch()}>
                  添加关注
                </RhineButton>
              </div>
              {editingTid !== null && (
                <div className="flex items-end gap-2 flex-wrap px-2 pb-2 pt-1 border-t border-[var(--border)] bg-[var(--bg-surface-light)]/40">
                  <RhineBadge tone="primary">编辑 #{editingTid}</RhineBadge>
                  <RhineInput label="买价阈值" value={editBuy} onChange={(e) => setEditBuy(e.target.value)} className="w-28" />
                  <RhineInput label="卖价阈值" value={editSell} onChange={(e) => setEditSell(e.target.value)} className="w-28" />
                  <RhineInput label="备注" value={editNote} onChange={(e) => setEditNote(e.target.value)} className="w-44" />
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
                persistKey="watchlist_table_v2"
                emptyText="暂无关注物品，请在上方输入 Type ID 添加"
                onRowClick={(row) =>
                  setDrawer({ type_id: row.type_id, name: row.name || `Type #${row.type_id}`, subtitle: row.region })
                }
              />
            </RhineCard>
          </div>

          {/* 3. PLEX 与 SP */}
          <div className={tab === "plex_sp" ? "flex flex-col gap-3 h-full min-h-0 overflow-auto" : "hidden"}>
            <RhineCard title="伊甸币 (PLEX) 120 日走势与成交量（DuckDB Parquet）" className="min-h-[300px]" rhineFrame>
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
              <div className="flex items-center gap-2 p-2 shrink-0 border-b border-[var(--border)]">
                <RhineSearchField
                  value={lpQuery}
                  onChange={setLpQuery}
                  onSubmit={(v) => loadLp(v)}
                  placeholder="搜索军团名、物品名或 Type ID..."
                  className="w-72"
                />
                <RhineButton size="compact" onClick={() => loadLp(lpQuery)}>
                  刷新排行
                </RhineButton>
                {lpHint && <RhineBadge tone="yellow">{lpHint}</RhineBadge>}
              </div>
              <div className="flex-1 min-h-0">
                <RhineDataTable
                  data={lpOffers}
                  columns={lpCols}
                  persistKey="pulse_lp_table"
                  emptyText={lpHint || "暂无 LP 商店记录"}
                  onRowClick={(row) => setDrawer({ type_id: row.type_id, name: row.name, subtitle: row.corp_name })}
                />
              </div>
            </RhineCard>
          </div>

          {/* 5. 宏观风向多周期染色矩阵 */}
          <div className={tab === "macro" ? "flex flex-col gap-3 h-full min-h-0 overflow-auto" : "hidden"}>
            <RhineCard
              title={`宏观风向多周期涨跌幅矩阵${macroDate ? ` · 截至 ${macroDate}` : ""}`}
              className="flex-1 min-h-0 overflow-auto"
              rhineFrame
            >
              {macroSectors.length === 0 ? (
                <div className="p-8 text-center text-[12px] text-[var(--text-secondary)]">暂无宏观板块矩阵数据</div>
              ) : (
                <div className="overflow-auto">
                  <table className="w-full text-[12px] border-collapse">
                    <thead>
                      <tr className="border-b border-[var(--border)] text-[var(--text-secondary)] text-left bg-[var(--bg-surface-light)]/40">
                        <th className="p-2">板块名称</th>
                        <th className="p-2 text-right">成分数</th>
                        <th className="p-2 text-right">日均成交额 (30d)</th>
                        <th className="p-2 text-center">1 日</th>
                        <th className="p-2 text-center">7 日</th>
                        <th className="p-2 text-center">30 日</th>
                        <th className="p-2 text-center">90 日</th>
                        <th className="p-2 text-center">基准</th>
                      </tr>
                    </thead>
                    <tbody>
                      {macroSectors.map((sec) => {
                        const isOpen = expandedSector === sec.key;
                        return (
                          <React.Fragment key={sec.key}>
                            <tr className="border-b border-[var(--border)]/60 hover:bg-[var(--bg-hover)]/40">
                              <td className="p-2 font-medium text-[var(--text-bright)]">{sec.name}</td>
                              <td className="p-2 text-right tabular-nums">{sec.item_count}</td>
                              <td className="p-2 text-right tabular-nums">{fmtIsk(sec.daily_isk_30d)}</td>
                              {[sec.chg_1d, sec.chg_7d, sec.chg_30d, sec.chg_90d].map((val, idx) => (
                                <td
                                  key={idx}
                                  className="p-2 text-center tabular-nums font-medium border-x border-[var(--border)]/20"
                                  style={{ backgroundColor: heatBg(val) }}
                                >
                                  {fmtPct(val)}
                                </td>
                              ))}
                              <td className="p-2 text-center">
                                {sec.benchmarks && sec.benchmarks.length > 0 ? (
                                  <RhineButton
                                    size="compact"
                                    variant="ghost"
                                    onClick={() => setExpandedSector(isOpen ? null : sec.key)}
                                  >
                                    {isOpen ? "收起" : "展开"}
                                  </RhineButton>
                                ) : (
                                  "—"
                                )}
                              </td>
                            </tr>
                            {isOpen && sec.benchmarks && (
                              <tr className="bg-[var(--bg-dark)]/40 border-b border-[var(--border)]">
                                <td colSpan={8} className="p-2">
                                  <div className="flex flex-wrap gap-1.5">
                                    {sec.benchmarks.map((b) => (
                                      <button
                                        key={b.type_id}
                                        type="button"
                                        onClick={() => setDrawer({ type_id: b.type_id, name: b.name, subtitle: `${sec.name} · 权重 ${b.weight_pct}%` })}
                                        className="px-2 py-1 text-[11px] rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] hover:border-[var(--primary)] cursor-pointer flex items-center gap-1.5"
                                      >
                                        <span>{b.name}</span>
                                        <span className="text-[var(--text-secondary)]">{fmtIsk(b.price, 1)}</span>
                                        <span
                                          className={
                                            (b.chg_7d ?? 0) >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
                                          }
                                        >
                                          {fmtPct(b.chg_7d)}
                                        </span>
                                      </button>
                                    ))}
                                  </div>
                                </td>
                              </tr>
                            )}
                          </React.Fragment>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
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

          <div className="p-2.5 border-t border-[var(--border)] flex items-center justify-between gap-2 shrink-0">
            <RhineButton
              size="compact"
              onClick={() => {
                setNewTypeId(String(drawer.type_id));
                setTab("watchlist");
                pushToast("关注物品", `已填入 #${drawer.type_id}，可补充阈值后添加`, "info");
              }}
            >
              加入关注
            </RhineButton>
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
