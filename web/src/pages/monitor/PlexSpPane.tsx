/**
 * PLEX 与 SP 农场分析面板（1:1 复刻 QML PlexSpPane.qml）：
 * 对接 GET /api/pulse/plex 与 POST /api/pulse/plex/holdings，包含参数条、指标卡、持仓盈亏、K线/多账号曲线图、训练档案与 SP 成本阶梯表。
 */

import React, { useCallback, useEffect, useMemo, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import type * as echarts from "echarts";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { RhineChartStage, RhineEChart } from "../../components/chart/RhineEChart";
import { RhineDataTable } from "../../components/table/RhineDataTable";
import { RhineBadge, RhineButton, RhineCard, RhineInput } from "../../components/ui/RhineControls";
import { useShellStore } from "../../stores/useShellStore";

interface PlexCandle {
  date: string;
  open: number;
  close: number;
  low: number;
  high: number;
  volume?: number;
  turnover?: number;
  chg_pct?: number;
  ma5?: number | null;
  ma10?: number | null;
  ma20?: number | null;
}

interface TrainingProfile {
  remap_mode?: string;
  implant_bonus?: number;
  biology_level?: number;
  sp_tier?: string;
  sp_per_hour?: number;
  monthly_sp?: number;
  monthly_extractions?: number;
  monthly_plex?: number;
}

interface SpCostRow {
  method: string;
  sp_gain: number | null;
  unit_price: number | null;
  isk_per_100k_sp: number | null;
  isk_per_10k_sp?: number | null;
  cost_1m_sp?: number | null;
  time_1m_sp?: string;
  premium_vs_omega_pct?: number | null;
  note?: string;
  is_user_tier?: boolean;
  recommended?: boolean;
}

interface AccountCurveItem {
  chars: number;
  monthly_gross: Array<number | null>;
  monthly_net: Array<number | null>;
}

interface HoldingRow {
  key: string;
  type_id: number;
  label: string;
  qty: number;
  cost: number;
  market_price: number | null;
  pnl_unit: number | null;
  pnl_total: number | null;
  pnl_pct: number | null;
}

interface HoldingsView {
  plexQty: number;
  plexCost: number;
  extQty: number;
  extCost: number;
  injQty: number;
  injCost: number;
  rows: HoldingRow[];
  total_pnl: number | null;
  sales_tax_pct?: number;
}

interface PlexResponse {
  days?: number;
  use_accounting_tax: boolean;
  accounting_level?: number;
  broker_level?: number;
  sales_tax_pct: number;
  broker_fee_pct: number;
  plex_price: number | null;
  plex_chg_7d: number | null;
  extractor_price: number | null;
  extractor_chg_7d: number | null;
  injector_price: number | null;
  injector_chg_7d: number | null;
  brain_net_profit: number | null;
  brain_margin_pct: number | null;
  omega_monthly_isk: number | null;
  skill_farm_monthly_net: number | null;
  single_slot_monthly_gross: number | null;
  breakeven_plex_isk: number | null;
  breakeven_plex_500: number | null;
  price_basis_text?: string | null;
  percentiles?: {
    pct_90d?: number | null;
    pct_365d?: number | null;
    low_365d?: number | null;
    high_365d?: number | null;
  };
  training_profile?: TrainingProfile | null;
  sp_cost_table?: SpCostRow[];
  dates?: string[];
  plex_candles?: PlexCandle[];
  plex_series?: Array<number | null>;
  brain_tube_series?: Array<number | null>;
  account_curves?: Record<string, AccountCurveItem>;
  holdings?: HoldingsView;
}

interface HoldingsDraft {
  plexQty: string;
  plexCost: string;
  extQty: string;
  extCost: string;
  injQty: string;
  injCost: string;
}

function fmtSignedIsk(val: number | null | undefined, digits = 0): string {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) return "—";
  const n = Number(val);
  const prefix = n > 0 ? "+" : "";
  return `${prefix}${fmtIsk(n, digits)}`;
}

function fmtSignedPct(val: number | null | undefined, digits = 1): string {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) return "—";
  const n = Number(val);
  return `${n > 0 ? "+" : ""}${n.toFixed(digits)}%`;
}

function valueToneClass(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) return "text-[var(--text-secondary)]";
  if (val > 0) return "text-[var(--accent-green)]";
  if (val < 0) return "text-[var(--accent-red)]";
  return "text-[var(--text-primary)]";
}

function pctToneBadge(pct: number | null | undefined): "green" | "yellow" | "red" | "neutral" {
  if (pct === null || pct === undefined || !Number.isFinite(Number(pct))) return "neutral";
  if (pct <= 30) return "green";
  if (pct >= 70) return "red";
  return "yellow";
}

function computeMa(closes: number[], win: number): Array<number | null> {
  const out: Array<number | null> = [];
  let sum = 0;
  for (let i = 0; i < closes.length; i++) {
    sum += closes[i];
    if (i >= win) sum -= closes[i - win];
    out.push(i >= win - 1 ? Number((sum / win).toFixed(2)) : null);
  }
  return out;
}

const REMAP_OPTIONS = [
  { key: "mapped", label: "专精 27/21" },
  { key: "balanced", label: "均衡 20/20" },
] as const;

