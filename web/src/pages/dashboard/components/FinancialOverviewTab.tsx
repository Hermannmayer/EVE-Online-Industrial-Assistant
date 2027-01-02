/** 经营总览 Tab 1：净现金流 vs 已实现损益双曲线（可切资产净值）、4 项费用拆解环图与盈利/亏损 Top 10。 */

import React, { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { EChartsOption } from "echarts";
import { RhineEChart } from "../../../components/chart/RhineEChart";
import { readThemeCssVar } from "../../../lib/themeColor";
import { useShellStore } from "../../../stores/useShellStore";
import { HelpPopover } from "../../../components/ui/HelpPopover";
import { RhineButton, RhineCard } from "../../../components/ui/RhineControls";
import type { NavKey } from "../../../theme/tokens";
import { AssetChartPanel } from "../../query/components/AssetChartPanel";
import { OccupancyPanel } from "../../query/components/OccupancyPanel";
import { OpenOrdersPanel, type OpenOrdersPanelProps } from "../../query/components/OpenOrdersPanel";
import type { DashboardRangeKey, DashboardResp } from "../../query/types";
import type { FinancialOverviewResp } from "../types";

function fmtCompact(val: number): string {
  const abs = Math.abs(val);
  if (abs >= 1_000_000_000) return `${(val / 1_000_000_000).toFixed(2)}B`;
  if (abs >= 1_000_000) return `${(val / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) return `${(val / 1_000).toFixed(0)}K`;
  return val.toFixed(0);
}

interface FinancialOverviewTabProps {
  overview: FinancialOverviewResp | null;
  dashboard: DashboardResp | null;
  assetRangeKey: DashboardRangeKey;
  hiddenSeries: Record<string, boolean>;
  assetChartOption: EChartsOption;
  onAssetRangeChange: (key: DashboardRangeKey) => void;
  onToggleSeries: (key: string) => void;
  onOpenItemsTab: () => void;
  setNav: (nav: NavKey) => void;
  chartModeOverride?: "pnl" | "asset" | null;
  onChartModeOverrideChange?: (mode: "pnl" | "asset") => void;
  expenseSectionRef?: React.RefObject<HTMLDivElement | null>;
  opsSectionRef?: React.RefObject<HTMLDivElement | null>;
  openOrders?: OpenOrdersPanelProps;
}

export const FinancialOverviewTab: React.FC<FinancialOverviewTabProps> = ({
  overview,
  dashboard,
  assetRangeKey,
  hiddenSeries,
  assetChartOption,
  onAssetRangeChange,
  onToggleSeries,
  onOpenItemsTab,
  setNav,
  chartModeOverride: controlledChartMode,
  onChartModeOverrideChange,
  expenseSectionRef,
  opsSectionRef,
  openOrders,
}) => {
  const { t } = useTranslation();
  const themeId = useShellStore((s) => s.themeId);
  const accentId = useShellStore((s) => s.rhine.accent);
  const [innerChartModeOverride, setInnerChartModeOverride] = useState<"pnl" | "asset" | null>(null);
  const chartModeOverride = controlledChartMode !== undefined ? controlledChartMode : innerChartModeOverride;
  const hasPnlSeries = (overview?.daily_series?.length ?? 0) > 0;
  const hasAssetHistory = (dashboard?.asset_history?.length ?? 0) > 0;
  const effectiveChartMode: "pnl" | "asset" =
    chartModeOverride ?? (!hasPnlSeries && hasAssetHistory ? "asset" : "pnl");

  const switchChartMode = (next: "pnl" | "asset") => {
    setInnerChartModeOverride(next);
    onChartModeOverrideChange?.(next);
  };

  const pnlOption: EChartsOption = useMemo(() => {
    const series = overview?.daily_series ?? [];
    const textSecondary = readThemeCssVar("--text-secondary", "#8b95a7");
    const splitLineColor = readThemeCssVar("--border-subtle", "rgba(148,163,184,0.12)");
    const cashflowColor = readThemeCssVar("--accent-cyan", "#22d3ee");
    const profitColor = readThemeCssVar("--accent-green", "#34d399");
    return {
      tooltip: { trigger: "axis" },
      legend: {
        top: 2,
        textStyle: { color: textSecondary, fontSize: 11 },
      },
      grid: { top: 30, right: 16, bottom: 26, left: 56 },
      xAxis: {
        type: "category",
        data: series.map((d) => d.date),
        axisLabel: { color: textSecondary, fontSize: 10 },
      },
      yAxis: {
        type: "value",
        axisLabel: {
          color: textSecondary,
          fontSize: 10,
          formatter: (v: number) => fmtCompact(v),
        },
        splitLine: { lineStyle: { color: splitLineColor } },
      },
      series: [
        {
          name: t("dashboard.overview.seriesCashflow"),
          type: "line",
          smooth: true,
          data: series.map((d) => d.operating_cashflow),
          lineStyle: { color: cashflowColor, width: 2 },
          itemStyle: { color: cashflowColor },
        },
        {
          name: t("dashboard.overview.seriesProfit"),
          type: "line",
          smooth: true,
          data: series.map((d) => d.realized_profit),
          lineStyle: { color: profitColor, width: 2 },
          itemStyle: { color: profitColor },
        },
      ],
    };
  }, [overview, t, themeId, accentId]);

  const expenseRows = useMemo(() => {
    const exp = overview?.expense_breakdown;
    const broker = exp?.broker_fee ?? 0;
    const sales = exp?.sales_tax ?? 0;
    const ind = exp?.industry_tax ?? 0;
    const ops = exp?.facility_ops ?? 0;
    const total = broker + sales + ind + ops;
    const colorBroker = readThemeCssVar("--accent-yellow", "#f5b82e");
    const colorSales = readThemeCssVar("--accent-red", "#ff4d5a");
    const colorInd = readThemeCssVar("--accent-cyan", "#22d3ee");
    const colorOps = readThemeCssVar("--accent-purple", "#a78bfa");
    return [
      { key: "broker_fee", label: t("dashboard.expenses.brokerFee"), value: broker, color: colorBroker },
      { key: "sales_tax", label: t("dashboard.expenses.salesTax"), value: sales, color: colorSales },
      { key: "industry_tax", label: t("dashboard.expenses.industryTax"), value: ind, color: colorInd },
      { key: "facility_ops", label: t("dashboard.expenses.facilityOps"), value: ops, color: colorOps },
    ].map((r) => ({ ...r, pct: total > 0 ? (r.value / total) * 100 : 0 }));
  }, [overview, t, themeId, accentId]);

  const pieOption: EChartsOption = useMemo(
    () => ({
      tooltip: { trigger: "item" },
      series: [
        {
          type: "pie",
          radius: ["48%", "74%"],
          label: { show: false },
          data: expenseRows.map((r) => ({
            name: r.label,
            value: r.value,
            itemStyle: { color: r.color },
          })),
        },
      ],
    }),
    [expenseRows]
  );

  const topProfit = overview?.top_profit ?? [];
  const topLoss = overview?.top_loss ?? [];

  const LAYOUT_KEY = "eve_dashboard_overview_layout_v1";
  const [layout, setLayout] = useState<{
    topHeight: number;
    topSplitPct: number;
    opsHeight: number;
    opsSplitPct: number;
  }>(() => {
    const defaults = { topHeight: 280, topSplitPct: 64, opsHeight: 420, opsSplitPct: 50 };
    try {
      const raw = localStorage.getItem(LAYOUT_KEY);
      if (!raw) return defaults;
      const p = JSON.parse(raw) as Partial<typeof defaults>;
      return {
        topHeight: Math.max(220, Math.min(520, Number(p.topHeight) || defaults.topHeight)),
        topSplitPct: Math.max(42, Math.min(78, Number(p.topSplitPct) || defaults.topSplitPct)),
        opsHeight: Math.max(260, Math.min(760, Number(p.opsHeight) || defaults.opsHeight)),
        opsSplitPct: Math.max(30, Math.min(70, Number(p.opsSplitPct) || defaults.opsSplitPct)),
      };
    } catch {
      return defaults;
    }
  });

  useEffect(() => {
    try {
      localStorage.setItem(LAYOUT_KEY, JSON.stringify(layout));
    } catch {
      // ignore storage errors
    }
  }, [layout]);

  const topRowRef = useRef<HTMLDivElement | null>(null);
  const opsRowRef = useRef<HTMLDivElement | null>(null);
  const dragRef = useRef<{
    kind: "topHeight" | "topSplit" | "opsHeight" | "opsSplit";
    startPos: number;
    startVal: number;
    containerSize: number;
  } | null>(null);
  const [dragging, setDragging] = useState(false);

  useEffect(() => {
    if (!dragging) return;
    const onMove = (e: MouseEvent) => {
      const d = dragRef.current;
      if (!d) return;
      if (d.kind === "topHeight") {
        setLayout((prev) => ({
          ...prev,
          topHeight: Math.max(220, Math.min(520, Math.round(d.startVal + (e.clientY - d.startPos)))),
        }));
      } else if (d.kind === "opsHeight") {
        setLayout((prev) => ({
          ...prev,
          opsHeight: Math.max(260, Math.min(760, Math.round(d.startVal + (e.clientY - d.startPos)))),
        }));
      } else if (d.kind === "topSplit" && d.containerSize > 0) {
        const deltaPct = ((e.clientX - d.startPos) / d.containerSize) * 100;
        setLayout((prev) => ({
          ...prev,
          topSplitPct: Math.max(42, Math.min(78, Math.round((d.startVal + deltaPct) * 10) / 10)),
        }));
      } else if (d.kind === "opsSplit" && d.containerSize > 0) {
        const deltaPct = ((e.clientX - d.startPos) / d.containerSize) * 100;
        setLayout((prev) => ({
          ...prev,
          opsSplitPct: Math.max(30, Math.min(70, Math.round((d.startVal + deltaPct) * 10) / 10)),
        }));
      }
    };
    const onUp = () => {
      dragRef.current = null;
      setDragging(false);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    return () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
  }, [dragging]);

  const startDrag = (
    kind: "topHeight" | "topSplit" | "opsHeight" | "opsSplit",
    e: React.MouseEvent
  ) => {
    e.preventDefault();
    if (kind === "topHeight") {
      dragRef.current = { kind, startPos: e.clientY, startVal: layout.topHeight, containerSize: 0 };
    } else if (kind === "opsHeight") {
      dragRef.current = { kind, startPos: e.clientY, startVal: layout.opsHeight, containerSize: 0 };
    } else if (kind === "topSplit") {
      const w = topRowRef.current?.getBoundingClientRect().width || 1000;
      dragRef.current = { kind, startPos: e.clientX, startVal: layout.topSplitPct, containerSize: w };
    } else {
      const w = opsRowRef.current?.getBoundingClientRect().width || 1000;
      dragRef.current = { kind, startPos: e.clientX, startVal: layout.opsSplitPct, containerSize: w };
    }
    setDragging(true);
  };

  return (
    <div className={`@container flex flex-col gap-1 h-full min-h-0 overflow-auto pr-0.5 ${dragging ? "select-none" : ""}`}>
      <div
        ref={topRowRef}
        style={{ height: `${layout.topHeight}px` }}
        className="flex flex-col @min-[860px]:flex-row shrink-0 min-h-[220px] @max-[859px]:!h-auto @max-[859px]:gap-2"
      >
        <div
          style={{ flexBasis: `${layout.topSplitPct}%` }}
          className="min-w-0 min-h-[240px] @min-[860px]:min-h-0 h-full flex flex-col @max-[859px]:!basis-auto @max-[859px]:h-[280px]"
        >
          {effectiveChartMode === "asset" ? (
            <div className="relative h-full min-h-0">
              <div className="absolute right-3 top-1.5 z-10">
                <RhineButton size="compact" onClick={() => switchChartMode("pnl")}>
                  {t("dashboard.overview.switchToPnl")}
                </RhineButton>
              </div>
              <AssetChartPanel
                dashboard={dashboard}
                rangeKey={assetRangeKey}
                hiddenSeries={hiddenSeries}
                assetChartOption={assetChartOption}
                onRangeChange={onAssetRangeChange}
                onToggleSeries={onToggleSeries}
                setNav={setNav}
              />
            </div>
          ) : (
            <RhineCard title={t("dashboard.overview.pnlChartTitle")} className="h-full min-h-0">
              <div className="flex flex-col h-full p-2 gap-1 min-h-0">
                <div className="flex items-center justify-between gap-2 shrink-0">
                  <HelpPopover label={t("dashboard.help.pnlTitle")}>
                    {t("dashboard.help.pnlBody")}
                  </HelpPopover>
                  <RhineButton size="compact" onClick={() => switchChartMode("asset")}>
                    {t("dashboard.overview.switchToAsset")}
                  </RhineButton>
                </div>
                <div className="flex-1 min-h-[140px]">
                  {(overview?.daily_series?.length ?? 0) === 0 ? (
                    <div className="h-full flex items-center justify-center text-[12px] text-[var(--text-secondary)]">
                      {t("dashboard.overview.emptySeries")}
                    </div>
                  ) : (
                    <RhineEChart option={pnlOption} height="100%" />
                  )}
                </div>
              </div>
            </RhineCard>
          )}
        </div>

        <div
          role="separator"
          aria-orientation="vertical"
          title={t("dashboard.overview.resizePane")}
          onMouseDown={(e) => startDrag("topSplit", e)}
          className="hidden @min-[860px]:block w-2 shrink-0 cursor-col-resize hover:bg-[var(--primary)]/35 active:bg-[var(--primary)]/55 transition-colors rounded-[1px]"
        />

        <div
          ref={expenseSectionRef}
          style={{ flexBasis: `${100 - layout.topSplitPct}%` }}
          className="min-w-0 min-h-[220px] @min-[860px]:min-h-0 h-full @max-[859px]:!basis-auto"
        >
          <RhineCard title={t("dashboard.expenses.title")} className="h-full min-h-0">
            <div className="flex flex-col h-full p-2 gap-2 min-h-0 overflow-y-auto">
              <div className="flex items-center justify-between shrink-0">
                <HelpPopover label={t("dashboard.help.expensesTitle")}>
                  {t("dashboard.help.expensesBody")}
                </HelpPopover>
                <span className="text-[11px] font-semibold tabular-nums text-[var(--text-secondary)]">
                  {fmtCompact(overview?.kpi.total_expenses ?? 0)} ISK
                </span>
              </div>
              <div className="flex-1 min-h-0 flex items-center gap-3 flex-wrap sm:flex-nowrap">
                <div className="w-[128px] h-[128px] shrink-0 mx-auto">
                  <RhineEChart option={pieOption} height={128} />
                </div>
                <div className="flex-1 min-w-[140px] space-y-2 text-[11px] tabular-nums">
                  {expenseRows.map((row) => (
                    <div key={row.key} className="space-y-0.5">
                      <div className="flex items-center justify-between gap-2">
                        <span className="flex items-center gap-1.5 min-w-0">
                          <span className="w-2 h-2 rounded-full shrink-0" style={{ background: row.color }} />
                          <span className="truncate" title={row.label}>{row.label}</span>
                        </span>
                        <span className="shrink-0 text-[10.5px]">
                          {fmtCompact(row.value)} ({row.pct.toFixed(1)}%)
                        </span>
                      </div>
                      <div className="h-1.5 rounded-full bg-[var(--bg-hover)] overflow-hidden">
                        <div className="h-full" style={{ width: `${row.pct}%`, background: row.color }} />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </RhineCard>
        </div>
      </div>

      <div
        role="separator"
        aria-orientation="horizontal"
        title={t("dashboard.overview.resizeHeight")}
        onMouseDown={(e) => startDrag("topHeight", e)}
        className="h-1.5 shrink-0 cursor-row-resize hover:bg-[var(--primary)]/35 active:bg-[var(--primary)]/55 transition-colors rounded-[1px]"
      />

      <div
        className={`grid grid-cols-1 gap-2 shrink-0 ${
          topLoss.length === 0 && topProfit.length > 0 ? "md:grid-cols-[2fr_1fr]" : "md:grid-cols-2"
        }`}
      >
        <RhineCard title={t("dashboard.overview.topProfitTitle")}>
          <div className="p-2 space-y-1 max-h-[190px] overflow-y-auto">
            <div className="flex justify-end">
              <button
                type="button"
                onClick={onOpenItemsTab}
                className="text-[10px] text-[var(--primary)] hover:underline cursor-pointer bg-transparent border-0"
              >
                {t("dashboard.overview.viewAll")}
              </button>
            </div>
            {topProfit.length === 0 ? (
              <div className="py-3 text-center text-[11px] text-[var(--text-secondary)]">
                {t("dashboard.overview.emptyTopProfit")}
              </div>
            ) : (
              topProfit.map((item) => (
                <div key={item.type_id} className="flex items-center justify-between gap-2 text-[11px] py-0.5 border-b border-[var(--border)]/30 last:border-0">
                  <span className="truncate">{item.name}</span>
                  <span className="tabular-nums text-[var(--accent-green)] shrink-0">
                    +{fmtCompact(item.realized_profit)}
                  </span>
                </div>
              ))
            )}
          </div>
        </RhineCard>

        <RhineCard title={t("dashboard.overview.topLossTitle")}>
          <div className="p-2 space-y-1 max-h-[190px] overflow-y-auto">
            <div className="flex justify-end">
              <button
                type="button"
                onClick={onOpenItemsTab}
                className="text-[10px] text-[var(--primary)] hover:underline cursor-pointer bg-transparent border-0"
              >
                {t("dashboard.overview.viewAll")}
              </button>
            </div>
            {topLoss.length === 0 ? (
              <div className="py-3 text-center text-[11px] text-[var(--text-secondary)]">
                {t("dashboard.overview.emptyTopLoss")}
              </div>
            ) : (
              topLoss.map((item) => (
                <div key={item.type_id} className="flex items-center justify-between gap-2 text-[11px] py-0.5 border-b border-[var(--border)]/30 last:border-0">
                  <span className="truncate">{item.name}</span>
                  <span className="tabular-nums text-[var(--accent-red)] shrink-0">
                    {fmtCompact(item.realized_profit)}
                  </span>
                </div>
              ))
            )}
          </div>
        </RhineCard>
      </div>

      {openOrders && (
        <>
          <div
            ref={opsSectionRef}
            style={{ height: `${layout.opsHeight}px` }}
            className="flex flex-col @min-[860px]:flex-row shrink-0 min-h-[260px] @max-[859px]:!h-auto @max-[859px]:gap-2"
          >
            <div
              style={{ flexBasis: `${layout.opsSplitPct}%` }}
              className="min-w-0 min-h-[280px] @min-[860px]:min-h-0 h-full @max-[859px]:!basis-auto @max-[859px]:h-[340px]"
            >
              <OccupancyPanel dashboard={dashboard} setNav={setNav} />
            </div>
            <div
              role="separator"
              aria-orientation="vertical"
              title={t("dashboard.overview.resizePane")}
              onMouseDown={(e) => startDrag("opsSplit", e)}
              className="hidden @min-[860px]:block w-2 shrink-0 cursor-col-resize hover:bg-[var(--primary)]/35 active:bg-[var(--primary)]/55 transition-colors rounded-[1px]"
            />
            <div
              style={{ flexBasis: `${100 - layout.opsSplitPct}%` }}
              className="min-w-0 min-h-[280px] @min-[860px]:min-h-0 h-full @max-[859px]:!basis-auto @max-[859px]:h-[340px]"
            >
              <OpenOrdersPanel {...openOrders} />
            </div>
          </div>
          <div
            role="separator"
            aria-orientation="horizontal"
            title={t("dashboard.overview.resizeHeight")}
            onMouseDown={(e) => startDrag("opsHeight", e)}
            className="h-1.5 shrink-0 cursor-row-resize hover:bg-[var(--primary)]/35 active:bg-[var(--primary)]/55 transition-colors rounded-[1px]"
          />
        </>
      )}
    </div>
  );
};
