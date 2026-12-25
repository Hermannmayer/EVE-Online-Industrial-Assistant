/**
 * 市场脉搏核心 4 子面板：指数/产业链卡片、趋势与 K 线及产业链目录表、异动信号与计划成本影响表、单品详情抽屉。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import type * as echarts from "echarts";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard } from "../../lib/desktop";
import {
  RhineBadge,
  RhineButton,
  RhineCard,
  RhineSearchField,
} from "../../components/ui/RhineControls";
import { RhineDataTable } from "../../components/table/RhineDataTable";
import {
  type ChartRangeSelection,
  RhineChartStage,
  RhineEChart,
} from "../../components/chart/RhineEChart";
import { RhineIcon } from "../../components/ui/RhineIcon";
import { useShellStore } from "../../stores/useShellStore";

export interface PulseOverviewData {
  region_id?: number;
  days?: number;
  parquet_ready?: boolean;
  latest_date?: string | null;
  selected_chain_key?: string;
  index_cards?: Array<Record<string, unknown>>;
  indices?: Array<Record<string, unknown>>;
  chains?: Array<Record<string, unknown>>;
  active_chain?: Record<string, unknown> | null;
  catalog?: Array<Record<string, unknown>>;
}

interface CatalogRow {
  type_id: number;
  name: string;
  en_name?: string;
  role?: string;
  price?: number | null;
  chg_1d?: number | null;
  chg_7d?: number | null;
  margin_pct?: number | null;
  build_cost?: number | null;
  daily_isk?: number | null;
  contribution?: number | null;
}

interface MoverRow {
  type_id: number;
  name: string;
  price?: number | null;
  chg_pct?: number | null;
  chg_7d?: number | null;
  daily_isk?: number | null;
  vol_ratio?: number | null;
  volume_ratio?: number | null;
  spread_pct?: number | null;
  net_spread_pct?: number | null;
  signal_note?: string;
  is_thin?: boolean;
}

interface PlanImpactRow {
  plan_id: number;
  product_type_id: number;
  plan_name: string;
  runs: number;
  out_qty: number;
  bom_delta_isk: number;
  bom_delta_pct: number | null;
  net_impact_isk: number;
  top_driver_type_id: number | null;
  top_driver_name: string;
  top_driver_chg_7d: number | null;
}

interface AffectedAlertRow {
  type_id: number;
  name: string;
  source?: string;
  source_label?: string;
  chg_7d?: number | null;
  impact_isk?: number | null;
}

interface CandleRow {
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

interface AnchorLine {
  value: number;
  label: string;
  color?: string;
  kind?: string;
}

interface AdviceData {
  verdict?: string;
  title?: string;
  buyPrice?: number | null;
  sellPrice?: number | null;
  suggestedBuyPrice?: number | null;
  suggestedSellPrice?: number | null;
  spreadPct?: number | null;
  net_spread_pct?: number | null;
  roundTripFeePct?: number | null;
  dayVolume?: number | null;
  safe_daily_volume?: number | null;
  percentile_90d?: number | null;
  orderVolume?: number | null;
  turnDays?: number | null;
  caliber?: string;
  buyAdvice?: string;
  sellAdvice?: string;
  reasons?: string[];
}

interface TransmissionRow {
  level: number;
  parent_type_id: number;
  typeId: number;
  name: string;
  qty: number | null;
  price: number | null;
  cost_share: number | null;
  chg30: number | null;
  chg90: number | null;
  chg180: number | null;
  not_caught_up: number | null;
  source: string | null;
}

interface ItemDetailPayload {
  type_id: number;
  name: string;
  icon_url?: string;
  region_id: number;
  source?: string;
  latest_buy_price: number | null;
  latest_sell_price: number | null;
  price_band: Array<{ date: string; low: number; high: number; average: number }>;
  volume_bars: Array<{ date: string; volume: number }>;
  anchors: AnchorLine[];
  ref_lines: AnchorLine[];
  advice: AdviceData;
  transmission_chain: TransmissionRow[];
  candles: CandleRow[];
  multibuy_text?: string;
}

function formatMultibuyClean(name: string, qty = 1): string {
  const cleanName = String(name || "").replace(/\*+$/g, "").trim();
  if (!cleanName) return "";
  return `${cleanName} ${Math.max(1, Math.round(qty))}`;
}

function fmtPct(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
  const n = Number(v);
  return `${n > 0 ? "+" : ""}${n.toFixed(digits)}%`;
}

function pctTone(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(Number(v)) || Number(v) === 0) {
    return "text-[var(--text-secondary)]";
  }
  return Number(v) > 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]";
}

function numOrNull(raw: unknown): number | null {
  if (raw === null || raw === undefined || raw === "") return null;
  const n = Number(raw);
  return Number.isFinite(n) ? n : null;
}

function strOr(raw: unknown, fallback = ""): string {
  if (raw === null || raw === undefined) return fallback;
  return String(raw);
}

function verdictMeta(verdict?: string): { label: string; tone: string } {
  switch (verdict) {
    case "two_sided":
      return { label: "双边挂单（1-Tick 套利）", tone: "text-[var(--accent-green)]" };
    case "take_orders":
      return { label: "直接吃单成交更划算", tone: "text-[var(--accent-cyan)]" };
    case "thin_market":
      return { label: "流动性偏薄，谨慎挂单", tone: "text-[var(--accent-yellow)]" };
    case "no_data":
      return { label: "行情数据不足", tone: "text-[var(--text-secondary)]" };
    default:
      return { label: verdict || "市场挂单参考", tone: "text-[var(--text-bright)]" };
  }
}

const CHAIN_COLORS = ["#ff6b2b", "#22d3ee", "#34d399", "#f5b82e", "#a78bfa", "#ff4d5a"];

// ════════════════════════════════════════════════════════════════
//  1. 指数 / 产业链卡片条
// ════════════════════════════════════════════════════════════════

export const PulseIndexCards: React.FC<{
  cards: any[];
  selectedKey?: string;
  onSelect?: (key: string) => void;
  onAskAi?: (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => void;
}> = ({ cards, selectedKey, onSelect, onAskAi }) => {
  const storeAskAi = useShellStore((s) => s.askAi);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);

  if (!cards || cards.length === 0) {
    return (
      <div
        className="px-3 py-2.5 bg-[var(--bg-surface)]/85 border border-[var(--border)] rounded-[2px] text-[var(--text-secondary)]"
        style={{ fontSize: "var(--fs-sm)" }}
      >
        暂无指数或产业链卡片数据，请先在顶部「数据同步」更新历史行情。
      </div>
    );
  }

  const isChainMode =
    "spread_7d" in cards[0] || "product_chg_7d" in cards[0] || "cost_chg_7d" in cards[0];

  if (isChainMode) {
    return (
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-2">
        {cards.map((card, idx) => {
          const key = strOr(card.key, `chain_${idx}`);
          const name = strOr(card.name || card.label, key);
          const active = selectedKey ? selectedKey === key : idx === 0;
          const accent = strOr(card.color, CHAIN_COLORS[idx % CHAIN_COLORS.length]);
          const spread7 = numOrNull(card.spread_7d);
          const prod7 = numOrNull(card.product_chg_7d);
          const cost7 = numOrNull(card.cost_chg_7d);
          let chg1d = numOrNull(card.product_chg_1d ?? card.chg_1d);
          if (chg1d === null && Array.isArray(card.daily_chg_series)) {
            for (let i = card.daily_chg_series.length - 1; i >= 0; i--) {
              const v = numOrNull(card.daily_chg_series[i]);
              if (v !== null) {
                chg1d = v;
                break;
              }
            }
          }
          const dailyIsk = numOrNull(card.daily_isk_turnover);
          const memberCount = numOrNull(card.member_count);
          const badgeTone: "green" | "red" | "neutral" =
            spread7 === null ? "neutral" : spread7 > 0 ? "green" : spread7 < 0 ? "red" : "neutral";
          const badgeText =
            spread7 === null ? "待同步" : spread7 > 0 ? "毛利扩张" : spread7 < 0 ? "毛利收窄" : "持平";
          const summaryText =
            spread7 === null
              ? "7日数据待同步"
              : spread7 > 0
              ? "7日成品强于原料"
              : spread7 < 0
              ? "7日原料强于成品"
              : "7日成品与原料基本同步";

          const handleCardAskAi = (e: React.MouseEvent) => {
            e.stopPropagation();
            const prompt = `请分析产业链「${name}」近 7 日成品涨跌 ${fmtPct(prod7)}、原料涨跌 ${fmtPct(cost7)}、剪刀差 ${fmtPct(spread7)}（今日涨跌 ${fmtPct(chg1d)}），当前适合扩产还是观望？`;
            const pills = [{ id: `chain:${key}`, label: name, type: "chain" }];
            if (onAskAi) {
              onAskAi(prompt, pills);
            } else {
              for (const p of pills) addAiContextPill(p);
              storeAskAi(prompt);
            }
          };

          return (
            <div
              key={key}
              role="button"
              tabIndex={0}
              onClick={() => onSelect?.(key)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  onSelect?.(key);
                }
              }}
              className={`text-left p-2.5 rounded-[2px] border transition-colors cursor-pointer min-w-0 ${
                active
                  ? "bg-[var(--bg-surface-light)] border-2"
                  : "bg-[var(--bg-surface)]/92 border-[var(--border)] hover:bg-[var(--bg-hover)]"
              }`}
              style={active ? { borderColor: accent } : undefined}
            >
              <div className="flex items-center justify-between gap-1.5 min-w-0">
                <div className="flex items-center gap-1.5 min-w-0">
                  <span
                    className="inline-block w-2 h-2 rounded-full shrink-0"
                    style={{ backgroundColor: accent }}
                  />
                  <span className="font-semibold text-[var(--text-bright)] truncate" style={{ fontSize: "var(--fs-base)" }}>
                    {name}
                  </span>
                </div>
                <RhineButton size="compact" onClick={handleCardAskAi} className="shrink-0">
                  问 AI
                </RhineButton>
              </div>
              {card.subtitle && (
                <div className="mt-0.5 text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-xs)" }}>
                  {strOr(card.subtitle)}
                </div>
              )}
              <div className="mt-1 flex items-center justify-between gap-2">
                <div className={`font-bold tabular-nums ${pctTone(spread7)}`} style={{ fontSize: "calc(19px * var(--font-scale, 1))" }}>
                  {fmtPct(spread7)}
                </div>
                <RhineBadge tone={badgeTone}>{badgeText}</RhineBadge>
              </div>
              <div className="mt-0.5 flex items-center justify-between gap-2 tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
                <span className={`font-medium truncate ${pctTone(spread7)}`}>{summaryText}</span>
                <span className="shrink-0 text-[var(--text-secondary)]">
                  今日 <span className={`font-semibold ${pctTone(chg1d)}`}>{fmtPct(chg1d)}</span>
                </span>
              </div>
              <div className="mt-1 flex items-center justify-between gap-2 text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
                <span className="truncate">
                  成品 {fmtPct(prod7)} · 原料 {fmtPct(cost7)}
                </span>
                {dailyIsk !== null && dailyIsk > 0 && (
                  <span className="shrink-0">日均 {fmtIsk(dailyIsk)}</span>
                )}
              </div>
              {memberCount === 0 && (
                <div className="mt-0.5 text-[var(--accent-yellow)]" style={{ fontSize: "var(--fs-xs)" }}>
                  暂无历史数据，请先同步
                </div>
              )}
            </div>
          );
        })}
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5 gap-2">
      {cards.map((card, idx) => {
        const key = strOr(card.key, `idx_${idx}`);
        const active = selectedKey ? selectedKey === key : idx === 0;
        const val = numOrNull(card.value);
        const windows: Array<{ label: string; value: number | null }> = [
          { label: "1日", value: numOrNull(card.chg1) },
          { label: "7日", value: numOrNull(card.chg7) },
          { label: "30日", value: numOrNull(card.chg30) },
          { label: "90日", value: numOrNull(card.chg90) },
          { label: "180日", value: numOrNull(card.chg180) },
        ];
        return (
          <button
            key={key}
            type="button"
            onClick={() => onSelect?.(key)}
            className={`text-left p-2.5 rounded-[2px] border transition-colors cursor-pointer min-w-0 ${
              active
                ? "bg-[var(--bg-surface-light)] border-2 border-[var(--primary)]"
                : "bg-[var(--bg-surface)]/92 border-[var(--border)] hover:bg-[var(--bg-hover)]"
            }`}
          >
            <div className="font-semibold text-[var(--text-primary)] truncate" style={{ fontSize: "var(--fs-base)" }}>
              {strOr(card.label || card.name, key)}
            </div>
            <div className="mt-0.5 font-bold text-[var(--text-bright)] tabular-nums" style={{ fontSize: "calc(18px * var(--font-scale, 1))" }}>
              {val !== null ? fmtNum(val, 2) : "—"}
            </div>
            <div className="text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-xs)" }}>
              {card.base_date ? `${strOr(card.base_date)} · ` : ""}
              {card.days !== undefined ? `${String(card.days)} 天` : ""}
            </div>
            <div className="mt-1.5 grid grid-cols-5 gap-1 tabular-nums">
              {windows.map((w) => (
                <div key={w.label} className="text-right min-w-0">
                  <div className="text-[var(--text-secondary)]" style={{ fontSize: "calc(9px * var(--font-scale, 1))" }}>
                    {w.label}
                  </div>
                  <div className={`font-semibold truncate ${pctTone(w.value)}`} style={{ fontSize: "calc(9px * var(--font-scale, 1))" }}>
                    {w.value !== null ? `${w.value > 0 ? "+" : ""}${w.value.toFixed(1)}%` : "—"}
                  </div>
                </div>
              ))}
            </div>
          </button>
        );
      })}
    </div>
  );
};

// ════════════════════════════════════════════════════════════════
//  2. 图表舞台 + 596px 产业链目录表
// ════════════════════════════════════════════════════════════════

export const PulseChartPanel: React.FC<{
  regionId: number;
  days: number;
  overview: any;
  onSelectItem: (typeId: number, name: string) => void;
  onSelectChain: (chainKey: string) => void;
  onSearchCatalog: (q: string) => void;
  onAskAi?: (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => void;
}> = ({
  regionId,
  days,
  overview,
  onSelectItem,
  onSelectChain: _onSelectChain,
  onSearchCatalog,
  onAskAi,
}) => {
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

  // 切换板块或外部 overview 更新时重置本地覆盖目录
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

  const trendOption = useMemo<echarts.EChartsOption>(() => {
    const dates = Array.isArray(activeChain?.dates) ? (activeChain.dates as string[]) : [];
    const prod = Array.isArray(activeChain?.product_series)
      ? (activeChain.product_series as Array<number | null>)
      : [];
    const cost = Array.isArray(activeChain?.cost_series)
      ? (activeChain.cost_series as Array<number | null>)
      : [];
    const dailyChg = Array.isArray(activeChain?.daily_chg_series)
      ? (activeChain.daily_chg_series as Array<number | null>)
      : [];
    const turnover = Array.isArray(activeChain?.turnover_series)
      ? (activeChain.turnover_series as Array<number | null>)
      : [];

    const series: echarts.SeriesOption[] = [];
    if (showScissors && (prod.length > 0 || cost.length > 0)) {
      series.push(
        {
          name: "成品指数",
          type: "line",
          showSymbol: false,
          smooth: true,
          data: prod,
          lineStyle: { width: 2, color: "#ff6b2b" },
          itemStyle: { color: "#ff6b2b" },
        },
        {
          name: "原料成本指数",
          type: "line",
          showSymbol: false,
          smooth: true,
          data: cost,
          lineStyle: { width: 2, color: "#22d3ee" },
          itemStyle: { color: "#22d3ee" },
        }
      );
    } else {
      series.push({
        name: "日涨跌%",
        type: "bar",
        data: dailyChg.map((v) => ({
          value: v ?? 0,
          itemStyle: { color: (v ?? 0) >= 0 ? "#34d399" : "#ff4d5a" },
        })),
      });
    }

    if (turnover.length > 0) {
      series.push({
        name: "成交额",
        type: "bar",
        xAxisIndex: 1,
        yAxisIndex: 1,
        data: turnover,
        itemStyle: { color: "rgba(139,149,167,0.38)" },
      });
    }

    return {
      animation: false,
      legend: { top: 2, left: 8, textStyle: { fontSize: 10 } },
      tooltip: { trigger: "axis" },
      axisPointer: { link: [{ xAxisIndex: "all" }] },
      grid: [
        { left: 52, right: 18, top: 28, height: "58%" },
        { left: 52, right: 18, top: "74%", height: "16%" },
      ],
      xAxis: [
        { type: "category", data: dates, axisLabel: { show: false } },
        { type: "category", gridIndex: 1, data: dates },
      ],
      yAxis: [
        {
          scale: true,
          axisLabel: {
            formatter: (v: number) => (showScissors ? v.toFixed(1) : `${v.toFixed(1)}%`),
          },
        },
        { gridIndex: 1, splitNumber: 2, axisLabel: { formatter: (v: number) => fmtIsk(v) } },
      ],
      dataZoom: [{ type: "inside", xAxisIndex: [0, 1], start: 0, end: 100 }],
      series,
    };
  }, [activeChain, showScissors]);

  const klineOption = useMemo<echarts.EChartsOption>(() => {
    const candles = klinePayload?.candles || [];
    const dates = candles.map((c) => c.date);
    const ohlc = candles.map((c) => [c.open, c.close, c.low, c.high]);
    const vols = candles.map((c) => ({
      value: c.volume,
      itemStyle: {
        color: c.close >= c.open ? "rgba(52,211,153,0.45)" : "rgba(255,77,90,0.45)",
      },
    }));
    const refLines = klinePayload?.ref_lines || klinePayload?.anchors || [];
    const markLineData = refLines.map((r) => ({
      yAxis: r.value,
      name: r.label,
      lineStyle: { color: r.color || "#22d3ee", type: "dashed" as const, width: 1.5 },
      label: {
        show: true,
        formatter: `${r.label}: ${fmtIsk(r.value, 2)}`,
        color: r.color || "#22d3ee",
        position: "insideEndTop" as const,
      },
    }));

    const series: echarts.SeriesOption[] = [
      {
        name: "K线",
        type: "candlestick",
        data: ohlc,
        itemStyle: {
          color: "#34d399",
          color0: "#ff4d5a",
          borderColor: "#34d399",
          borderColor0: "#ff4d5a",
        },
        markLine: markLineData.length > 0 ? { symbol: "none", silent: true, data: markLineData } : undefined,
      },
    ];
    if (showMa5) {
      series.push({ name: "MA5", type: "line", data: candles.map((c) => c.ma5), showSymbol: false, smooth: true, lineStyle: { width: 1.2, color: "#f5b82e" } });
    }
    if (showMa10) {
      series.push({ name: "MA10", type: "line", data: candles.map((c) => c.ma10), showSymbol: false, smooth: true, lineStyle: { width: 1.2, color: "#22d3ee" } });
    }
    if (showMa20) {
      series.push({ name: "MA20", type: "line", data: candles.map((c) => c.ma20), showSymbol: false, smooth: true, lineStyle: { width: 1.2, color: "#a78bfa" } });
    }
    series.push({ name: "成交量", type: "bar", xAxisIndex: 1, yAxisIndex: 1, data: vols });

    return {
      animation: false,
      legend: { top: 2, left: 8, textStyle: { fontSize: 10 } },
      tooltip: { trigger: "axis", axisPointer: { type: "cross" } },
      axisPointer: { link: [{ xAxisIndex: "all" }] },
      grid: [
        { left: 62, right: 20, top: 28, height: "58%" },
        { left: 62, right: 20, top: "74%", height: "16%" },
      ],
      xAxis: [
        { type: "category", data: dates, axisLabel: { show: false } },
        { type: "category", gridIndex: 1, data: dates },
      ],
      yAxis: [
        { scale: true, axisLabel: { formatter: (v: number) => fmtIsk(v) } },
        { gridIndex: 1, splitNumber: 2, axisLabel: { formatter: (v: number) => fmtIsk(v) } },
      ],
      dataZoom: [{ type: "inside", xAxisIndex: [0, 1], start: 0, end: 100 }],
      series,
    };
  }, [klinePayload, showMa5, showMa10, showMa20]);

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

  const catalogColumns = useMemo<ColumnDef<CatalogRow, unknown>[]>(() => {
    const cols: ColumnDef<CatalogRow, unknown>[] = [
      {
        accessorKey: "name",
        header: "名称",
        size: 130,
        meta: { stretch: true },
        cell: ({ row }) => (
          <span className="truncate font-medium text-[var(--text-primary)]">{row.original.name}</span>
        ),
      },
      {
        accessorKey: "price",
        header: "现价",
        size: 74,
        meta: { numeric: true },
        cell: ({ getValue }) => fmtIsk(getValue() as number | null),
      },
      {
        accessorKey: "chg_1d",
        header: "日%",
        size: 62,
        meta: { numeric: true },
        cell: ({ getValue }) => {
          const v = getValue() as number | null;
          return <span className={pctTone(v)}>{fmtPct(v, 1)}</span>;
        },
      },
      {
        accessorKey: "chg_7d",
        header: "7日%",
        size: 64,
        meta: { numeric: true },
        cell: ({ getValue }) => {
          const v = getValue() as number | null;
          return <span className={`font-semibold ${pctTone(v)}`}>{fmtPct(v, 1)}</span>;
        },
      },
    ];

    if (roleFilter === "product") {
      cols.push({
        accessorKey: "margin_pct",
        header: "制造毛利",
        size: 72,
        meta: { numeric: true },
        cell: ({ getValue }) => {
          const v = getValue() as number | null;
          return <span className={`font-semibold ${pctTone(v)}`}>{fmtPct(v, 1)}</span>;
        },
      });
    }

    cols.push(
      {
        accessorKey: "daily_isk",
        header: "成交额",
        size: 72,
        meta: { numeric: true },
        cell: ({ getValue }) => (
          <span className="text-[var(--text-secondary)]">{fmtIsk(getValue() as number | null)}</span>
        ),
      },
      {
        id: "actions",
        header: "操作",
        size: 102,
        enableSorting: false,
        cell: ({ row }) => {
          const r = row.original;
          return (
            <div className="flex items-center justify-end gap-1" onClick={(e) => e.stopPropagation()}>
              <RhineButton
                size="compact"
                onClick={() => void loadKlineForItem(r.type_id, r.name)}
                title="切换到单品 K 线"
              >
                K线
              </RhineButton>
              <RhineButton
                size="compact"
                onClick={() => onSelectItem(r.type_id, r.name)}
                title="打开详情抽屉"
              >
                详情
              </RhineButton>
            </div>
          );
        },
      }
    );
    return cols;
  }, [roleFilter, loadKlineForItem, onSelectItem]);

  const prod7 = numOrNull(activeChain?.product_chg_7d);
  const cost7 = numOrNull(activeChain?.cost_chg_7d);
  const spread7 = numOrNull(activeChain?.spread_7d);
  const spreadSummary =
    spread7 === null
      ? "选择上方产业链卡片，查看成品价格与上游原料价格的剪刀差变化。"
      : `近7日：成品 ${fmtPct(prod7)} vs 上游原料 ${fmtPct(cost7)}（剪刀差 ${fmtPct(spread7)}）→ ${
          spread7 > 0 ? "制造毛利扩张" : spread7 < 0 ? "制造毛利收窄" : "制造毛利持平"
        }`;

  return (
    <>
      <div className="flex flex-col xl:flex-row gap-2 min-w-0 items-stretch">
        {/* 左侧图表舞台 */}
        <div className="flex-1 min-w-0">
          <RhineChartStage
            title={
              chartMode === "kline"
                ? `单品 K 线 · ${focusItem?.name || "未选择"}`
                : `板块走势（利润趋势）· ${activeChainName}`
            }
            note="Shift+拖拽框选可问 AI"
            initialHeight={380}
            minHeight={280}
            persistKey="pulse_main_chart"
            expanded={fullscreen}
            onExpandedChange={setFullscreen}
            extra={
              <div className="flex flex-wrap items-center gap-1">
                <RhineButton
                  size="compact"
                  variant={chartMode === "trend" ? "primary" : "default"}
                  onClick={() => {
                    setChartMode("trend");
                    setSelectionRange(null);
                  }}
                >
                  板块走势
                </RhineButton>
                <RhineButton
                  size="compact"
                  variant={chartMode === "kline" ? "primary" : "default"}
                  disabled={!focusItem}
                  onClick={() => setChartMode("kline")}
                >
                  单品 K 线
                </RhineButton>
                {chartMode === "trend" ? (
                  <RhineButton
                    size="compact"
                    variant={showScissors ? "primary" : "default"}
                    onClick={() => setShowScissors((v) => !v)}
                  >
                    成品/原料对比
                  </RhineButton>
                ) : (
                  <>
                    <label className="inline-flex items-center gap-1 text-[var(--text-secondary)] px-1" style={{ fontSize: "var(--fs-xs)" }}>
                      <input type="checkbox" checked={showMa5} onChange={(e) => setShowMa5(e.target.checked)} className="accent-[var(--primary)]" />
                      MA5
                    </label>
                    <label className="inline-flex items-center gap-1 text-[var(--text-secondary)] px-1" style={{ fontSize: "var(--fs-xs)" }}>
                      <input type="checkbox" checked={showMa10} onChange={(e) => setShowMa10(e.target.checked)} className="accent-[var(--primary)]" />
                      MA10
                    </label>
                    <label className="inline-flex items-center gap-1 text-[var(--text-secondary)] px-1" style={{ fontSize: "var(--fs-xs)" }}>
                      <input type="checkbox" checked={showMa20} onChange={(e) => setShowMa20(e.target.checked)} className="accent-[var(--primary)]" />
                      MA20
                    </label>
                  </>
                )}
              </div>
            }
          >
            <div className="h-full flex flex-col min-h-0">
              {chartMode === "trend" ? (
                <div
                  className="shrink-0 mx-2 mt-1 px-2 py-1 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-primary)] truncate"
                  style={{ fontSize: "var(--fs-sm)" }}
                >
                  {spreadSummary}
                </div>
              ) : (
                <div className="shrink-0 mx-2 mt-1 px-2 py-1 rounded-[2px] border border-[var(--primary)]/70 bg-[var(--bg-surface-light)] flex flex-wrap items-center gap-2" style={{ fontSize: "var(--fs-sm)" }}>
                  <span className="font-semibold text-[var(--text-bright)]">
                    {focusItem?.name || "请选择物品"}
                  </span>
                  <span className="text-[var(--text-secondary)] tabular-nums">
                    卖 {fmtIsk(klinePayload?.latest_sell_price, 2)} · 买 {fmtIsk(klinePayload?.latest_buy_price, 2)}
                  </span>
                  <div className="flex-1" />
                  {focusItem && (
                    <RhineButton
                      size="compact"
                      onClick={() => onSelectItem(focusItem.type_id, focusItem.name)}
                    >
                      展开全量详情
                    </RhineButton>
                  )}
                  <RhineButton size="compact" onClick={() => setChartMode("trend")}>
                    返回板块走势
                  </RhineButton>
                </div>
              )}

              {selectionRange && (
                <div
                  className="shrink-0 mx-2 mt-1 px-2 py-1 rounded-[2px] border border-[var(--accent-cyan)] bg-[var(--accent-cyan)]/10 flex items-center gap-2"
                  style={{ fontSize: "var(--fs-sm)" }}
                >
                  <span className="text-[var(--accent-cyan)] font-medium">
                    已选区间：{selectionRange.fromLabel} ~ {selectionRange.toLabel}
                  </span>
                  <div className="flex-1" />
                  <RhineButton size="compact" variant="primary" onClick={handleAskSelectedRange}>
                    带区间问 AI
                  </RhineButton>
                  <RhineButton size="compact" onClick={() => setSelectionRange(null)}>
                    清除选区
                  </RhineButton>
                </div>
              )}

              <div className="flex-1 min-h-0">
                {chartMode === "kline" && klineLoading ? (
                  <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
                    加载单品 K 线中...
                  </div>
                ) : (
                  <RhineEChart
                    option={chartMode === "kline" ? klineOption : trendOption}
                    height="100%"
                    onRangeSelect={setSelectionRange}
                  />
                )}
              </div>
            </div>
          </RhineChartStage>
        </div>

        {/* 右侧 596px 产业链目录表 */}
        <div className="w-full xl:w-[596px] shrink-0 h-[380px] xl:h-auto xl:relative min-h-0">
          <RhineCard
            title="板块全量行情表"
            className="h-full xl:absolute xl:inset-0"
            extra={
              <span className="text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-sm)" }}>
                {catalogRows.length} 条
              </span>
            }
          >
            <div className="h-full flex flex-col gap-1.5 p-2 min-h-0">
              <div className="shrink-0 flex items-center gap-1.5">
                <RhineButton
                  size="compact"
                  variant={roleFilter === "product" ? "primary" : "default"}
                  onClick={() => handleRoleSwitch("product")}
                >
                  成品
                </RhineButton>
                <RhineButton
                  size="compact"
                  variant={roleFilter === "material" ? "primary" : "default"}
                  onClick={() => handleRoleSwitch("material")}
                >
                  上游原料
                </RhineButton>
                <RhineSearchField
                  value={catalogQuery}
                  onChange={setCatalogQuery}
                  onDebouncedChange={handleDebouncedSearch}
                  placeholder="搜舰船/装备/原料名称…"
                  debounceMs={180}
                  className="flex-1 min-w-0"
                />
              </div>

              <div className="flex-1 min-h-0 border border-[var(--border)]/60 rounded-[2px]">
                <RhineDataTable
                  data={catalogRows}
                  columns={catalogColumns}
                  persistKey={`pulse_catalog_${roleFilter}`}
                  emptyText={catalogLoading ? "加载目录中..." : "未找到匹配的物品"}
                  onRowClick={(row) => void loadKlineForItem(row.type_id, row.name)}
                  getContextMenu={(row) => [
                    {
                      label: "查看单品 K 线",
                      onClick: () => void loadKlineForItem(row.type_id, row.name),
                    },
                    {
                      label: "打开详情抽屉",
                      onClick: () => onSelectItem(row.type_id, row.name),
                    },
                    {
                      label: "加入制造列表",
                      onClick: () => {
                        void apiSend("POST", "/api/industry/plans", {
                          product_type_id: row.type_id,
                          product_name: row.name,
                          runs: 1,
                          parallels: 1,
                        })
                          .then(() => pushToast("已加入制造列表", row.name, "success"))
                          .catch((err) => pushToast("加入制造列表失败", String(err), "error"));
                      },
                    },
                    {
                      label: "复制 Multibuy",
                      onClick: () => {
                        const line = formatMultibuyClean(row.name, 1);
                        if (line) {
                          void copyToClipboard(line);
                          pushToast("已复制 Multibuy", line, "success");
                        }
                      },
                    },
                    {
                      label: "问 AI",
                      onClick: () =>
                        dispatchAi(
                          `请分析物品「${row.name}」(type_id=${row.type_id}) 当前价格 ${fmtIsk(row.price, 2)} 与 7日涨跌 ${fmtPct(row.chg_7d)}。`,
                          [{ id: `item:${row.type_id}`, label: row.name, type: "item" }]
                        ),
                    },
                  ]}
                />
              </div>
            </div>
          </RhineCard>
        </div>
      </div>

      {fullscreen && (
        <div className="fixed inset-0 z-[120] bg-[var(--bg-dark)]/96 p-4 flex flex-col gap-2">
          <div className="flex items-center justify-between border-b border-[var(--border)] pb-2">
            <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
              {chartMode === "kline"
                ? `单品 K 线 · ${focusItem?.name || ""}`
                : `板块走势（利润趋势）· ${activeChainName}`}
            </div>
            <RhineButton size="compact" onClick={() => setFullscreen(false)}>
              返回（Esc）
            </RhineButton>
          </div>
          <div className="flex-1 min-h-0">
            <RhineEChart
              option={chartMode === "kline" ? klineOption : trendOption}
              height="100%"
              onRangeSelect={setSelectionRange}
            />
          </div>
        </div>
      )}
    </>
  );
};

