/**
 * 物品查询页（三态）：空闲仪表盘 / 四宫格物品详情 / 全物品内嵌浏览。
 */

import React, { useEffect, useMemo, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, fmtIsk, fmtNum } from "../../lib/api";
import { TRADE_HUBS } from "../../theme/tokens";
import { RhineBadge, RhineButton, RhineCard, RhineSearchField, RhineSplitView } from "../../components/ui/RhineControls";
import { RhineDataTable } from "../../components/table/RhineDataTable";
import { RhineEChart } from "../../components/chart/RhineEChart";
import { useShellStore } from "../../stores/useShellStore";

interface SuggestItem {
  type_id: number;
  zh_name: string;
  en_name: string;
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

interface ItemDetailResp {
  item: { type_id: number; zh_name?: string; en_name?: string; volume?: number; group_name?: string; category_name?: string };
  region: string;
  hub_prices: HubPrice[];
  history: HistoryRow[];
  price_snapshot: Record<string, number | null>;
  manufacturing: Record<string, unknown>;
}

interface DashboardResp {
  occupancy: { character?: string; mfg_active?: number; mfg_max?: number }[];
  buy_orders: Record<string, unknown>[];
  sell_orders: Record<string, unknown>[];
  asset_history: Record<string, unknown>[];
  parquet_ready: boolean;
}

export const QueryPage: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const askAi = useShellStore((s) => s.askAi);

  const [queryText, setQueryText] = useState("");
  const [region, setRegion] = useState("Jita");
  const [suggestions, setSuggestions] = useState<SuggestItem[]>([]);
  const [showAllItems, setShowAllItems] = useState(false);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<ItemDetailResp | null>(null);
  const [dashboard, setDashboard] = useState<DashboardResp | null>(null);
  const [allItems, setAllItems] = useState<SuggestItem[]>([]);
  const [allSearch, setAllSearch] = useState("");

