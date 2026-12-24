/**
 * 物品查询页（三态）：
 * 1) 空闲仪表盘（3 栏可拖分割：产线占用 | 资产折线图 + 时间维度 | 挂单列表）
 * 2) 2×2 四宫格物品详情（5 大贸易中心买卖对比 | 精炼产物 | 制造 BOM 材料 | 90 日历史行情）
 * 3) 全物品目录（类别筛选 + 关键词搜索）
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard } from "../../lib/desktop";
import { TRADE_HUBS } from "../../theme/tokens";
import { RhineBadge, RhineButton, RhineCard, RhineSearchField, RhineSplitView } from "../../components/ui/RhineControls";
import { RhineDataTable } from "../../components/table/RhineDataTable";
import { RhineEChart } from "../../components/chart/RhineEChart";
import { useShellStore } from "../../stores/useShellStore";
import { CompareItemsDialog } from "../../components/dialogs/AdvancedDialogs";

interface SuggestItem {
  type_id: number;
  zh_name: string;
  en_name: string;
  group_name?: string;
  volume?: number;
}

interface HubPrice {
  region_name: string;
  sell_price: number;
  buy_price: number;
  avg_price: number;
}

interface HistoryRow {
  date: string;
  average: number;
  highest: number;
  lowest: number;
  volume: number;
}

interface MaterialRow {
  type_id: number;
  name: string;
  quantity: number;
  sell_price: number;
  buy_price: number;
  sell_total: number;
  buy_total: number;
}

interface ItemDetailResp {
  item: { type_id: number; zh_name?: string; en_name?: string; volume?: number; group_name?: string; category_name?: string };
  region: string;
  hub_prices: HubPrice[];
  history: HistoryRow[];
  price_snapshot: Record<string, number | null>;
  manufacturing: Record<string, unknown> | null;
  refine_materials?: MaterialRow[];
  bom_materials?: MaterialRow[];
}

interface OccupancyRow {
  name?: string;
  char_name?: string;
  character?: string;
  statusText?: string;
  statusToken?: string;
  lines?: { line: string; label: string; active: number; max: number; cap: number }[];
  line_type?: string;
  used?: number;
  max?: number;
  mfg_active?: number;
  mfg_max?: number;
}

interface DashboardResp {
  range_key: string;
  occupancy: { summary?: string; slot_total?: number; rows?: OccupancyRow[] } | OccupancyRow[];
  buy_orders: Record<string, unknown>[];
  sell_orders: Record<string, unknown>[];
  asset_history: Record<string, unknown>[];
  parquet_ready: boolean;
}

const HISTORY_STORAGE_KEY = "eve_query_search_history_v1";

export const QueryPage: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const askAi = useShellStore((s) => s.askAi);
  const queryEventTick = useShellStore(
    (s) =>
      (s.eventVersion.prices_updated || 0) +
      (s.eventVersion.plans_changed || 0) +
      (s.eventVersion.inventory_changed || 0)
  );
  const pricesTick = useShellStore((s) => s.eventVersion.prices_updated || 0);
  const prevQueryTick = useRef(queryEventTick);
  const prevPricesTick = useRef(pricesTick);

  const [queryText, setQueryText] = useState("");
  const [region, setRegion] = useState("Jita");
  const [suggestions, setSuggestions] = useState<SuggestItem[]>([]);
  const [showHistoryDropdown, setShowHistoryDropdown] = useState(false);
  const [searchHistory, setSearchHistory] = useState<SuggestItem[]>(() => {
    try {
      const raw = localStorage.getItem(HISTORY_STORAGE_KEY);
      return raw ? (JSON.parse(raw) as SuggestItem[]) : [];
    } catch {
      return [];
    }
  });
  const [showAllItems, setShowAllItems] = useState(false);
  const [compareOpen, setCompareOpen] = useState(false);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<ItemDetailResp | null>(null);
  const [bomQty, setBomQty] = useState(1);

  const [rangeKey, setRangeKey] = useState<"7d" | "month" | "year" | "all">("month");
  const [dashboard, setDashboard] = useState<DashboardResp | null>(null);

  const [allItems, setAllItems] = useState<SuggestItem[]>([]);
  const [allCategories, setAllCategories] = useState<string[]>([]);
  const [allCategory, setAllCategory] = useState("");
  const [allSearch, setAllSearch] = useState("");

  const loadDashboard = useCallback(
    (rk: string = rangeKey) => {
      void apiGet<DashboardResp>(`/api/query/dashboard?range_key=${encodeURIComponent(rk)}`)
        .then(setDashboard)
        .catch(() => {});
    },
    [rangeKey]
  );

  useEffect(() => {
    loadDashboard(rangeKey);
  }, [rangeKey, loadDashboard]);

  useEffect(() => {
    if (prevQueryTick.current === queryEventTick) return;
    prevQueryTick.current = queryEventTick;
    loadDashboard(rangeKey);
  }, [queryEventTick, rangeKey, loadDashboard]);

  useEffect(() => {
    if (prevPricesTick.current === pricesTick) return;
    prevPricesTick.current = pricesTick;
    if (!selectedId) return;
    void apiGet<ItemDetailResp>(`/api/query/item/${selectedId}?region=${encodeURIComponent(region)}`)
      .then(setDetail)
      .catch(() => {});
  }, [pricesTick, selectedId, region]);

  useEffect(() => {
    if (!selectedId) return;
    void apiGet<ItemDetailResp>(`/api/query/item/${selectedId}?region=${encodeURIComponent(region)}`)
      .then(setDetail)
      .catch((err) => pushToast("查询失败", String(err), "error"));
  }, [selectedId, region, pushToast]);

  useEffect(() => {
    if (!showAllItems) return;
    const qs = new URLSearchParams({ q: allSearch, category: allCategory, limit: "300" });
    void apiGet<{ items: SuggestItem[]; categories?: string[] }>(`/api/query/all-items?${qs.toString()}`)
      .then((res) => {
        setAllItems(res.items || []);
        if (res.categories && res.categories.length > 0) setAllCategories(res.categories);
      })
      .catch(() => {});
  }, [showAllItems, allSearch, allCategory]);

  const selectItem = (item: SuggestItem) => {
    setSelectedId(item.type_id);
    setShowAllItems(false);
    setQueryText(item.zh_name || item.en_name);
    setSuggestions([]);
    setShowHistoryDropdown(false);
    setBomQty(1);
    setSearchHistory((prev) => {
      const next = [item, ...prev.filter((x) => x.type_id !== item.type_id)].slice(0, 12);
      try {
        localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(next));
      } catch {
        // ignore
      }
      return next;
    });
  };

  const occupancyRows: OccupancyRow[] = useMemo(() => {
    const occ = dashboard?.occupancy;
    if (!occ) return [];
    if (Array.isArray(occ)) return occ;
    return Array.isArray(occ.rows) ? occ.rows : [];
  }, [dashboard]);

  const occupancySummary = useMemo(() => {
    const occ = dashboard?.occupancy;
    if (occ && !Array.isArray(occ) && occ.summary) return occ.summary;
    return `共 ${occupancyRows.length} 条占用记录`;
  }, [dashboard, occupancyRows]);

  const assetChartOption = useMemo(() => {
    const rows = dashboard?.asset_history ?? [];
    const dates = rows.map((r) => String(r.snap_date ?? r.date ?? ""));
    const pick = (key: string) => rows.map((r) => Number(r[key] ?? 0));
    return {
      legend: { top: 2, textStyle: { color: "#8b95a7", fontSize: 10 } },
      grid: { left: 56, right: 16, top: 32, bottom: 26 },
      xAxis: { type: "category" as const, data: dates },
      yAxis: { type: "value" as const, scale: true },
      series: [
        { name: "总计资产", type: "line" as const, data: pick("total"), smooth: true, showSymbol: false, lineStyle: { width: 2, color: "#ff6b2b" } },
        { name: "挂单金额", type: "line" as const, data: pick("orders"), smooth: true, showSymbol: false, lineStyle: { width: 1.5, color: "#34d399" } },
        { name: "库存材料", type: "line" as const, data: pick("inventory"), smooth: true, showSymbol: false, lineStyle: { width: 1.5, color: "#22d3ee" } },
        { name: "钱包余额", type: "line" as const, data: pick("wallet"), smooth: true, showSymbol: false, lineStyle: { width: 1.5, color: "#f5b82e" } },
      ],
    };
  }, [dashboard]);

  const chartOption = useMemo(() => {
    const rows = detail?.history ?? [];
    return {
      grid: [
        { left: 56, right: 20, top: 18, height: "58%" },
        { left: 56, right: 20, top: "76%", height: "16%" },
      ],
      xAxis: [
        { type: "category" as const, data: rows.map((r) => r.date), gridIndex: 0 },
        { type: "category" as const, data: rows.map((r) => r.date), gridIndex: 1, axisLabel: { show: false } },
      ],
      yAxis: [
        { type: "value" as const, scale: true, gridIndex: 0 },
        { type: "value" as const, gridIndex: 1, splitNumber: 2, axisLabel: { show: false } },
      ],
      series: [
        {
          name: "均价",
          type: "line" as const,
          data: rows.map((r) => r.average),
          smooth: true,
          showSymbol: false,
          lineStyle: { color: "#ff6b2b", width: 2 },
          xAxisIndex: 0,
          yAxisIndex: 0,
        },
        {
          name: "成交量",
          type: "bar" as const,
          data: rows.map((r) => r.volume),
          itemStyle: { color: "rgba(34, 211, 238, 0.45)" },
          xAxisIndex: 1,
          yAxisIndex: 1,
        },
      ],
    };
  }, [detail]);

  const allCols = useMemo<ColumnDef<SuggestItem, unknown>[]>(
    () => [
      { header: "Type ID", accessorKey: "type_id", size: 88 },
      { header: "物品名称", accessorKey: "zh_name", size: 220 },
      { header: "英文名", accessorKey: "en_name", size: 220 },
      { header: "类别", accessorKey: "group_name", size: 140 },
      { header: "体积 (m³)", accessorKey: "volume", size: 100, cell: (c) => fmtNum(c.getValue() as number, 2) },
    ],
    []
  );

  const openOrderCols = useMemo<ColumnDef<Record<string, unknown>, unknown>[]>(
    () => [
      { header: "物品", accessorKey: "name", size: 150, cell: (c) => String(c.getValue() ?? c.row.original.type_id ?? "—") },
      { header: "价格", accessorKey: "price", size: 110, cell: (c) => fmtIsk(c.getValue() as number, 2) },
      {
        header: "剩余 / 总量",
        id: "vol",
        size: 95,
        cell: (c) => `${fmtNum(c.row.original.volume_remain as number)} / ${fmtNum(c.row.original.volume_total as number)}`,
      },
      { header: "位置", accessorKey: "location_name", size: 120, cell: (c) => String(c.getValue() ?? c.row.original.location_id ?? "—") },
      { header: "角色", accessorKey: "char_name", size: 90, cell: (c) => String(c.getValue() ?? c.row.original.character_name ?? "—") },
    ],
    []
  );

  const matCols = useMemo<ColumnDef<MaterialRow, unknown>[]>(
    () => [
      { header: "材料名称", accessorKey: "name", size: 170 },
      { header: "数量", accessorKey: "quantity", size: 80, cell: (c) => fmtNum((c.getValue() as number) * bomQty) },
      { header: "卖单价", accessorKey: "sell_price", size: 100, cell: (c) => fmtIsk(c.getValue() as number, 2) },
      {
        header: "卖价小计",
        accessorKey: "sell_total",
        size: 110,
        cell: (c) => <span className="text-[var(--accent-green)]">{fmtIsk((c.getValue() as number) * bomQty, 2)}</span>,
      },
      {
        header: "买价小计",
        accessorKey: "buy_total",
        size: 110,
        cell: (c) => <span className="text-[var(--accent-yellow)]">{fmtIsk((c.getValue() as number) * bomQty, 2)}</span>,
      },
    ],
    [bomQty]
  );

  const refineCols = useMemo<ColumnDef<MaterialRow, unknown>[]>(
    () => [
      { header: "精炼产物", accessorKey: "name", size: 160 },
      { header: "基础产出", accessorKey: "quantity", size: 80, cell: (c) => fmtNum(c.getValue() as number) },
      { header: "卖单价", accessorKey: "sell_price", size: 100, cell: (c) => fmtIsk(c.getValue() as number, 2) },
      { header: "卖价合计", accessorKey: "sell_total", size: 110, cell: (c) => fmtIsk(c.getValue() as number, 2) },
    ],
    []
  );

  const dropdownList = suggestions.length > 0 ? suggestions : showHistoryDropdown && !queryText.trim() ? searchHistory : [];

  return (
    <div className="flex flex-col w-full h-full p-3 gap-3 min-h-0">
      {/* 顶部检索条（全物品模式下隐藏重复搜索框，与 QML 一致） */}
      <div className="flex items-center gap-2 shrink-0 flex-wrap">
        {!showAllItems && (
          <div className="relative flex items-center gap-1.5">
            <div onFocus={() => setShowHistoryDropdown(true)} onBlur={() => window.setTimeout(() => setShowHistoryDropdown(false), 180)}>
              <RhineSearchField
                value={queryText}
                onChange={setQueryText}
                onDebouncedChange={async (q) => {
                  if (!q.trim()) {
                    setSuggestions([]);
                    return;
                  }
                  const list = await apiGet<SuggestItem[]>(`/api/query/suggest?q=${encodeURIComponent(q)}&limit=15`);
                  setSuggestions(list || []);
                }}
                placeholder="输入中文名 / 英文名 / Type ID 查询..."
                className="w-80"
              />
            </div>
            {(queryText || selectedId) && (
              <RhineButton
                size="compact"
                onClick={() => {
                  setQueryText("");
                  setSuggestions([]);
                  setSelectedId(null);
                  setDetail(null);
                }}
              >
                清空
              </RhineButton>
            )}
            {dropdownList.length > 0 && (
              <div className="absolute left-0 top-full mt-1 z-40 w-96 max-h-72 overflow-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl">
                {suggestions.length === 0 && (
                  <div className="px-3 py-1 text-[10px] text-[var(--text-secondary)] border-b border-[var(--border)]">
                    最近查询历史
                  </div>
                )}
                {dropdownList.map((s) => (
                  <button
                    key={s.type_id}
                    type="button"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => selectItem(s)}
                    className="w-full text-left px-3 py-1.5 text-[12px] hover:bg-[var(--bg-hover)] flex items-center justify-between cursor-pointer border-b border-[var(--border)]/30 last:border-b-0"
                  >
                    <span className="truncate">{s.zh_name || s.en_name}</span>
                    <span className="text-[10px] text-[var(--text-secondary)] font-mono ml-2">#{s.type_id}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        <select
          value={region}
          onChange={(e) => setRegion(e.target.value)}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
        >
          {TRADE_HUBS.map((h) => (
            <option key={h.name} value={h.name}>{h.label}</option>
          ))}
        </select>

        <RhineButton
          variant={showAllItems ? "primary" : "default"}
          icon="magnifying-glass"
          onClick={() => setShowAllItems((v) => !v)}
        >
          {showAllItems ? "返回看板" : "全物品浏览"}
        </RhineButton>

        <RhineButton onClick={() => setCompareOpen(true)}>
          物品对比
        </RhineButton>

        {selectedId && !showAllItems && (
          <>
            <RhineButton onClick={() => setSelectedId(null)}>回到仪表盘</RhineButton>
            <RhineButton
              size="compact"
              onClick={async () => {
                const p = detail?.price_snapshot?.sell_price;
                if (p) {
                  await copyToClipboard(String(p));
                  pushToast("已复制卖单价", fmtIsk(p, 2), "info");
                }
              }}
            >
              复制卖单价
            </RhineButton>
            <RhineButton
              size="compact"
              onClick={async () => {
                const p = detail?.price_snapshot?.buy_price;
                if (p) {
                  await copyToClipboard(String(p));
                  pushToast("已复制买单价", fmtIsk(p, 2), "info");
                }
              }}
            >
              复制买单价
            </RhineButton>
            <RhineButton
              icon="star"
              onClick={() =>
                askAi(`请帮我分析物品 ${detail?.item.zh_name || selectedId} (type_id=${selectedId}) 在 ${region} 的市场行情与制造利润机会`)
              }
            >
              问 AI 分析
            </RhineButton>
          </>
        )}
      </div>

      {/* 主体三态 */}
      <div className="flex-1 min-h-0">
        {showAllItems ? (
          <RhineCard
            title={`全物品目录 (${allItems.length})`}
            className="h-full"
            extra={
              <div className="flex items-center gap-2">
                <select
                  value={allCategory}
                  onChange={(e) => setAllCategory(e.target.value)}
                  className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-0.5 text-[11px] max-w-[160px]"
                >
                  <option value="">全部类别</option>
                  {allCategories.map((c) => (
                    <option key={c} value={c}>{c}</option>
                  ))}
                </select>
                <RhineSearchField
                  value={allSearch}
                  onChange={setAllSearch}
                  placeholder="筛选物品..."
                  className="w-56"
                />
              </div>
            }
          >
            <RhineDataTable
              data={allItems}
              columns={allCols}
              persistKey="query_all_items"
              onRowDoubleClick={(row) => selectItem(row)}
            />
          </RhineCard>
        ) : selectedId && detail ? (
          <RhineSplitView
            direction="vertical"
            initialRatio={0.48}
            first={
              <RhineSplitView
                direction="horizontal"
                initialRatio={0.5}
                first={
                  <RhineCard
                    title={`${detail.item.zh_name || detail.item.en_name} (#${detail.item.type_id}) — 5 大贸易中心报价`}
                    className="h-full mr-1"
                    rhineFrame
                    extra={<RhineBadge tone="cyan">体积 {fmtNum(detail.item.volume, 2)} m³</RhineBadge>}
                  >
                    <div className="p-3 space-y-2.5 overflow-auto h-full">
                      {TRADE_HUBS.map((hub) => {
                        const row = detail.hub_prices.find((p) => p.region_name === hub.name);
                        const maxSell = Math.max(1, ...detail.hub_prices.map((p) => p.sell_price || 0));
                        const maxBuy = Math.max(1, ...detail.hub_prices.map((p) => p.buy_price || 0));
                        const sellPct = row?.sell_price ? Math.min(100, (row.sell_price / maxSell) * 100) : 0;
                        const buyPct = row?.buy_price ? Math.min(100, (row.buy_price / maxBuy) * 100) : 0;
                        return (
                          <div key={hub.name} className="space-y-1 text-[12px]">
                            <div className="flex items-center justify-between">
                              <span className="flex items-center gap-1.5">
                                <span className="w-2 h-2 rounded-full" style={{ background: hub.color }} />
                                {hub.label}
                              </span>
                              <span className="tabular-nums">
                                卖 <b className="text-[var(--accent-green)]">{fmtIsk(row?.sell_price, 2)}</b> / 买{" "}
                                <b className="text-[var(--accent-yellow)]">{fmtIsk(row?.buy_price, 2)}</b>
                              </span>
                            </div>
                            <div className="space-y-0.5">
                              <div className="h-1.5 bg-[var(--bg-surface-light)] rounded-[1px] overflow-hidden">
                                <div className="h-full transition-all" style={{ width: `${sellPct}%`, background: "var(--accent-green)" }} />
                              </div>
                              <div className="h-1 bg-[var(--bg-surface-light)] rounded-[1px] overflow-hidden">
                                <div className="h-full transition-all" style={{ width: `${buyPct}%`, background: "var(--accent-yellow)" }} />
                              </div>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </RhineCard>
                }
                second={
                  <RhineCard title="精炼产物、价格" className="h-full ml-1">
                    <RhineDataTable
                      data={detail.refine_materials ?? []}
                      columns={refineCols}
                      emptyText="该物品无精炼产物数据"
                    />
                  </RhineCard>
                }
              />
            }
            second={
              <RhineSplitView
                direction="horizontal"
                initialRatio={0.48}
                first={
                  <RhineCard
                    title={`制造所需的材料 (${detail.bom_materials?.length ?? 0})`}
                    className="h-full mr-1 mt-1"
                    extra={
                      <label className="flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
                        数量
                        <input
                          type="number"
                          min={1}
                          value={bomQty}
                          onChange={(e) => setBomQty(Math.max(1, Number(e.target.value) || 1))}
                          className="w-16 px-1.5 py-0.5 bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] text-[var(--text-bright)]"
                        />
                      </label>
                    }
                  >
                    <RhineDataTable
                      data={detail.bom_materials ?? []}
                      columns={matCols}
                      emptyText="该物品无可制造蓝图 BOM"
                    />
                  </RhineCard>
                }
                second={
                  <RhineCard
                    title={`90 日历史行情（${dashboard?.parquet_ready ? "DuckDB Parquet" : "SQLite"}）`}
                    className="h-full ml-1 mt-1"
                  >
                    <RhineEChart option={chartOption} height="100%" />
                  </RhineCard>
                }
              />
            }
          />
        ) : (
          /* 3 栏可拖分割仪表盘（产线详情 22% | 资产折线图 46% | 挂单列表 32%） */
          <RhineSplitView
            direction="horizontal"
            initialRatio={0.24}
            persistKey="query_dashboard.left"
            first={
              <RhineCard title="产线详情" className="h-full mr-1" rhineFrame>
                <div className="p-2.5 space-y-2 text-[12px] overflow-auto h-full">
                  <div className="flex items-center justify-between py-1 border-b border-[var(--border)]/50">
                    <span className="text-[var(--text-secondary)]">历史引擎</span>
                    <RhineBadge tone={dashboard?.parquet_ready ? "green" : "yellow"}>
                      {dashboard?.parquet_ready ? "Parquet 就绪" : "SQLite"}
                    </RhineBadge>
                  </div>
                  <div className="text-[11px] text-[var(--text-secondary)]">{occupancySummary}</div>
                  {occupancyRows.length === 0 ? (
                    <div className="text-[11px] text-[var(--text-secondary)] py-4 text-center">暂无运行中产线占用</div>
                  ) : (
                    <div className="space-y-1.5">
                      {occupancyRows.map((row, idx) => {
                        const displayName = row.name || row.char_name || row.character || "默认角色";
                        if (row.lines && row.lines.length > 0) {
                          return (
                            <div key={displayName + idx} className="p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] space-y-1">
                              <div className="flex items-center justify-between text-[11px]">
                                <span className="font-medium truncate">{displayName}</span>
                                {row.statusText && <span className="text-[10px] text-[var(--text-secondary)]">{row.statusText}</span>}
                              </div>
                              <div className="grid grid-cols-3 gap-1.5 text-[10px]">
                                {row.lines.map((ln) => {
                                  const pct = ln.max > 0 ? Math.min(100, Math.round((ln.active / ln.max) * 100)) : 0;
                                  return (
                                    <div key={ln.line} className="space-y-0.5">
                                      <div className="flex justify-between text-[var(--text-secondary)]">
                                        <span>{ln.label}</span>
                                        <span className="tabular-nums">{ln.active}/{ln.max}</span>
                                      </div>
                                      <div className="h-1 bg-[var(--bg-dark)] rounded-[1px] overflow-hidden">
                                        <div
                                          className={`h-full ${ln.active > ln.max ? "bg-[var(--accent-red)]" : "bg-[var(--primary)]"}`}
                                          style={{ width: `${pct}%` }}
                                        />
                                      </div>
                                    </div>
                                  );
                                })}
                              </div>
                            </div>
                          );
                        }
                        const used = Number(row.used ?? row.mfg_active ?? 0);
                        const max = Math.max(1, Number(row.max ?? row.mfg_max ?? 1));
                        const pct = Math.min(100, Math.round((used / max) * 100));
                        return (
                          <div key={idx} className="p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] space-y-1">
                            <div className="flex items-center justify-between text-[11px]">
                              <span className="font-medium truncate">{displayName}</span>
                              <span className="tabular-nums text-[var(--primary)]">
                                {used} / {max}
                              </span>
                            </div>
                            <div className="h-1 bg-[var(--bg-dark)] rounded-[1px] overflow-hidden">
                              <div className="h-full bg-[var(--primary)]" style={{ width: `${pct}%` }} />
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              </RhineCard>
            }
            second={
              <RhineSplitView
                direction="horizontal"
                initialRatio={0.58}
                persistKey="query_dashboard.right"
                first={
                  <RhineCard
                    title="资产折线图"
                    className="h-full mx-1"
                    extra={
                      <div className="flex items-center gap-1 flex-wrap justify-end">
                        {(
                          [
                            ["7d", "近7天"],
                            ["month", "本月"],
                            ["year", "本年"],
                            ["all", "总"],
                          ] as const
                        ).map(([k, lbl]) => (
                          <button
                            key={k}
                            type="button"
                            onClick={() => setRangeKey(k)}
                            className={`px-1.5 py-0.5 text-[10px] rounded-[2px] border cursor-pointer ${
                              rangeKey === k
                                ? "bg-[var(--primary)] text-[var(--text-on-primary)] border-[var(--primary)]"
                                : "border-[var(--border)] text-[var(--text-secondary)] hover:text-[var(--text-bright)]"
                            }`}
                          >
                            {lbl}
                          </button>
                        ))}
                        <RhineButton size="compact" onClick={() => loadDashboard(rangeKey)}>
                          刷新
                        </RhineButton>
                      </div>
                    }
                  >
                    {(dashboard?.asset_history?.length ?? 0) === 0 ? (
                      <div className="h-full flex items-center justify-center text-[12px] text-[var(--text-secondary)]">
                        暂无资产快照记录，同步角色资产后将自动绘制走势图
                      </div>
                    ) : (
                      <RhineEChart option={assetChartOption} height="100%" />
                    )}
                  </RhineCard>
                }
                second={
                  <RhineSplitView
                    direction="vertical"
                    initialRatio={0.5}
                    first={
                      <RhineCard
                        title={`当前卖单 (${dashboard?.sell_orders.length ?? 0})`}
                        className="h-full mb-1 ml-1"
                        extra={
                          <RhineButton
                            size="compact"
                            onClick={async () => {
                              await apiSend("POST", "/api/system/data-sync/prices?force=true");
                              pushToast("刷新行情", "已启动行情刷新任务", "info");
                            }}
                          >
                            刷新行情
                          </RhineButton>
                        }
                      >
                        <RhineDataTable data={dashboard?.sell_orders ?? []} columns={openOrderCols} emptyText="暂无卖单缓存" />
                      </RhineCard>
                    }
                    second={
                      <RhineCard title={`当前买单 (${dashboard?.buy_orders.length ?? 0})`} className="h-full mt-1 ml-1">
                        <RhineDataTable data={dashboard?.buy_orders ?? []} columns={openOrderCols} emptyText="暂无买单缓存" />
                      </RhineCard>
                    }
                  />
                }
              />
            }
          />
        )}
      </div>
          <CompareItemsDialog open={compareOpen} onOpenChange={setCompareOpen} />
    </div>
  );
};