// ════════════════════════════════════════════════════════════════
//  3. 交易信号表 & 影响我的生产计划成本表
// ════════════════════════════════════════════════════════════════

export const PulseMoverTables: React.FC<{
  regionId: number;
  refreshToken?: number;
  onSelectItem: (typeId: number, name: string) => void;
}> = ({ regionId, refreshToken = 0, onSelectItem }) => {
  const pushToast = useShellStore((s) => s.pushToast);
  const storeAskAi = useShellStore((s) => s.askAi);

  const [signalTab, setSignalTab] = useState<"pullback" | "volume" | "spread">("pullback");
  const [minDailyIsk, setMinDailyIsk] = useState<number>(500_000_000);
  const [watchedIds, setWatchedIds] = useState<Set<number>>(new Set());
  const [loading, setLoading] = useState(false);
  const [signals, setSignals] = useState<{
    pullback_materials: MoverRow[];
    volume_spikes: MoverRow[];
    net_spread_ops: MoverRow[];
  }>({ pullback_materials: [], volume_spikes: [], net_spread_ops: [] });
  const [planImpacts, setPlanImpacts] = useState<PlanImpactRow[]>([]);
  const [affectedAlerts, setAffectedAlerts] = useState<AffectedAlertRow[]>([]);
  const [taxInfo, setTaxInfo] = useState<{ salesTax: number | null; brokerFee: number | null }>({
    salesTax: null,
    brokerFee: null,
  });

  useEffect(() => {
    let cancelled = false;
    void apiGet<{ items?: Array<{ type_id?: number }> }>("/api/pulse/watchlist")
      .then((res) => {
        if (cancelled) return;
        const ids = new Set<number>();
        for (const it of res.items ?? []) {
          const tid = Number(it.type_id ?? 0);
          if (tid > 0) ids.add(tid);
        }
        setWatchedIds(ids);
      })
      .catch(() => {
        // ignore watchlist load error
      });
    return () => {
      cancelled = true;
    };
  }, [refreshToken]);

  const handleToggleWatch = useCallback(
    async (typeId: number, name: string) => {
      if (!typeId) return;
      const exists = watchedIds.has(typeId);
      try {
        if (exists) {
          await apiSend("DELETE", `/api/pulse/watchlist/${typeId}`);
          setWatchedIds((prev) => {
            const next = new Set(prev);
            next.delete(typeId);
            return next;
          });
          pushToast("关注列表", `已取消关注「${name}」`, "info");
        } else {
          await apiSend("POST", "/api/pulse/watchlist", {
            type_id: typeId,
            region_id: regionId,
          });
          setWatchedIds((prev) => new Set(prev).add(typeId));
          pushToast("关注列表", `已加入关注「${name}」`, "success");
        }
      } catch (err) {
        pushToast("关注列表", `操作失败：${String(err)}`, "error");
      }
    },
    [watchedIds, regionId, pushToast]
  );

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    void apiGet<{
      signals?: {
        pullback_materials?: MoverRow[];
        volume_spikes?: MoverRow[];
        net_spread_ops?: MoverRow[];
      };
      pullback_materials?: MoverRow[];
      volume_spikes?: MoverRow[];
      net_spread_ops?: MoverRow[];
      plan_cost_impacts?: PlanImpactRow[];
      affected_alerts?: AffectedAlertRow[];
      sales_tax_pct?: number;
      broker_fee_pct?: number;
    }>(`/api/pulse/movers?region_id=${regionId}&min_daily_isk=${minDailyIsk}`)
      .then((res) => {
        if (cancelled) return;
        setSignals({
          pullback_materials: res.signals?.pullback_materials || res.pullback_materials || [],
          volume_spikes: res.signals?.volume_spikes || res.volume_spikes || [],
          net_spread_ops: res.signals?.net_spread_ops || res.net_spread_ops || [],
        });
        setPlanImpacts(res.plan_cost_impacts || []);
        setAffectedAlerts(res.affected_alerts || []);
        setTaxInfo({
          salesTax: numOrNull(res.sales_tax_pct),
          brokerFee: numOrNull(res.broker_fee_pct),
        });
      })
      .catch(() => {
        if (!cancelled) {
          setSignals({ pullback_materials: [], volume_spikes: [], net_spread_ops: [] });
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [regionId, minDailyIsk, refreshToken]);

  const activeSignalRows = useMemo(() => {
    if (signalTab === "pullback") return signals.pullback_materials;
    if (signalTab === "volume") return signals.volume_spikes;
    return signals.net_spread_ops;
  }, [signalTab, signals]);

  const signalExplain =
    signalTab === "pullback"
      ? "近 7 日明显回调且流动性充足的常用原料，适合分批挂买单抄底备料"
      : signalTab === "volume"
      ? "近 3 日成交显著放量且价格异动的高流动商品，留意补货或出货窗口"
      : "当前买一卖一扣税后仍具可观净价差的活跃商品，适合挂单做市套利";

  const moverColumns = useMemo<ColumnDef<MoverRow, unknown>[]>(
    () => [
      {
        accessorKey: "name",
        header: "物品 / 信号",
        size: 180,
        meta: { stretch: true },
        cell: ({ row }) => (
          <div className="flex items-center gap-1.5 min-w-0">
            <span className="truncate font-medium">{row.original.name}</span>
            {row.original.signal_note && (
              <span
                className="shrink-0 px-1 rounded-[2px] border border-[var(--accent-cyan)]/50 text-[var(--accent-cyan)] bg-[var(--bg-surface-light)] truncate max-w-[130px]"
                style={{ fontSize: "var(--fs-xs)" }}
              >
                {row.original.signal_note}
              </span>
            )}
          </div>
        ),
      },
      {
        accessorKey: "price",
        header: "现价",
        size: 80,
        meta: { numeric: true },
        cell: ({ getValue }) => fmtIsk(getValue() as number | null),
      },
      {
        id: "metric",
        header: signalTab === "spread" ? "扣税净价差" : "7日涨跌",
        size: 84,
        meta: { numeric: true },
        accessorFn: (row) => (signalTab === "spread" ? row.net_spread_pct : row.chg_7d ?? row.chg_pct),
        cell: ({ getValue }) => {
          const v = numOrNull(getValue());
          return <span className={`font-semibold ${pctTone(v)}`}>{fmtPct(v)}</span>;
        },
      },
      {
        id: "vol_ratio",
        header: "量比",
        size: 62,
        meta: { numeric: true },
        accessorFn: (row) => row.volume_ratio ?? row.vol_ratio,
        cell: ({ getValue }) => {
          const v = numOrNull(getValue());
          return v !== null ? `${v.toFixed(1)}x` : "—";
        },
      },
      {
        accessorKey: "daily_isk",
        header: "日均额",
        size: 78,
        meta: { numeric: true },
        cell: ({ getValue }) => (
          <span className="text-[var(--text-secondary)]">{fmtIsk(getValue() as number | null)}</span>
        ),
      },
      {
        id: "actions",
        header: "操作",
        size: 152,
        enableSorting: false,
        cell: ({ row }) => {
          const watched = watchedIds.has(row.original.type_id);
          return (
            <div className="flex items-center justify-end gap-1" onClick={(e) => e.stopPropagation()}>
              <RhineButton
                size="compact"
                variant={watched ? "primary" : "default"}
                onClick={() => void handleToggleWatch(row.original.type_id, row.original.name)}
              >
                {watched ? "✓" : "+关注"}
              </RhineButton>
              <RhineButton size="compact" onClick={() => onSelectItem(row.original.type_id, row.original.name)}>
                详情
              </RhineButton>
              <RhineButton
                size="compact"
                onClick={() =>
                  storeAskAi(
                    `请分析交易信号物品「${row.original.name}」(type_id=${row.original.type_id})：${row.original.signal_note || ""}，当前价 ${fmtIsk(row.original.price, 2)}。`
                  )
                }
              >
                AI
              </RhineButton>
            </div>
          );
        },
      },
    ],
    [signalTab, watchedIds, handleToggleWatch, onSelectItem, storeAskAi]
  );

  const planColumns = useMemo<ColumnDef<PlanImpactRow, unknown>[]>(
    () => [
      {
        accessorKey: "plan_name",
        header: "排产计划",
        size: 130,
        meta: { stretch: true },
        cell: ({ row }) => (
          <div className="min-w-0 leading-tight">
            <div className="truncate font-semibold text-[var(--text-primary)]">{row.original.plan_name}</div>
            <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
              {row.original.runs} 轮 · 产出 {fmtNum(row.original.out_qty)}
            </div>
          </div>
        ),
      },
      {
        accessorKey: "bom_delta_isk",
        header: "7日原料变动",
        size: 96,
        meta: { numeric: true },
        cell: ({ row }) => {
          const v = row.original.bom_delta_isk;
          return (
            <span className={`font-semibold ${v > 0 ? "text-[var(--accent-red)]" : v < 0 ? "text-[var(--accent-green)]" : "text-[var(--text-secondary)]"}`}>
              {v > 0 ? "+" : ""}
              {fmtIsk(v)}
            </span>
          );
        },
      },
      {
        accessorKey: "net_impact_isk",
        header: "毛利影响",
        size: 90,
        meta: { numeric: true },
        cell: ({ getValue }) => {
          const v = numOrNull(getValue());
          return (
            <span className={`font-semibold ${pctTone(v)}`}>
              {v === null ? "—" : `${v > 0 ? "+" : ""}${fmtIsk(v)}`}
            </span>
          );
        },
      },
      {
        accessorKey: "top_driver_name",
        header: "主因材料",
        size: 132,
        cell: ({ row }) =>
          row.original.top_driver_type_id && row.original.top_driver_name ? (
            <RhineButton
              size="compact"
              onClick={(e) => {
                e.stopPropagation();
                onSelectItem(row.original.top_driver_type_id!, row.original.top_driver_name);
              }}
            >
              {row.original.top_driver_name} {fmtPct(row.original.top_driver_chg_7d, 1)}
            </RhineButton>
          ) : (
            <span className="text-[var(--text-secondary)]">—</span>
          ),
      },
    ],
    [onSelectItem]
  );

  const alertColumns = useMemo<ColumnDef<AffectedAlertRow, unknown>[]>(
    () => [
      { accessorKey: "name", header: "物料", size: 140, meta: { stretch: true } },
      {
        accessorKey: "source_label",
        header: "来源",
        size: 76,
        cell: ({ row }) => (
          <span className="text-[var(--text-secondary)]">
            {row.original.source_label || row.original.source || "产线/机库"}
          </span>
        ),
      },
      {
        accessorKey: "chg_7d",
        header: "7日涨跌",
        size: 74,
        meta: { numeric: true },
        cell: ({ getValue }) => {
          const v = numOrNull(getValue());
          return <span className={`font-semibold ${pctTone(v)}`}>{fmtPct(v)}</span>;
        },
      },
      {
        accessorKey: "impact_isk",
        header: "估算影响",
        size: 86,
        meta: { numeric: true },
        cell: ({ getValue }) => fmtIsk(getValue() as number | null),
      },
    ],
    []
  );

  return (
    <div className="grid grid-cols-1 xl:grid-cols-5 gap-2 flex-1 min-h-[330px]">
      <RhineCard
        title={`商贸机会信号（日均额 ≥ ${Math.round(minDailyIsk / 100_000_000)} 亿 ISK）`}
        className="xl:col-span-3 h-full min-h-[330px]"
        extra={
          <div className="flex items-center gap-1.5 flex-wrap">
            {([
              { value: 100_000_000, label: "1亿" },
              { value: 500_000_000, label: "5亿" },
              { value: 2_000_000_000, label: "20亿" },
            ] as const).map((opt) => (
              <RhineButton
                key={opt.value}
                size="compact"
                variant={minDailyIsk === opt.value ? "primary" : "default"}
                onClick={() => setMinDailyIsk(opt.value)}
              >
                {opt.label}
              </RhineButton>
            ))}
            {taxInfo.salesTax !== null && (
              <RhineBadge tone="neutral">
                税 {taxInfo.salesTax.toFixed(2)}% / 经纪 {taxInfo.brokerFee?.toFixed(2) ?? "—"}%
              </RhineBadge>
            )}
          </div>
        }
      >
        <div className="h-full flex flex-col gap-1.5 p-2 min-h-0">
          <div className="shrink-0 flex flex-wrap items-center gap-1.5">
            <RhineButton
              size="compact"
              variant={signalTab === "pullback" ? "primary" : "default"}
              onClick={() => setSignalTab("pullback")}
            >
              回调原料 ({signals.pullback_materials.length})
            </RhineButton>
            <RhineButton
              size="compact"
              variant={signalTab === "volume" ? "primary" : "default"}
              onClick={() => setSignalTab("volume")}
            >
              放量异动 ({signals.volume_spikes.length})
            </RhineButton>
            <RhineButton
              size="compact"
              variant={signalTab === "spread" ? "primary" : "default"}
              onClick={() => setSignalTab("spread")}
            >
              净价差机会 ({signals.net_spread_ops.length})
            </RhineButton>
            <span className="text-[var(--text-secondary)] truncate ml-auto" style={{ fontSize: "var(--fs-xs)" }}>
              {signalExplain}
            </span>
          </div>

          <div className="flex-1 min-h-0 overflow-y-auto border border-[var(--border)]/60 rounded-[2px]">
            <RhineDataTable
              data={activeSignalRows}
              columns={moverColumns}
              persistKey={`pulse_movers_${signalTab}`}
              emptyText={loading ? "扫描交易信号中..." : "暂无符合条件的高流动性信号"}
              onRowClick={(row) => onSelectItem(row.type_id, row.name)}
              getContextMenu={(row) => [
                {
                  label: "打开详情抽屉",
                  onClick: () => onSelectItem(row.type_id, row.name),
                },
                {
                  label: "加入制造列表",
                  onClick: () => {
                    void apiSend("POST", "/api/industry/plans", {
                      product_type_id: row.type_id,
                      product_name: row.name,
                      runs: 1,
                      parallels: 1,
                    })
                      .then(() => pushToast("已加入制造列表", row.name, "success"))
                      .catch((err) => pushToast("加入制造列表失败", String(err), "error"));
                  },
                },
                {
                  label: "复制 Multibuy",
                  onClick: () => {
                    const line = formatMultibuyClean(row.name, 1);
                    if (line) {
                      void copyToClipboard(line);
                      pushToast("已复制 Multibuy", line, "success");
                    }
                  },
                },
              ]}
            />
          </div>
        </div>
      </RhineCard>

      <RhineCard title="影响我的生产计划成本（近 7 日）" className="xl:col-span-2 h-full min-h-[330px]">
        <div className="h-full flex flex-col gap-1.5 p-2 min-h-0">
          <div className="shrink-0 text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-xs)" }}>
            {planImpacts.length > 0
              ? "活跃排产计划近 7 日原料成本与毛利变动；点击主因材料查看详情。"
              : "机库与活跃排产中近 7 日涨跌 ≥ 3% 的物料预警。"}
          </div>
          <div className="flex-1 min-h-0 overflow-y-auto border border-[var(--border)]/60 rounded-[2px]">
            {planImpacts.length > 0 ? (
              <RhineDataTable
                data={planImpacts}
                columns={planColumns}
                rowHeight={34}
                persistKey="pulse_plan_impacts"
                emptyText="暂无排产计划成本变动"
                onRowClick={(row) =>
                  onSelectItem(row.product_type_id, row.plan_name)
                }
              />
            ) : (
              <RhineDataTable
                data={affectedAlerts}
                columns={alertColumns}
                persistKey="pulse_affected_alerts"
                emptyText={
                  loading
                    ? "计算计划成本影响中..."
                    : "在「工业生产」添加排产计划后自动追踪原料成本与毛利变动"
                }
                onRowClick={(row) => onSelectItem(row.type_id, row.name)}
              />
            )}
          </div>
        </div>
      </RhineCard>
    </div>
  );
};