  useEffect(() => {
    void apiGet<DashboardResp>("/api/query/dashboard")
      .then(setDashboard)
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!selectedId) return;
    void apiGet<ItemDetailResp>(`/api/query/item/${selectedId}?region=${encodeURIComponent(region)}`)
      .then(setDetail)
      .catch((err) => pushToast("查询失败", String(err), "error"));
  }, [selectedId, region, pushToast]);

  useEffect(() => {
    if (!showAllItems) return;
    void apiGet<{ items: SuggestItem[] }>(`/api/query/all-items?q=${encodeURIComponent(allSearch)}&limit=300`)
      .then((res) => setAllItems(res.items || []))
      .catch(() => {});
  }, [showAllItems, allSearch]);

  const chartOption = useMemo(() => {
    const rows = detail?.history ?? [];
    return {
      grid: [
        { left: 56, right: 20, top: 20, height: "58%" },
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
      { header: "Type ID", accessorKey: "type_id", size: 90 },
      { header: "物品名称", accessorKey: "zh_name", size: 220 },
      { header: "英文名", accessorKey: "en_name", size: 240 },
      { header: "体积 (m³)", accessorKey: "volume", size: 100, cell: (c) => fmtNum(c.getValue() as number, 2) },
    ],
    []
  );

  const openOrderCols = useMemo<ColumnDef<Record<string, unknown>, unknown>[]>(
    () => [
      { header: "物品 ID", accessorKey: "type_id", size: 90 },
      { header: "价格", accessorKey: "price", size: 120, cell: (c) => fmtIsk(c.getValue() as number, 2) },
      { header: "剩余", accessorKey: "volume_remain", size: 80 },
    ],
    []
  );

  return (
    <div className="flex flex-col w-full h-full p-3 gap-3 min-h-0">
      {/* 顶部检索条 */}
      <div className="flex items-center gap-2 shrink-0 flex-wrap">
        <div className="relative">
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
          {suggestions.length > 0 && (
            <div className="absolute left-0 top-full mt-1 z-40 w-96 max-h-72 overflow-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl">
              {suggestions.map((s) => (
                <button
                  key={s.type_id}
                  type="button"
                  onClick={() => {
                    setSelectedId(s.type_id);
                    setShowAllItems(false);
                    setQueryText(s.zh_name || s.en_name);
                    setSuggestions([]);
                  }}
                  className="w-full text-left px-3 py-1.5 text-[12px] hover:bg-[var(--bg-hover)] flex items-center justify-between cursor-pointer border-b border-[var(--border)]/30 last:border-b-0"
                >
                  <span className="truncate">{s.zh_name || s.en_name}</span>
                  <span className="text-[10px] text-[var(--text-secondary)] font-mono ml-2">#{s.type_id}</span>
                </button>
              ))}
            </div>
          )}
        </div>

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

        {selectedId && !showAllItems && (
          <>
            <RhineButton onClick={() => setSelectedId(null)}>回到仪表盘</RhineButton>
            <RhineButton
              icon="star"
              onClick={() => askAi(`请帮我分析物品 ${detail?.item.zh_name || selectedId} (type_id=${selectedId}) 在 ${region} 的市场行情与制造利润机会`)}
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
              <RhineSearchField
                value={allSearch}
                onChange={setAllSearch}
                placeholder="筛选物品..."
                className="w-56"
              />
            }
          >
            <RhineDataTable
              data={allItems}
              columns={allCols}
              persistKey="query_all_items"
              onRowDoubleClick={(row) => {
                setSelectedId(row.type_id);
                setShowAllItems(false);
              }}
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
                        const pct = row?.sell_price ? Math.min(100, (row.sell_price / maxSell) * 100) : 0;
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
                            <div className="h-1.5 bg-[var(--bg-surface-light)] rounded-[1px] overflow-hidden">
                              <div className="h-full transition-all" style={{ width: `${pct}%`, background: hub.color }} />
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </RhineCard>
                }
                second={
                  <RhineCard title={`当前估值与制造概要 (${region})`} className="h-full ml-1">
                    <div className="p-3 space-y-2 text-[12px] overflow-auto h-full selectable">
                      <div className="grid grid-cols-3 gap-2">
                        <div className="p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                          <div className="text-[10px] text-[var(--text-secondary)]">卖单价</div>
                          <div className="text-[14px] font-semibold text-[var(--accent-green)] tabular-nums">
                            {fmtIsk(detail.price_snapshot.sell_price, 2)}
                          </div>
                        </div>
                        <div className="p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                          <div className="text-[10px] text-[var(--text-secondary)]">买单价</div>
                          <div className="text-[14px] font-semibold text-[var(--accent-yellow)] tabular-nums">
                            {fmtIsk(detail.price_snapshot.buy_price, 2)}
                          </div>
                        </div>
                        <div className="p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                          <div className="text-[10px] text-[var(--text-secondary)]">均价</div>
                          <div className="text-[14px] font-semibold text-[var(--accent-cyan)] tabular-nums">
                            {fmtIsk(detail.price_snapshot.avg_price, 2)}
                          </div>
                        </div>
                      </div>
                      <pre className="p-2 bg-[var(--bg-dark)]/50 border border-[var(--border)]/60 rounded-[2px] text-[11px] overflow-auto max-h-40">
                        {JSON.stringify(detail.manufacturing, null, 2)}
                      </pre>
                    </div>
                  </RhineCard>
                }
              />
            }
            second={
              <RhineCard
                title={`90 日历史行情（ECharts 5 · ${dashboard?.parquet_ready ? "DuckDB Parquet 秒级直读" : "SQLite"}）`}
                className="h-full mt-1"
              >
                <RhineEChart option={chartOption} height="100%" />
              </RhineCard>
            }
          />
        ) : (
          <RhineSplitView
            direction="horizontal"
            initialRatio={0.38}
            first={
              <RhineCard title="产线占用与系统概览" className="h-full mr-1" rhineFrame>
                <div className="p-3 space-y-2 text-[12px] overflow-auto h-full">
                  <div className="flex items-center justify-between py-1 border-b border-[var(--border)]/50">
                    <span className="text-[var(--text-secondary)]">历史行情引擎</span>
                    <RhineBadge tone={dashboard?.parquet_ready ? "green" : "yellow"}>
                      {dashboard?.parquet_ready ? "DuckDB + Parquet 就绪" : "SQLite 缓存"}
                    </RhineBadge>
                  </div>
                  <div className="flex items-center justify-between py-1 border-b border-[var(--border)]/50">
                    <span className="text-[var(--text-secondary)]">活跃买单 / 卖单</span>
                    <span className="tabular-nums">
                      {dashboard?.buy_orders.length ?? 0} / {dashboard?.sell_orders.length ?? 0}
                    </span>
                  </div>
                  <div className="pt-2 text-[11px] text-[var(--text-secondary)]">
                    提示：在上方输入物品名称或点击「全物品浏览」进入四宫格详情与 90 日 K 线走势。
                  </div>
                </div>
              </RhineCard>
            }
            second={
              <RhineSplitView
                direction="vertical"
                initialRatio={0.5}
                first={
                  <RhineCard title={`当前卖单 (${dashboard?.sell_orders.length ?? 0})`} className="h-full mb-1 ml-1">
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
        )}
      </div>
    </div>
  );
};