const IMPLANT_OPTIONS = [
  { val: 0, label: "无" },
  { val: 3, label: "+3" },
  { val: 4, label: "+4" },
  { val: 5, label: "+5" },
] as const;

const TIER_OPTIONS = [
  { key: "lt5m", label: "<5M" },
  { key: "5to50m", label: "5–50M" },
  { key: "50to80m", label: "50–80M" },
  { key: "gt80m", label: ">80M" },
] as const;

const MONTHLY_PLEX_PRESETS = [
  { val: 500, label: "500 PLEX (原价)" },
  { val: 325, label: "325 PLEX (年卡折合)" },
  { val: 200, label: "200 PLEX (MCT折合)" },
] as const;

const DAY_OPTIONS = [
  { days: 90, label: "近 90 天" },
  { days: 180, label: "近 180 天" },
  { days: 365, label: "近 1 年 (365天)" },
] as const;

const ACCOUNT_COUNTS = [1, 3, 5, 10] as const;

export const PlexSpPane: React.FC<{
  regionId: number;
  refreshToken?: number;
  onAskAi?: (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => void;
}> = ({ regionId, refreshToken = 0, onAskAi }) => {
  const pushToast = useShellStore((s) => s.pushToast);

  const [days, setDays] = useState<number>(365);
  const [remapMode, setRemapMode] = useState<string>("mapped");
  const [implantBonus, setImplantBonus] = useState<number>(4);
  const [biologyLevel, setBiologyLevel] = useState<number>(5);
  const [spTier, setSpTier] = useState<string>("5to50m");
  const [accountingLevel, setAccountingLevel] = useState<number>(5);
  const [brokerLevel, setBrokerLevel] = useState<number>(5);
  const [monthlyPlex, setMonthlyPlex] = useState<number>(500);
  const [useAccountingTax, setUseAccountingTax] = useState<boolean>(true);

  const [chartMode, setChartMode] = useState<"plex" | "brain">("plex");
  const [brainMode, setBrainMode] = useState<"tube" | "monthly_gross" | "monthly_net">("monthly_net");
  const [selectedAccounts, setSelectedAccounts] = useState<number[]>([1, 3, 5, 10]);

  const [data, setData] = useState<PlexResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [savingHoldings, setSavingHoldings] = useState<boolean>(false);
  const [draft, setDraft] = useState<HoldingsDraft>({
    plexQty: "0",
    plexCost: "",
    extQty: "0",
    extCost: "",
    injQty: "0",
    injCost: "",
  });

  const syncDraftFromHoldings = useCallback((h?: HoldingsView) => {
    if (!h) return;
    setDraft({
      plexQty: String(h.plexQty ?? 0),
      plexCost: h.plexCost > 0 ? String(Math.round(h.plexCost)) : "",
      extQty: String(h.extQty ?? 0),
      extCost: h.extCost > 0 ? String(Math.round(h.extCost)) : "",
      injQty: String(h.injQty ?? 0),
      injCost: h.injCost > 0 ? String(Math.round(h.injCost)) : "",
    });
  }, []);

  const loadPlex = useCallback(async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams({
        region_id: String(regionId || 10000002),
        days: String(days),
        remap_mode: remapMode,
        implant_bonus: String(implantBonus),
        biology_level: String(biologyLevel),
        sp_tier: spTier,
        accounting_level: String(accountingLevel),
        broker_level: String(brokerLevel),
        monthly_plex: String(monthlyPlex),
        use_accounting_tax: String(useAccountingTax),
      });
      const res = await apiGet<PlexResponse>(`/api/pulse/plex?${params.toString()}`);
      setData(res);
      syncDraftFromHoldings(res.holdings);
    } catch (err) {
      pushToast("PLEX/SP 晴雨表", `加载失败：${String(err)}`, "error");
    } finally {
      setLoading(false);
    }
  }, [
    regionId,
    days,
    remapMode,
    implantBonus,
    biologyLevel,
    spTier,
    accountingLevel,
    brokerLevel,
    monthlyPlex,
    useAccountingTax,
    syncDraftFromHoldings,
    pushToast,
  ]);

  useEffect(() => {
    void loadPlex();
  }, [loadPlex, refreshToken]);

  const commitHoldings = useCallback(
    async (override?: HoldingsDraft) => {
      const d = override ?? draft;
      setSavingHoldings(true);
      try {
        await apiSend("POST", "/api/pulse/plex/holdings", {
          plexQty: Math.max(0, parseInt(d.plexQty, 10) || 0),
          plexCost: Math.max(0, parseFloat(d.plexCost) || 0),
          extQty: Math.max(0, parseInt(d.extQty, 10) || 0),
          extCost: Math.max(0, parseFloat(d.extCost) || 0),
          injQty: Math.max(0, parseInt(d.injQty, 10) || 0),
          injCost: Math.max(0, parseFloat(d.injCost) || 0),
        });
        pushToast("持仓成本", "已保存 PLEX / SP 持仓与均价", "success");
        await loadPlex();
      } catch (err) {
        pushToast("持仓成本", `保存失败：${String(err)}`, "error");
      } finally {
        setSavingHoldings(false);
      }
    },
    [draft, loadPlex, pushToast]
  );

  const syncFromAssets = useCallback(async () => {
    setSavingHoldings(true);
    try {
      await apiSend("POST", "/api/pulse/plex/holdings", { sync_from_assets: true });
      pushToast("机库持仓同步", "已从机库同步 PLEX / 提取器 / 注入器数量", "success");
      await loadPlex();
    } catch (err) {
      pushToast("机库持仓同步", `同步失败：${String(err)}`, "error");
    } finally {
      setSavingHoldings(false);
    }
  }, [loadPlex, pushToast]);

  const toggleAccountSeries = (n: number) => {
    setSelectedAccounts((prev) => {
      if (prev.includes(n)) {
        return prev.length > 1 ? prev.filter((x) => x !== n) : prev;
      }
      return [...prev, n].sort((a, b) => a - b);
    });
  };

  const plexChartOption = useMemo<echarts.EChartsOption>(() => {
    const candles = data?.plex_candles ?? [];
    const dates = candles.length ? candles.map((c) => c.date) : data?.dates ?? [];
    const closes = candles.length
      ? candles.map((c) => Number(c.close || 0))
      : (data?.plex_series ?? []).map((v) => Number(v || 0));
    const ma5 = candles.length && candles[0]?.ma5 !== undefined ? candles.map((c) => c.ma5 ?? null) : computeMa(closes, 5);
    const ma10 = candles.length && candles[0]?.ma10 !== undefined ? candles.map((c) => c.ma10 ?? null) : computeMa(closes, 10);
    const ma20 = candles.length && candles[0]?.ma20 !== undefined ? candles.map((c) => c.ma20 ?? null) : computeMa(closes, 20);
    const volumes = candles.map((c) => Number(c.volume || 0));

    const refPrices: Array<{ name: string; yAxis: number; lineStyle: { color: string; type: "dashed" | "dotted"; width: number } }> = [];
    const low365 = data?.percentiles?.low_365d;
    const high365 = data?.percentiles?.high_365d;
    const curPlex = data?.plex_price;
    if (low365 && low365 > 0) {
      refPrices.push({
        name: `年低 ${fmtIsk(low365, 2)}`,
        yAxis: low365,
        lineStyle: { color: "#34d399", type: "dashed", width: 1 },
      });
    }
    if (high365 && high365 > 0) {
      refPrices.push({
        name: `年高 ${fmtIsk(high365, 2)}`,
        yAxis: high365,
        lineStyle: { color: "#ff4d5a", type: "dashed", width: 1 },
      });
    }
    if (curPlex && curPlex > 0) {
      const p90 = data?.percentiles?.pct_90d;
      const p365 = data?.percentiles?.pct_365d;
      const labelParts = [`现价 ${fmtIsk(curPlex, 2)}`];
      if (p90 !== null && p90 !== undefined) labelParts.push(`90d:${p90.toFixed(0)}%`);
      if (p365 !== null && p365 !== undefined) labelParts.push(`年:${p365.toFixed(0)}%`);
      refPrices.push({
        name: labelParts.join(" · "),
        yAxis: curPlex,
        lineStyle: { color: "#ff6b2b", type: "dotted", width: 1.5 },
      });
    }

    const markLineOpt =
      refPrices.length > 0
        ? {
            symbol: "none",
            silent: true,
            label: { formatter: "{b}", fontSize: 10, position: "insideEndTop" as const },
            data: refPrices,
          }
        : undefined;

    if (!candles.length) {
      return {
        legend: { top: 0, right: 16, textStyle: { fontSize: 11 } },
        grid: { left: 72, right: 24, top: 28, bottom: 28 },
        xAxis: { type: "category", data: dates },
        yAxis: { type: "value", scale: true },
        series: [
          {
            name: "PLEX 均价",
            type: "line",
            data: data?.plex_series ?? [],
            smooth: true,
            showSymbol: false,
            lineStyle: { color: "#ff6b2b", width: 2 },
            markLine: markLineOpt,
          },
        ],
      };
    }

    return {
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "cross" },
      },
      legend: { top: 0, left: 10, textStyle: { fontSize: 10 } },
      dataZoom: [
        { type: "inside", xAxisIndex: [0, 1] },
        { type: "slider", xAxisIndex: [0, 1], bottom: 2, height: 14 },
      ],
      grid: [
        { left: 68, right: 18, top: 28, height: "54%" },
        { left: 68, right: 18, top: "68%", height: "16%" },
      ],
      xAxis: [
        { type: "category", data: dates, gridIndex: 0, axisLabel: { show: false }, axisTick: { show: false } },
        { type: "category", data: dates, gridIndex: 1, axisLabel: { show: true, fontSize: 10 } },
      ],
      yAxis: [
        {
          type: "value",
          scale: true,
          gridIndex: 0,
          axisLabel: { formatter: (v: number) => fmtIsk(v, 0) },
        },
        {
          type: "value",
          gridIndex: 1,
          splitNumber: 2,
          axisLabel: { show: false },
        },
      ],
      series: [
        {
          name: "PLEX 日K线",
          type: "candlestick",
          data: candles.map((c) => [c.open, c.close, c.low, c.high]),
          itemStyle: {
            color: "#34d399",
            color0: "#ff4d5a",
            borderColor: "#34d399",
            borderColor0: "#ff4d5a",
          },
          markLine: markLineOpt,
          xAxisIndex: 0,
          yAxisIndex: 0,
        },
        {
          name: "MA5",
          type: "line",
          data: ma5,
          smooth: true,
          showSymbol: false,
          lineStyle: { width: 1.2, color: "#f5b82e" },
          xAxisIndex: 0,
          yAxisIndex: 0,
        },
        {
          name: "MA10",
          type: "line",
          data: ma10,
          smooth: true,
          showSymbol: false,
          lineStyle: { width: 1.2, color: "#22d3ee" },
          xAxisIndex: 0,
          yAxisIndex: 0,
        },
        {
          name: "MA20",
          type: "line",
          data: ma20,
          smooth: true,
          showSymbol: false,
          lineStyle: { width: 1.2, color: "#a78bfa" },
          xAxisIndex: 0,
          yAxisIndex: 0,
        },
        {
          name: "成交量",
          type: "bar",
          data: volumes,
          itemStyle: { color: "rgba(255,107,43,0.42)" },
          xAxisIndex: 1,
          yAxisIndex: 1,
        },
      ],
    };
  }, [data]);

  const brainChartOption = useMemo<echarts.EChartsOption>(() => {
    const dates = data?.dates ?? [];
    const palette: Record<number, string> = {
      1: "#22d3ee",
      3: "#34d399",
      5: "#f5b82e",
      10: "#ff6b2b",
    };

    const series: echarts.SeriesOption[] = [];
    if (brainMode === "tube") {
      series.push({
        name: "单管扣税净利",
        type: "line",
        data: data?.brain_tube_series ?? [],
        smooth: true,
        showSymbol: false,
        lineStyle: { color: "#34d399", width: 2 },
        areaStyle: { color: "rgba(52,211,153,0.12)" },
        markLine: {
          symbol: "none",
          silent: true,
          data: [{ yAxis: 0, lineStyle: { color: "#8b95a7", type: "dashed", width: 1 } }],
        },
      });
    } else {
      const curves = data?.account_curves ?? {};
      for (const n of selectedAccounts) {
        const entry = curves[String(n)];
        if (!entry) continue;
        const arr = brainMode === "monthly_gross" ? entry.monthly_gross : entry.monthly_net;
        series.push({
          name: `${n} 号${brainMode === "monthly_gross" ? "月毛利" : "月净利(含月卡)"}`,
          type: "line",
          data: arr,
          smooth: true,
          showSymbol: false,
          lineStyle: { color: palette[n] ?? "#ff6b2b", width: n === 1 ? 1.8 : 2 },
          markLine:
            n === selectedAccounts[0]
              ? {
                  symbol: "none",
                  silent: true,
                  data: [{ yAxis: 0, lineStyle: { color: "#8b95a7", type: "dashed", width: 1 } }],
                }
              : undefined,
        });
      }
    }

    return {
      tooltip: {
        trigger: "axis",
        valueFormatter: (v: unknown) =>
          typeof v === "number" ? `${fmtSignedIsk(v, 0)} ISK` : String(v ?? "—"),
      },
      legend: { top: 0, left: 10, textStyle: { fontSize: 10 } },
      dataZoom: [
        { type: "inside" },
        { type: "slider", bottom: 2, height: 14 },
      ],
      grid: { left: 74, right: 20, top: 30, bottom: 26 },
      xAxis: { type: "category", data: dates },
      yAxis: {
        type: "value",
        scale: true,
        axisLabel: { formatter: (v: number) => fmtIsk(v, 0) },
      },
      series,
    };
  }, [data, brainMode, selectedAccounts]);

  const spCostColumns = useMemo<ColumnDef<SpCostRow, unknown>[]>(
    () => [
      {
        header: "获取方式",
        accessorKey: "method",
        size: 280,
        meta: {
          stretch: true,
          tooltip: (row) => [row.method, row.note].filter(Boolean).join("\n"),
        },
        cell: (c) => {
          const row = c.row.original;
          return (
            <div className="flex items-center gap-1.5 min-w-0">
              <span
                className={`truncate ${row.recommended ? "text-[var(--text-bright)] font-semibold" : ""}`}
                title={[row.method, row.note].filter(Boolean).join("\n")}
              >
                {row.method}
              </span>
              {row.recommended && (
                <RhineBadge tone="green" className="shrink-0 py-0 text-[10px]">
                  最划算
                </RhineBadge>
              )}
              {row.is_user_tier && !row.recommended && (
                <RhineBadge tone="primary" className="shrink-0 py-0 text-[10px]">
                  当前档
                </RhineBadge>
              )}
            </div>
          );
        },
      },
      {
        header: "获得 SP",
        accessorKey: "sp_gain",
        size: 105,
        meta: { numeric: true, align: "right" },
        cell: (c) => {
          const v = c.getValue() as number | null;
          return v && v > 0 ? `${fmtNum(v / 10000, 1)} 万` : "—";
        },
      },
      {
        header: "当前市价",
        accessorKey: "unit_price",
        size: 115,
        meta: { numeric: true, align: "right" },
        cell: (c) => fmtIsk(c.getValue() as number | null, 0),
      },
      {
        header: "折合 ISK/万SP",
        accessorKey: "isk_per_10k_sp",
        size: 130,
        meta: { numeric: true, align: "right" },
        cell: (c) => {
          const row = c.row.original;
          const v = row.isk_per_10k_sp ?? (row.isk_per_100k_sp != null ? row.isk_per_100k_sp / 10 : null);
          return (
            <span className={row.recommended ? "text-[var(--accent-green)] font-semibold" : "text-[var(--text-primary)]"}>
              {v !== null && v !== undefined ? fmtIsk(v, 0) : "—"}
            </span>
          );
        },
      },
      {
        header: "相比月卡溢价",
        accessorKey: "premium_vs_omega_pct",
        size: 120,
        meta: { numeric: true, align: "right" },
        cell: (c) => {
          const v = c.getValue() as number | null | undefined;
          if (v === null || v === undefined || !Number.isFinite(Number(v))) return "—";
          const cls =
            v <= -0.5 ? "text-[var(--accent-green)] font-semibold" : v > 0.5 ? "text-[var(--accent-red)]" : "text-[var(--text-secondary)]";
          return <span className={cls}>{fmtSignedPct(v, 1)}</span>;
        },
      },
      {
        header: "百万 SP 耗时",
        accessorKey: "time_1m_sp",
        size: 130,
        meta: { align: "right" },
        cell: (c) => <span className="text-[var(--text-secondary)]">{String(c.getValue() || "—")}</span>,
      },
    ],
    []
  );

  const holdingsRows = data?.holdings?.rows ?? [];
  const profile = data?.training_profile;
  const pct90 = data?.percentiles?.pct_90d;
  const pct365 = data?.percentiles?.pct_365d;
  const low365 = data?.percentiles?.low_365d;
  const high365 = data?.percentiles?.high_365d;
  const spCostRows = data?.sp_cost_table ?? [];

  const handleHoldingKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter") {
      e.currentTarget.blur();
      void commitHoldings();
    }
  };

  return (
    <div className="flex flex-col gap-2.5 h-full min-h-0 overflow-y-auto pr-0.5">
      {/* 顶部引导条 */}
      <div
        className="shrink-0 flex items-center justify-between gap-2 px-2.5 py-1.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
        style={{ fontSize: "var(--fs-sm)" }}
      >
        <span className="text-[var(--text-secondary)]">
          PLEX 月卡、技能提取/注入盈亏与 SP 获取成本对比。
          {data?.price_basis_text ? ` · ${data.price_basis_text}` : ""}
        </span>
        <div className="flex items-center gap-1.5 shrink-0">
          {loading && <RhineBadge tone="cyan">刷新中...</RhineBadge>}
          <RhineButton size="compact" onClick={() => void loadPlex()}>
            刷新
          </RhineButton>
          {onAskAi && (
            <RhineButton
              size="compact"
              onClick={() =>
                onAskAi(
                  `请分析当前 PLEX（${fmtIsk(data?.plex_price, 2)} ISK，90日分位 ${pct90 ?? "—"}%，年分位 ${pct365 ?? "—"}%）与技能农场（单管净利 ${fmtSignedIsk(data?.brain_net_profit)}，单月盈亏平衡 ${fmtIsk(data?.breakeven_plex_isk, 2)} ISK/PLEX）的收益与操作建议。`,
                  [
                    { id: "44992", label: "PLEX", type: "item" },
                    { id: "40520", label: "大型技能注入器", type: "item" },
                  ]
                )
              }
            >
              问 AI 诊断
            </RhineButton>
          )}
        </div>
      </div>

      {/* 顶部 4 张晴雨表指标卡 */}
      <div className="shrink-0 grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-2">
        <div className="bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] p-2.5 flex flex-col gap-1 min-w-0">
          <div className="flex items-center justify-between gap-1" style={{ fontSize: "var(--fs-sm)" }}>
            <span className="text-[var(--text-secondary)] truncate">PLEX 全服现价 & 500 月卡</span>
            <div className="flex items-center gap-1 shrink-0">
              <RhineBadge tone={pctToneBadge(pct90)} className="py-0 text-[10px]">
                90d {pct90 !== null && pct90 !== undefined ? `${pct90.toFixed(0)}%` : "—"}
              </RhineBadge>
              <RhineBadge tone={pctToneBadge(pct365)} className="py-0 text-[10px]">
                年 {pct365 !== null && pct365 !== undefined ? `${pct365.toFixed(0)}%` : "—"}
              </RhineBadge>
            </div>
          </div>
          <div className="text-[var(--text-bright)] font-bold tabular-nums truncate" style={{ fontSize: "var(--fs-xl)" }}>
            {fmtIsk(data?.plex_price, 2)} <span className="text-[var(--text-secondary)] font-normal text-[11px]">ISK</span>
          </div>
          <div className="text-[var(--text-primary)] tabular-nums truncate" style={{ fontSize: "var(--fs-sm)" }}>
            月卡 500 PLEX：{fmtIsk(data?.omega_monthly_isk, 0)} ISK
          </div>
          <div className={`tabular-nums truncate ${valueToneClass(data?.plex_chg_7d)}`} style={{ fontSize: "var(--fs-xs)" }}>
            7日：{fmtSignedPct(data?.plex_chg_7d, 2)}
            {low365 && high365 ? ` · 年区间 ${fmtIsk(low365, 2)}~${fmtIsk(high365, 2)}` : ""}
          </div>
        </div>

        <div className="bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] p-2.5 flex flex-col gap-1 min-w-0">
          <span className="text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-sm)" }}>
            技能提取器（脑抽）
          </span>
          <div className="text-[var(--text-primary)] font-bold tabular-nums truncate" style={{ fontSize: "var(--fs-xl)" }}>
            {fmtIsk(data?.extractor_price, 0)} <span className="text-[var(--text-secondary)] font-normal text-[11px]">ISK</span>
          </div>
          <div className={`tabular-nums truncate ${valueToneClass(data?.extractor_chg_7d)}`} style={{ fontSize: "var(--fs-sm)" }}>
            7日：{fmtSignedPct(data?.extractor_chg_7d, 2)}
          </div>
          <div className="text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-xs)" }}>
            Jita 成交均价
          </div>
        </div>

        <div className="bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] p-2.5 flex flex-col gap-1 min-w-0">
          <span className="text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-sm)" }}>
            大型技能注入器（脑浆）
          </span>
          <div className="text-[var(--text-primary)] font-bold tabular-nums truncate" style={{ fontSize: "var(--fs-xl)" }}>
            {fmtIsk(data?.injector_price, 0)} <span className="text-[var(--text-secondary)] font-normal text-[11px]">ISK</span>
          </div>
          <div className={`tabular-nums truncate ${valueToneClass(data?.injector_chg_7d)}`} style={{ fontSize: "var(--fs-sm)" }}>
            7日：{fmtSignedPct(data?.injector_chg_7d, 2)}
          </div>
          <div className="text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-xs)" }}>
            Jita 成交均价
          </div>
        </div>

        <div className="bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] p-2.5 flex flex-col gap-1 min-w-0">
          <span className="text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-sm)" }}>
            单号单月拔脑毛利 & 盈亏平衡 PLEX
          </span>
          <div
            className={`font-bold tabular-nums truncate ${valueToneClass(data?.single_slot_monthly_gross ?? data?.brain_net_profit)}`}
            style={{ fontSize: "var(--fs-xl)" }}
          >
            {fmtSignedIsk(data?.single_slot_monthly_gross ?? data?.brain_net_profit, 0)}
          </div>
          <div className={`tabular-nums truncate ${valueToneClass(data?.brain_net_profit)}`} style={{ fontSize: "var(--fs-sm)" }}>
            单管扣税净利：{fmtSignedIsk(data?.brain_net_profit, 0)}
            {data?.brain_margin_pct != null ? ` (${fmtSignedPct(data.brain_margin_pct, 1)})` : ""}
          </div>
          <div className="text-[var(--text-secondary)] tabular-nums truncate" style={{ fontSize: "var(--fs-xs)" }}>
            盈亏平衡：{fmtIsk(data?.breakeven_plex_isk, 2)}/PLEX
            {data?.skill_farm_monthly_net != null ? ` · 月净 ${fmtSignedIsk(data.skill_farm_monthly_net, 0)}` : ""}
          </div>
        </div>
      </div>

      {/* 税费口径与会计税开关条 */}
      <div
        className="shrink-0 flex items-center flex-wrap gap-2 px-2.5 py-1.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
        style={{ fontSize: "var(--fs-sm)" }}
      >
        <label className="inline-flex items-center gap-1.5 cursor-pointer select-none text-[var(--text-primary)]">
          <input
            type="checkbox"
            checked={useAccountingTax}
            onChange={(e) => setUseAccountingTax(e.target.checked)}
            className="accent-[var(--primary)]"
          />
          <span>应用会计学税率</span>
        </label>

        <div className="flex items-center gap-1">
          <span className="text-[var(--text-secondary)]">会计学：</span>
          {[0, 4, 5].map((lv) => (
            <RhineButton
              key={lv}
              size="compact"
              disabled={!useAccountingTax}
              variant={useAccountingTax && accountingLevel === lv ? "primary" : "default"}
              onClick={() => setAccountingLevel(lv)}
            >
              Lv{lv}
            </RhineButton>
          ))}
          <select
            value={accountingLevel}
            disabled={!useAccountingTax}
            onChange={(e) => setAccountingLevel(Number(e.target.value))}
            className="bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)] outline-none disabled:opacity-45"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            {[0, 1, 2, 3, 4, 5].map((lv) => (
              <option key={lv} value={lv}>
                Lv{lv}
              </option>
            ))}
          </select>
        </div>

        <div className="flex items-center gap-1">
          <span className="text-[var(--text-secondary)]">中介费：</span>
          <select
            value={brokerLevel}
            onChange={(e) => setBrokerLevel(Number(e.target.value))}
            className="bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)] outline-none"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            {[0, 1, 2, 3, 4, 5].map((lv) => (
              <option key={lv} value={lv}>
                Lv{lv}
              </option>
            ))}
          </select>
        </div>

        <RhineBadge tone={useAccountingTax ? "green" : "yellow"}>
          销售税 {data ? `${data.sales_tax_pct.toFixed(2)}%` : "—"} · 中介费 {data ? `${data.broker_fee_pct.toFixed(2)}%` : "—"}
        </RhineBadge>

        <div className="ml-auto text-[var(--text-secondary)] tabular-nums">
          500 PLEX 基准平衡价：{fmtIsk(data?.breakeven_plex_500, 2)} ISK/PLEX
        </div>
      </div>

      {/* 我的持仓成本 vs 市场现价 */}
      <RhineCard
        title="我的持仓成本 vs 市场现价"
        className="shrink-0"
        extra={
          <div className="flex items-center gap-2">
            <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
              合计扣税浮盈/亏：
              <strong className={`ml-1 tabular-nums ${valueToneClass(data?.holdings?.total_pnl)}`}>
                {fmtSignedIsk(data?.holdings?.total_pnl, 0)}
              </strong>
            </span>
            <RhineButton size="compact" disabled={savingHoldings} onClick={() => void commitHoldings()}>
              保存持仓
            </RhineButton>
            <RhineButton size="compact" variant="primary" disabled={savingHoldings} onClick={() => void syncFromAssets()}>
              从机库同步持仓
            </RhineButton>
          </div>
        }
      >
        <div className="p-2 grid grid-cols-1 lg:grid-cols-3 gap-2">
          {(
            [
              { key: "plex", title: "PLEX", qtyField: "plexQty", costField: "plexCost", row: holdingsRows[0] },
              { key: "ext", title: "技能提取器", qtyField: "extQty", costField: "extCost", row: holdingsRows[1] },
              { key: "inj", title: "大型技能注入器", qtyField: "injQty", costField: "injCost", row: holdingsRows[2] },
            ] as const
          ).map((item) => {
            const r = item.row;
            return (
              <div
                key={item.key}
                className="bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] p-2 flex flex-col gap-1.5 min-w-0"
              >
                <div className="flex items-center justify-between gap-2" style={{ fontSize: "var(--fs-sm)" }}>
                  <span className="text-[var(--text-bright)] font-semibold truncate">{item.title}</span>
                  <span className={`tabular-nums font-semibold shrink-0 ${valueToneClass(r?.pnl_total)}`}>
                    {fmtSignedIsk(r?.pnl_total, 0)} ({fmtSignedPct(r?.pnl_pct, 1)})
                  </span>
                </div>
                <div className="flex items-center gap-2 text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
                  <span>现价：{fmtIsk(r?.market_price, 0)}</span>
                  <span>单件浮盈：{fmtSignedIsk(r?.pnl_unit, 0)}</span>
                </div>
                <div className="flex items-center gap-2">
                  <RhineInput
                    label="量"
                    type="number"
                    min={0}
                    value={draft[item.qtyField]}
                    onChange={(e) => setDraft((prev) => ({ ...prev, [item.qtyField]: e.target.value }))}
                    onBlur={() => void commitHoldings()}
                    onKeyDown={handleHoldingKeyDown}
                    className="w-20 py-0.5 tabular-nums"
                  />
                  <RhineInput
                    label="均价"
                    type="number"
                    min={0}
                    placeholder="ISK"
                    value={draft[item.costField]}
                    onChange={(e) => setDraft((prev) => ({ ...prev, [item.costField]: e.target.value }))}
                    onBlur={() => void commitHoldings()}
                    onKeyDown={handleHoldingKeyDown}
                    className="flex-1 min-w-0 w-full py-0.5 tabular-nums"
                  />
                </div>
              </div>
            );
          })}
        </div>
      </RhineCard>

      {/* PLEX K 线 / 脑浆与 1/3/5/10 账号收益曲线 */}
      <RhineChartStage
        title={chartMode === "plex" ? "PLEX 日K线与 90d / 365d 分位参考线" : "SP 农场收益曲线（1 / 3 / 5 / 10 账号）"}
        note={data?.price_basis_text ?? ""}
        initialHeight={360}
        minHeight={280}
        persistKey="pulse_plex_sp_chart"
        className="shrink-0"
      >
        <div className="flex flex-col h-full min-h-0 p-2 gap-1.5">
          <div className="flex items-center flex-wrap gap-1.5 shrink-0">
            <RhineButton
              size="compact"
              variant={chartMode === "plex" ? "primary" : "default"}
              onClick={() => setChartMode("plex")}
            >
              PLEX 日K线
            </RhineButton>
            <RhineButton
              size="compact"
              variant={chartMode === "brain" ? "primary" : "default"}
              onClick={() => setChartMode("brain")}
            >
              SP 农场收益曲线
            </RhineButton>

            {chartMode === "brain" && (
              <>
                <span className="h-4 w-[1px] bg-[var(--border)] mx-0.5" />
                {(
                  [
                    { key: "tube", label: "单管净利" },
                    { key: "monthly_gross", label: "月毛利" },
                    { key: "monthly_net", label: "月净利(含月卡)" },
                  ] as const
                ).map((m) => (
                  <RhineButton
                    key={m.key}
                    size="compact"
                    variant={brainMode === m.key ? "primary" : "default"}
                    onClick={() => setBrainMode(m.key)}
                  >
                    {m.label}
                  </RhineButton>
                ))}
                {brainMode !== "tube" && (
                  <>
                    <span className="h-4 w-[1px] bg-[var(--border)] mx-0.5" />
                    {ACCOUNT_COUNTS.map((n) => (
                      <RhineButton
                        key={n}
                        size="compact"
                        variant={selectedAccounts.includes(n) ? "primary" : "default"}
                        onClick={() => toggleAccountSeries(n)}
                      >
                        {n}号
                      </RhineButton>
                    ))}
                  </>
                )}
              </>
            )}

            <div className="ml-auto flex items-center gap-1">
              {DAY_OPTIONS.map((opt) => (
                <RhineButton
                  key={opt.days}
                  size="compact"
                  variant={days === opt.days ? "primary" : "default"}
                  onClick={() => setDays(opt.days)}
                >
                  {opt.label}
                </RhineButton>
              ))}
            </div>
          </div>

          <div className="flex-1 min-h-0">
            <RhineEChart option={chartMode === "plex" ? plexChartOption : brainChartOption} height="100%" />
          </div>
        </div>
      </RhineChartStage>

      {/* 角色 SP 训练档案卡 */}
      <RhineCard title="角色 SP 训练档案与订阅参数" className="shrink-0">
        <div className="p-2.5 flex flex-col gap-2">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2" style={{ fontSize: "var(--fs-sm)" }}>
            <div className="flex items-center gap-1">
              <span className="text-[var(--text-secondary)]">属性分配：</span>
              {REMAP_OPTIONS.map((opt) => (
                <RhineButton
                  key={opt.key}
                  size="compact"
                  variant={remapMode === opt.key ? "primary" : "default"}
                  onClick={() => setRemapMode(opt.key)}
                >
                  {opt.label}
                </RhineButton>
              ))}
            </div>

            <div className="flex items-center gap-1">
              <span className="text-[var(--text-secondary)]">脑插：</span>
              {IMPLANT_OPTIONS.map((opt) => (
                <RhineButton
                  key={opt.val}
                  size="compact"
                  variant={implantBonus === opt.val ? "primary" : "default"}
                  onClick={() => setImplantBonus(opt.val)}
                >
                  {opt.label}
                </RhineButton>
              ))}
            </div>

            <div className="flex items-center gap-1">
              <span className="text-[var(--text-secondary)]">生物学：</span>
              {[0, 1, 2, 3, 4, 5].map((lv) => (
                <RhineButton
                  key={lv}
                  size="compact"
                  variant={biologyLevel === lv ? "primary" : "default"}
                  onClick={() => setBiologyLevel(lv)}
                >
                  Lv{lv}
                </RhineButton>
              ))}
            </div>

            <div className="flex items-center gap-1">
              <span className="text-[var(--text-secondary)]">角色 SP：</span>
              {TIER_OPTIONS.map((opt) => (
                <RhineButton
                  key={opt.key}
                  size="compact"
                  variant={spTier === opt.key ? "primary" : "default"}
                  onClick={() => setSpTier(opt.key)}
                >
                  {opt.label}
                </RhineButton>
              ))}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2" style={{ fontSize: "var(--fs-sm)" }}>
            <span className="text-[var(--text-secondary)]">单月订阅成本：</span>
            {MONTHLY_PLEX_PRESETS.map((opt) => (
              <RhineButton
                key={opt.val}
                size="compact"
                variant={monthlyPlex === opt.val ? "primary" : "default"}
                onClick={() => setMonthlyPlex(opt.val)}
              >
                {opt.label}
              </RhineButton>
            ))}
            <RhineInput
              label="自定义"
              type="number"
              min={50}
              max={1000}
              value={monthlyPlex}
              onChange={(e) => {
                const n = Number(e.target.value);
                if (Number.isFinite(n) && n >= 50 && n <= 1000) setMonthlyPlex(Math.round(n));
              }}
              className="w-20 py-0.5 tabular-nums"
            />
          </div>

          <div className="flex flex-wrap items-center gap-5 pt-1 border-t border-[var(--border)]/60" style={{ fontSize: "var(--fs-sm)" }}>
            <span>
              <span className="text-[var(--text-secondary)]">训练速度：</span>
              <strong className="text-[var(--text-primary)] tabular-nums">
                {profile?.sp_per_hour != null ? `${fmtNum(profile.sp_per_hour, 0)} SP/h` : "—"}
              </strong>
            </span>
            <span>
              <span className="text-[var(--text-secondary)]">月产 SP：</span>
              <strong className="text-[var(--text-primary)] tabular-nums">
                {profile?.monthly_sp != null ? `${fmtNum(profile.monthly_sp, 0)} SP` : "—"}
              </strong>
            </span>
            <span>
              <span className="text-[var(--text-secondary)]">月可提取：</span>
              <strong className="text-[var(--accent-green)] tabular-nums">
                {profile?.monthly_extractions != null ? `${profile.monthly_extractions.toFixed(2)} 管/月` : "—"}
              </strong>
            </span>
            <span>
              <span className="text-[var(--text-secondary)]">单号月净盈亏：</span>
              <strong className={`tabular-nums ${valueToneClass(data?.skill_farm_monthly_net)}`}>
                {fmtSignedIsk(data?.skill_farm_monthly_net, 0)}
              </strong>
            </span>
          </div>
        </div>
      </RhineCard>

      {/* SP 获取成本阶梯表（默认含 6 档 + 脑部加速器） */}
      <RhineCard title={`SP 获取成本与加速器对照表（${spCostRows.length} 项）`} className="shrink-0 min-h-[260px]">
        <div className="h-[280px]">
          <RhineDataTable
            data={spCostRows}
            columns={spCostColumns}
            persistKey="pulse_sp_cost_table"
            initialSorting={[{ id: "isk_per_10k_sp", desc: false }]}
            emptyText="暂无 SP 成本数据，请先通过「数据同步」更新"
            getRowId={(row, idx) => `${row.method}-${idx}`}
          />
        </div>
      </RhineCard>
    </div>
  );
};