// ════════════════════════════════════════════════════════════════
//  4. 单品详情抽屉（含全屏切换）
// ════════════════════════════════════════════════════════════════

export const PulseDetailDrawer: React.FC<{
  open: boolean;
  typeId: number | null;
  name?: string;
  regionId: number;
  onClose: () => void;
  onSelectItem?: (typeId: number, name: string) => void;
  onAskAi?: (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => void;
}> = ({ open, typeId, name, regionId, onClose, onSelectItem, onAskAi }) => {
  const pushToast = useShellStore((s) => s.pushToast);
  const storeAskAi = useShellStore((s) => s.askAi);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);

  const [days, setDays] = useState(90);
  const [chartType, setChartType] = useState<"band" | "candle">("band");
  const [fullscreen, setFullscreen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [data, setData] = useState<ItemDetailPayload | null>(null);
  const closeTimerRef = useRef<number | null>(null);

  useEffect(() => {
    if (!open || !typeId) return;
    let cancelled = false;
    setLoading(true);
    void apiGet<ItemDetailPayload>(
      `/api/pulse/item/${typeId}/detail?region_id=${regionId}&days=${days}`
    )
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch((err) => {
        if (!cancelled) {
          setData(null);
          pushToast("读取单品详情失败", String(err), "error");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, typeId, regionId, days, pushToast]);

  useEffect(() => {
    if (!open) {
      if (closeTimerRef.current) window.clearTimeout(closeTimerRef.current);
      setFullscreen(false);
      return;
    }
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        if (fullscreen) setFullscreen(false);
        else onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, fullscreen, onClose]);

  const effectiveRefs = useMemo<AnchorLine[]>(() => {
    if (!data) return [];
    return data.ref_lines?.length ? data.ref_lines : data.anchors || [];
  }, [data]);

  const chartOption = useMemo<echarts.EChartsOption>(() => {
    const candles = data?.candles || [];
    const band = data?.price_band || [];
    const dates = candles.length ? candles.map((c) => c.date) : band.map((b) => b.date);
    const vols = (data?.volume_bars || []).map((v) => v.volume);
    const markLines = effectiveRefs.map((r) => ({
      yAxis: r.value,
      name: r.label,
      lineStyle: { color: r.color || "#22d3ee", type: "dashed" as const, width: 1.4 },
      label: {
        show: true,
        formatter: `${r.label}: ${fmtIsk(r.value, 2)}`,
        color: r.color || "#22d3ee",
        position: "insideEndTop" as const,
      },
    }));

    const mainSeries: echarts.SeriesOption[] =
      chartType === "candle"
        ? [
            {
              name: "K线",
              type: "candlestick",
              data: candles.map((c) => [c.open, c.close, c.low, c.high]),
              itemStyle: {
                color: "#34d399",
                color0: "#ff4d5a",
                borderColor: "#34d399",
                borderColor0: "#ff4d5a",
              },
              markLine: markLines.length ? { symbol: "none", silent: true, data: markLines } : undefined,
            },
            {
              name: "MA5",
              type: "line",
              data: candles.map((c) => c.ma5),
              showSymbol: false,
              smooth: true,
              lineStyle: { width: 1.2, color: "#f5b82e" },
            },
            {
              name: "MA20",
              type: "line",
              data: candles.map((c) => c.ma20),
              showSymbol: false,
              smooth: true,
              lineStyle: { width: 1.2, color: "#a78bfa" },
            },
          ]
        : [
            {
              name: "最低价",
              type: "line",
              stack: "band",
              data: band.map((b) => b.low),
              showSymbol: false,
              lineStyle: { opacity: 0 },
              areaStyle: { opacity: 0 },
            },
            {
              name: "高低价带",
              type: "line",
              stack: "band",
              data: band.map((b) => Math.max(0, b.high - b.low)),
              showSymbol: false,
              lineStyle: { opacity: 0 },
              areaStyle: { color: "rgba(34, 211, 238, 0.16)" },
            },
            {
              name: "成交均价",
              type: "line",
              data: band.map((b) => b.average),
              showSymbol: false,
              smooth: true,
              lineStyle: { width: 2, color: "#ff6b2b" },
              itemStyle: { color: "#ff6b2b" },
              markLine: markLines.length ? { symbol: "none", silent: true, data: markLines } : undefined,
            },
          ];

    mainSeries.push({
      name: "成交量",
      type: "bar",
      xAxisIndex: 1,
      yAxisIndex: 1,
      data: vols,
      itemStyle: { color: "rgba(139,149,167,0.42)" },
    });

    return {
      animation: false,
      legend: { top: 2, left: 8, textStyle: { fontSize: 10 }, data: chartType === "candle" ? ["K线", "MA5", "MA20"] : ["成交均价"] },
      tooltip: { trigger: "axis", axisPointer: { type: "cross" } },
      axisPointer: { link: [{ xAxisIndex: "all" }] },
      grid: [
        { left: 60, right: 18, top: 26, height: "58%" },
        { left: 60, right: 18, top: "74%", height: "16%" },
      ],
      xAxis: [
        { type: "category", data: dates, axisLabel: { show: false } },
        { type: "category", gridIndex: 1, data: dates },
      ],
      yAxis: [
        { scale: true, axisLabel: { formatter: (v: number) => fmtIsk(v) } },
        { gridIndex: 1, splitNumber: 2, axisLabel: { formatter: (v: number) => fmtIsk(v) } },
      ],
      dataZoom: [{ type: "inside", xAxisIndex: [0, 1], start: 0, end: 100 }],
      series: mainSeries,
    };
  }, [data, chartType, effectiveRefs]);

  if (!open || !typeId) return null;

  const displayName = data?.name || name || `Type #${typeId}`;
  const advice = data?.advice;
  const vMeta = verdictMeta(advice?.verdict);

  const handleCopyMultibuy = async () => {
    const raw = data?.multibuy_text || `${displayName} 1`;
    const cleaned = raw
      .split(/\r?\n/)
      .map((line) => {
        const t = line.trim();
        if (!t) return "";
        const m = t.match(/^(.*?)(\s+\d+)$/);
        if (m) return `${m[1].replace(/\*+$/g, "").trim()}${m[2]}`;
        return formatMultibuyClean(t, 1);
      })
      .filter(Boolean)
      .join("\n");
    if (!cleaned) return;
    await copyToClipboard(cleaned);
    pushToast("已复制 Multibuy", cleaned, "success");
  };

  const handleAskAi = () => {
    const prompt = `请深入分析物品「${displayName}」(type_id=${typeId}) 当前卖价 ${fmtIsk(data?.latest_sell_price, 2)} / 买价 ${fmtIsk(data?.latest_buy_price, 2)}，1-Tick 建议：${advice?.buyAdvice || "—"} / ${advice?.sellAdvice || "—"}。`;
    const pills = [{ id: `item:${typeId}`, label: displayName, type: "item" }];
    if (onAskAi) {
      onAskAi(prompt, pills);
    } else {
      for (const p of pills) addAiContextPill(p);
      storeAskAi(prompt);
    }
  };

  return (
    <div className="fixed inset-0 z-[90] flex justify-end">
      {/* 遮罩 */}
      <div
        className="absolute inset-0 bg-black/45 backdrop-blur-[1px]"
        onClick={onClose}
      />

      {/* 抽屉本体 */}
      <div
        className={`relative z-10 h-full flex flex-col bg-[var(--bg-dark)] border-l border-[var(--border)] shadow-2xl transition-all duration-150 ${
          fullscreen ? "w-full" : "w-full max-w-[660px]"
        }`}
      >
        <div className="rhine-scanbar w-full shrink-0" />

        {/* 头部 */}
        <div className="shrink-0 flex items-center gap-2 px-3 py-2 bg-[var(--bg-surface)] border-b border-[var(--border)]">
          <img
            src={data?.icon_url || `/api/icons/${typeId}.png`}
            alt=""
            className="w-7 h-7 rounded-[2px] bg-[var(--bg-dark)] object-contain shrink-0"
            onError={(e) => {
              (e.currentTarget as HTMLImageElement).style.visibility = "hidden";
            }}
          />
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 min-w-0">
              <span className="font-semibold text-[var(--text-bright)] truncate" style={{ fontSize: "var(--fs-md)" }}>
                {displayName}
              </span>
              <span className="text-[var(--text-secondary)] shrink-0 tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
                #{typeId}
              </span>
            </div>
            <div className="text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-sm)" }}>
              卖一 {fmtIsk(data?.latest_sell_price, 2)} · 买一 {fmtIsk(data?.latest_buy_price, 2)}
              {data?.source ? ` · ${data.source}` : ""}
            </div>
          </div>

          <div className="flex items-center gap-1 shrink-0">
            <RhineButton size="compact" onClick={() => void handleCopyMultibuy()}>
              复制 Multibuy
            </RhineButton>
            <RhineButton size="compact" variant="primary" onClick={handleAskAi}>
              问 AI
            </RhineButton>
            <RhineButton size="compact" onClick={() => setFullscreen((v) => !v)}>
              {fullscreen ? "还原" : "全屏"}
            </RhineButton>
            <button
              type="button"
              onClick={onClose}
              className="p-1 text-[var(--text-secondary)] hover:text-[var(--accent-red)] hover:bg-[var(--bg-hover)] rounded-[2px] cursor-pointer"
              aria-label="关闭"
            >
              <RhineIcon name="x" size={14} />
            </button>
          </div>
        </div>

        {/* 内容滚动区 */}
        <div className="flex-1 min-h-0 overflow-auto p-3 flex flex-col gap-2.5">
          {/* 价格带 / K线图 */}
          <RhineCard
            title="价格走势（高低价带 / 成交量 / 工业锚点参考线）"
            extra={
              <div className="flex items-center gap-1">
                <RhineButton
                  size="compact"
                  variant={chartType === "band" ? "primary" : "default"}
                  onClick={() => setChartType("band")}
                >
                  价格带
                </RhineButton>
                <RhineButton
                  size="compact"
                  variant={chartType === "candle" ? "primary" : "default"}
                  onClick={() => setChartType("candle")}
                >
                  K线
                </RhineButton>
                {([30, 90, 180] as const).map((d) => (
                  <RhineButton
                    key={d}
                    size="compact"
                    variant={days === d ? "primary" : "default"}
                    onClick={() => setDays(d)}
                  >
                    {d}天
                  </RhineButton>
                ))}
              </div>
            }
          >
            <div className="p-2 flex flex-col gap-1.5">
              <div style={{ height: fullscreen ? 420 : 240 }}>
                {loading && !data ? (
                  <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
                    加载行情走势中...
                  </div>
                ) : (data?.price_band?.length || 0) === 0 ? (
                  <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
                    本地暂无成交历史
                  </div>
                ) : (
                  <RhineEChart option={chartOption} height="100%" />
                )}
              </div>

              {/* 工业锚点 pills */}
              {effectiveRefs.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  {effectiveRefs.map((r, idx) => (
                    <span
                      key={`${r.kind || r.label}-${idx}`}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[2px] border bg-[var(--bg-surface-light)] tabular-nums"
                      style={{ borderColor: r.color || "var(--border)", fontSize: "var(--fs-xs)" }}
                    >
                      <span
                        className="inline-block w-2 h-0.5"
                        style={{ backgroundColor: r.color || "var(--accent-cyan)" }}
                      />
                      <span className="text-[var(--text-primary)] font-medium">{r.label}</span>
                      <span className="text-[var(--text-secondary)]">{fmtIsk(r.value, 2)} ISK</span>
                    </span>
                  ))}
                </div>
              )}
            </div>
          </RhineCard>

          {/* 1-Tick 市场建议卡 */}
          {advice && advice.verdict && (
            <RhineCard title="1-Tick 市场挂单建议">
              <div className="p-2.5 flex flex-col gap-2" style={{ fontSize: "var(--fs-sm)" }}>
                <div className="flex items-center justify-between gap-2">
                  <span className={`font-semibold ${vMeta.tone}`} style={{ fontSize: "var(--fs-base)" }}>
                    {advice.title || vMeta.label}
                  </span>
                  {advice.percentile_90d !== null && advice.percentile_90d !== undefined && (
                    <RhineBadge tone="cyan">90日分位 {advice.percentile_90d.toFixed(0)}%</RhineBadge>
                  )}
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-3 gap-1.5 tabular-nums">
                  <div className="px-2 py-1 rounded-[2px] bg-[var(--bg-surface-light)]/70 border border-[var(--border)]/60">
                    <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>建议买单</div>
                    <div className="font-semibold text-[var(--accent-green)]">{fmtIsk(advice.suggestedBuyPrice, 2)}</div>
                  </div>
                  <div className="px-2 py-1 rounded-[2px] bg-[var(--bg-surface-light)]/70 border border-[var(--border)]/60">
                    <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>建议卖单</div>
                    <div className="font-semibold text-[var(--accent-yellow)]">{fmtIsk(advice.suggestedSellPrice, 2)}</div>
                  </div>
                  <div className="px-2 py-1 rounded-[2px] bg-[var(--bg-surface-light)]/70 border border-[var(--border)]/60">
                    <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>净价差 / 来回费</div>
                    <div className="font-semibold text-[var(--text-primary)]">
                      {fmtPct(advice.net_spread_pct)} / {advice.roundTripFeePct !== null && advice.roundTripFeePct !== undefined ? `${advice.roundTripFeePct.toFixed(2)}%` : "—"}
                    </div>
                  </div>
                  <div className="px-2 py-1 rounded-[2px] bg-[var(--bg-surface-light)]/70 border border-[var(--border)]/60">
                    <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>日均成交量</div>
                    <div className="font-medium">{fmtNum(advice.dayVolume, 1)}</div>
                  </div>
                  <div className="px-2 py-1 rounded-[2px] bg-[var(--bg-surface-light)]/70 border border-[var(--border)]/60">
                    <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>安全日吞吐</div>
                    <div className="font-medium">{fmtNum(advice.safe_daily_volume, 1)}</div>
                  </div>
                  <div className="px-2 py-1 rounded-[2px] bg-[var(--bg-surface-light)]/70 border border-[var(--border)]/60">
                    <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>卖单排队天数</div>
                    <div className="font-medium">
                      {advice.turnDays !== null && advice.turnDays !== undefined ? `${advice.turnDays.toFixed(1)} 天` : "—"}
                    </div>
                  </div>
                </div>

                {advice.buyAdvice && (
                  <div className="text-[var(--text-primary)]">
                    <span className="text-[var(--accent-green)] font-semibold">买单：</span>
                    {advice.buyAdvice}
                  </div>
                )}
                {advice.sellAdvice && (
                  <div className="text-[var(--text-primary)]">
                    <span className="text-[var(--accent-yellow)] font-semibold">卖单：</span>
                    {advice.sellAdvice}
                  </div>
                )}

                {advice.reasons && advice.reasons.length > 0 && (
                  <ul className="space-y-0.5 text-[var(--text-secondary)]">
                    {advice.reasons.map((rs, idx) => (
                      <li key={idx}>· {rs}</li>
                    ))}
                  </ul>
                )}

                <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                  {advice.caliber || ""} · 规则推导，不构成投资建议
                </div>
              </div>
            </RhineCard>
          )}

          {/* 7 列上游 BOM 传导表 */}
          <RhineCard title="上游 BOM 传导链（7 列）">
            <div className="overflow-x-auto">
              <table className="w-full border-collapse tabular-nums" style={{ fontSize: "var(--fs-sm)" }}>
                <thead>
                  <tr className="border-b border-[var(--border)] bg-[var(--bg-surface-light)]/60 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                    <th className="text-left px-2.5 py-1.5 font-medium">传导层级（上游材料）</th>
                    <th className="text-right px-2 py-1.5 font-medium">用量</th>
                    <th className="text-right px-2 py-1.5 font-medium">成本占比</th>
                    <th className="text-right px-2 py-1.5 font-medium">30日</th>
                    <th className="text-right px-2 py-1.5 font-medium">90日</th>
                    <th className="text-right px-2 py-1.5 font-medium">180日</th>
                    <th className="text-right px-2.5 py-1.5 font-medium">口径</th>
                  </tr>
                </thead>
                <tbody>
                  {(data?.transmission_chain || []).map((row, idx) => {
                    const indentPx = Math.max(0, (row.level || 1) - 1) * 12;
                    const lagging = row.not_caught_up !== null && row.not_caught_up !== undefined && Math.abs(row.not_caught_up) >= 5;
                    return (
                      <tr
                        key={`${row.typeId}-${row.level}-${idx}`}
                        onClick={() => onSelectItem?.(row.typeId, row.name)}
                        className={`border-b border-[var(--border)]/30 hover:bg-[var(--row-hover-bg)] ${
                          onSelectItem ? "cursor-pointer" : ""
                        } ${
                          lagging
                            ? "bg-[var(--accent-yellow)]/15"
                            : idx % 2 === 1
                            ? "bg-[var(--row-stripe-bg)]"
                            : ""
                        }`}
                      >
                        <td className="px-2.5 py-1.5">
                          <span style={{ paddingLeft: `${indentPx}px` }} className="inline-flex items-center gap-1">
                            {lagging && <span className="text-[var(--accent-yellow)]">⚠</span>}
                            {row.level > 1 && <span className="text-[var(--text-secondary)]">└</span>}
                            <span className={lagging ? "text-[var(--accent-yellow)] font-semibold" : "text-[var(--text-primary)]"}>
                              {row.name}
                            </span>
                          </span>
                        </td>
                        <td className="px-2 py-1.5 text-right">{row.qty !== null ? fmtNum(row.qty, 2) : "—"}</td>
                        <td className="px-2 py-1.5 text-right">
                          {row.cost_share !== null ? `${(row.cost_share * 100).toFixed(1)}%` : "—"}
                        </td>
                        <td className={`px-2 py-1.5 text-right ${pctTone(row.chg30)}`}>{fmtPct(row.chg30, 1)}</td>
                        <td className={`px-2 py-1.5 text-right ${pctTone(row.chg90)}`}>{fmtPct(row.chg90, 1)}</td>
                        <td className={`px-2 py-1.5 text-right ${pctTone(row.chg180)}`}>{fmtPct(row.chg180, 1)}</td>
                        <td className="px-2.5 py-1.5 text-right text-[var(--text-secondary)]">{row.source || "—"}</td>
                      </tr>
                    );
                  })}
                  {(!data || data.transmission_chain.length === 0) && (
                    <tr>
                      <td colSpan={7} className="px-3 py-4 text-center text-[var(--text-secondary)]">
                        {loading ? "展开上游传导链中..." : "（没有可展开的制造链）"}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </RhineCard>
        </div>
      </div>
    </div>
  );
};
