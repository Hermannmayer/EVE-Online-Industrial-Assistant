/** 市场脉搏趋势、K 线与单品详情图表的 ECharts option 构建函数。 */

import type * as echarts from "echarts";
import type { TFunction } from "i18next";
import { fmtIsk } from "../../../../lib/api";
import { escapeHtml, readThemeCssVar } from "../../../../lib/themeColor";
import type { AnchorLine, ItemDetailPayload } from "../../types/pulse";

/** 构建板块走势/剪刀差与成交额图表的 option。 */
export function buildPulseTrendOption(
  activeChain: Record<string, unknown> | null,
  showScissors: boolean,
  t: TFunction
): echarts.EChartsOption {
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

  const cPrimary = readThemeCssVar("--primary", "#ff6b2b");
  const cCyan = readThemeCssVar("--accent-cyan", "#22d3ee");
  const cGreen = readThemeCssVar("--accent-green", "#34d399");
  const cRed = readThemeCssVar("--accent-red", "#ff4d5a");
  const cSecondary = readThemeCssVar("--text-secondary", "#8b95a7");

  const isPriceOnly = Boolean(activeChain?.price_only) || (cost.length > 0 && cost.every((v) => v === null || v === undefined));
  const series: echarts.SeriesOption[] = [];
  if (showScissors && !isPriceOnly && (prod.length > 0 || cost.length > 0)) {
    series.push(
      {
        name: t("monitor.pulse.seriesProductIndex"),
        type: "line",
        showSymbol: false,
        smooth: true,
        data: prod,
        lineStyle: { width: 2, color: cPrimary },
        itemStyle: { color: cPrimary },
      },
      {
        name: t("monitor.pulse.seriesMaterialCostIndex"),
        type: "line",
        showSymbol: false,
        smooth: true,
        data: cost,
        lineStyle: { width: 2, color: cCyan },
        itemStyle: { color: cCyan },
      }
    );
  } else if (showScissors && isPriceOnly && prod.length > 0) {
    series.push({
      name: t("monitor.pulse.seriesProductIndex"),
      type: "line",
      showSymbol: false,
      smooth: true,
      data: prod,
      lineStyle: { width: 2, color: cPrimary },
      itemStyle: { color: cPrimary },
    });
  } else {
    series.push({
      name: t("monitor.pulse.seriesDailyChangePct"),
      type: "bar",
      data: dailyChg.map((v) => ({
        value: v ?? 0,
        itemStyle: { color: (v ?? 0) >= 0 ? cGreen : cRed },
      })),
    });
  }

  if (turnover.length > 0) {
    series.push({
      name: t("monitor.pulse.turnover"),
      type: "bar",
      xAxisIndex: 1,
      yAxisIndex: 1,
      data: turnover,
      itemStyle: { color: cSecondary, opacity: 0.38 },
    });
  }

  const scissorsTooltipFormatter = (params: unknown): string => {
    const items = Array.isArray(params) ? (params as Array<Record<string, unknown>>) : [];
    if (!items.length) return "";
    const dateLabel = escapeHtml(items[0]?.axisValue ?? "");
    const idx = typeof items[0]?.dataIndex === "number" ? items[0].dataIndex : -1;
    const pVal = idx >= 0 && idx < prod.length ? prod[idx] : null;
    const cVal = idx >= 0 && idx < cost.length ? cost[idx] : null;
    const tVal = idx >= 0 && idx < turnover.length ? turnover[idx] : null;
    const lines: string[] = [`<div style="font-weight:600;margin-bottom:4px">${dateLabel}</div>`];
    const row = (color: string, label: string, val: string) =>
      `<div style="display:flex;justify-content:space-between;gap:14px;font-variant-numeric:tabular-nums"><span><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${escapeHtml(color)};margin-right:6px"></span>${escapeHtml(label)}</span><span style="font-weight:600">${escapeHtml(val)}</span></div>`;
    if (pVal !== null && pVal !== undefined && Number.isFinite(pVal)) {
      lines.push(row(cPrimary, t("monitor.pulse.seriesProductIndex"), `${fmtIsk(pVal, 2)} ISK`));
    }
    if (cVal !== null && cVal !== undefined && Number.isFinite(cVal)) {
      lines.push(row(cCyan, t("monitor.pulse.seriesMaterialCostIndex"), `${fmtIsk(cVal, 2)} ISK`));
    }
    if (
      pVal !== null &&
      pVal !== undefined &&
      cVal !== null &&
      cVal !== undefined &&
      Number.isFinite(pVal) &&
      Number.isFinite(cVal)
    ) {
      const margin = pVal - cVal;
      const marginPct = pVal > 0 ? (margin / pVal) * 100 : null;
      const marginColor = margin >= 0 ? cGreen : cRed;
      const marginSign = margin >= 0 ? "+" : "";
      lines.push(
        row(
          marginColor,
          t("monitor.pulse.tooltipImpliedMargin"),
          `${marginSign}${fmtIsk(margin, 2)} ISK`
        )
      );
      if (marginPct !== null && Number.isFinite(marginPct)) {
        const pctSign = marginPct >= 0 ? "+" : "";
        lines.push(
          row(
            marginColor,
            t("monitor.pulse.tooltipMarginPct"),
            `${pctSign}${marginPct.toFixed(2)}%`
          )
        );
      }
    }
    if (tVal !== null && tVal !== undefined && Number.isFinite(tVal)) {
      lines.push(row(cSecondary, t("monitor.pulse.turnover"), `${fmtIsk(tVal, 2)} ISK`));
    }
    return lines.join("");
  };

  return {
    animation: false,
    legend: { top: 2, left: 8, textStyle: { fontSize: 10 } },
    tooltip: showScissors
      ? { trigger: "axis", formatter: scissorsTooltipFormatter }
      : { trigger: "axis" },
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    grid: [
      { left: showScissors ? 66 : 52, right: 18, top: 28, height: "58%" },
      { left: showScissors ? 66 : 52, right: 18, top: "74%", height: "16%" },
    ],
    xAxis: [
      { type: "category", data: dates, axisLabel: { show: false } },
      { type: "category", gridIndex: 1, data: dates },
    ],
    yAxis: [
      {
        scale: true,
        axisLabel: {
          formatter: (v: number) => (showScissors ? fmtIsk(v, 1) : `${v.toFixed(1)}%`),
        },
      },
      { gridIndex: 1, splitNumber: 2, axisLabel: { formatter: (v: number) => fmtIsk(v) } },
    ],
    dataZoom: [{ type: "inside", xAxisIndex: [0, 1], start: 0, end: 100 }],
    series,
  };
}

/** 构建单品 K 线与成交量图表的 option。 */
export function buildPulseKlineOption(
  klinePayload: ItemDetailPayload | null,
  showMa5: boolean,
  showMa10: boolean,
  showMa20: boolean,
  t: TFunction
): echarts.EChartsOption {
  const cGreen = readThemeCssVar("--accent-green", "#34d399");
  const cRed = readThemeCssVar("--accent-red", "#ff4d5a");
  const cCyan = readThemeCssVar("--accent-cyan", "#22d3ee");
  const cYellow = readThemeCssVar("--accent-yellow", "#f5b82e");
  const cPurple = readThemeCssVar("--accent-purple", "#a78bfa");
  const klineLabel = t("monitor.common.kline");
  const volumeLabel = t("monitor.common.volume");
  const candles = klinePayload?.candles || [];
  const dates = candles.map((c) => c.date);
  const ohlc = candles.map((c) => [c.open, c.close, c.low, c.high]);
  const vols = candles.map((c) => ({
    value: c.volume,
    itemStyle: {
      color: c.close >= c.open ? cGreen : cRed,
      opacity: 0.45,
    },
  }));
  const refLines = klinePayload?.ref_lines || klinePayload?.anchors || [];
  const markLineData = refLines.map((r) => ({
    yAxis: r.value,
    name: r.label,
    lineStyle: { color: r.color || cCyan, type: "dashed" as const, width: 1.5 },
    label: {
      show: true,
      formatter: `${r.label}: ${fmtIsk(r.value, 2)}`,
      color: r.color || cCyan,
      position: "insideEndTop" as const,
    },
  }));

  const series: echarts.SeriesOption[] = [
    {
      name: klineLabel,
      type: "candlestick",
      data: ohlc,
      itemStyle: {
        color: cGreen,
        color0: cRed,
        borderColor: cGreen,
        borderColor0: cRed,
      },
      markLine: markLineData.length > 0 ? { symbol: "none", silent: true, data: markLineData } : undefined,
    },
  ];
  if (showMa5) {
    series.push({ name: "MA5", type: "line", data: candles.map((c) => c.ma5), showSymbol: false, smooth: true, lineStyle: { width: 1.2, color: cYellow } });
  }
  if (showMa10) {
    series.push({ name: "MA10", type: "line", data: candles.map((c) => c.ma10), showSymbol: false, smooth: true, lineStyle: { width: 1.2, color: cCyan } });
  }
  if (showMa20) {
    series.push({ name: "MA20", type: "line", data: candles.map((c) => c.ma20), showSymbol: false, smooth: true, lineStyle: { width: 1.2, color: cPurple } });
  }
  series.push({ name: volumeLabel, type: "bar", xAxisIndex: 1, yAxisIndex: 1, data: vols });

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
}

/** 构建单品详情抽屉中价格带/K 线与成交量图表的 option。 */
export function buildPulseDetailOption(
  data: ItemDetailPayload | null,
  chartType: "band" | "candle",
  effectiveRefs: AnchorLine[],
  t: TFunction
): echarts.EChartsOption {
  const cPrimary = readThemeCssVar("--primary", "#ff6b2b");
  const cCyan = readThemeCssVar("--accent-cyan", "#22d3ee");
  const cGreen = readThemeCssVar("--accent-green", "#34d399");
  const cRed = readThemeCssVar("--accent-red", "#ff4d5a");
  const cYellow = readThemeCssVar("--accent-yellow", "#f5b82e");
  const cPurple = readThemeCssVar("--accent-purple", "#a78bfa");
  const cSecondary = readThemeCssVar("--text-secondary", "#8b95a7");
  const klineLabel = t("monitor.common.kline");
  const volumeLabel = t("monitor.common.volume");
  const candles = data?.candles || [];
  const band = data?.price_band || [];
  const dates = candles.length ? candles.map((c) => c.date) : band.map((b) => b.date);
  const vols = (data?.volume_bars || []).map((v) => v.volume);
  const markLines = effectiveRefs.map((r) => ({
    yAxis: r.value,
    name: r.label,
    lineStyle: { color: r.color || cCyan, type: "dashed" as const, width: 1.4 },
    label: {
      show: true,
      formatter: `${r.label}: ${fmtIsk(r.value, 2)}`,
      color: r.color || cCyan,
      position: "insideEndTop" as const,
    },
  }));

  const mainSeries: echarts.SeriesOption[] =
    chartType === "candle"
      ? [
          {
            name: klineLabel,
            type: "candlestick",
            data: candles.map((c) => [c.open, c.close, c.low, c.high]),
            itemStyle: {
              color: cGreen,
              color0: cRed,
              borderColor: cGreen,
              borderColor0: cRed,
            },
            markLine: markLines.length ? { symbol: "none", silent: true, data: markLines } : undefined,
          },
          {
            name: "MA5",
            type: "line",
            data: candles.map((c) => c.ma5),
            showSymbol: false,
            smooth: true,
            lineStyle: { width: 1.2, color: cYellow },
          },
          {
            name: "MA20",
            type: "line",
            data: candles.map((c) => c.ma20),
            showSymbol: false,
            smooth: true,
            lineStyle: { width: 1.2, color: cPurple },
          },
        ]
      : [
          {
            name: t("monitor.pulse.seriesLowestPrice"),
            type: "line",
            stack: "band",
            data: band.map((b) => b.low),
            showSymbol: false,
            lineStyle: { opacity: 0 },
            areaStyle: { opacity: 0 },
          },
          {
            name: t("monitor.pulse.seriesPriceBand"),
            type: "line",
            stack: "band",
            data: band.map((b) => Math.max(0, b.high - b.low)),
            showSymbol: false,
            lineStyle: { opacity: 0 },
            areaStyle: { color: cCyan, opacity: 0.16 },
          },
          {
            name: t("monitor.pulse.seriesAveragePrice"),
            type: "line",
            data: band.map((b) => b.average),
            showSymbol: false,
            smooth: true,
            lineStyle: { width: 2, color: cPrimary },
            itemStyle: { color: cPrimary },
            markLine: markLines.length ? { symbol: "none", silent: true, data: markLines } : undefined,
          },
        ];

  mainSeries.push({
    name: volumeLabel,
    type: "bar",
    xAxisIndex: 1,
    yAxisIndex: 1,
    data: vols,
    itemStyle: { color: cSecondary, opacity: 0.42 },
  });

  const bandTooltipFormatter = (params: unknown): string => {
    const items = Array.isArray(params) ? (params as Array<Record<string, unknown>>) : [];
    if (!items.length) return "";
    const dateLabel = escapeHtml(items[0]?.axisValue ?? "");
    const idx = typeof items[0]?.dataIndex === "number" ? items[0].dataIndex : -1;
    const b = idx >= 0 && idx < band.length ? band[idx] : null;
    const v = idx >= 0 && idx < vols.length ? vols[idx] : null;
    const lines = [`<div style="font-weight:600;margin-bottom:4px">${dateLabel}</div>`];
    const row = (color: string, label: string, val: string) =>
      `<div style="display:flex;justify-content:space-between;gap:14px;font-variant-numeric:tabular-nums"><span><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${escapeHtml(color)};margin-right:6px"></span>${escapeHtml(label)}</span><span style="font-weight:600">${escapeHtml(val)}</span></div>`;
    if (b) {
      lines.push(row(cCyan, t("monitor.pulse.tooltipHigh"), `${fmtIsk(b.high, 2)} ISK`));
      lines.push(row(cPrimary, t("monitor.pulse.seriesAveragePrice"), `${fmtIsk(b.average, 2)} ISK`));
      lines.push(row(cGreen, t("monitor.pulse.seriesLowestPrice"), `${fmtIsk(b.low, 2)} ISK`));
      lines.push(row(cSecondary, t("monitor.pulse.tooltipRange"), `${fmtIsk(Math.max(0, b.high - b.low), 2)} ISK`));
    }
    if (v !== null && v !== undefined && Number.isFinite(v)) {
      lines.push(row(cSecondary, volumeLabel, String(Math.round(v).toLocaleString())));
    }
    return lines.join("");
  };

  return {
    animation: false,
    legend: {
      top: 2,
      left: 8,
      textStyle: { fontSize: 10 },
      data:
        chartType === "candle"
          ? [klineLabel, "MA5", "MA20"]
          : [t("monitor.pulse.seriesAveragePrice")],
    },
    tooltip:
      chartType === "band"
        ? { trigger: "axis", axisPointer: { type: "cross" }, formatter: bandTooltipFormatter }
        : { trigger: "axis", axisPointer: { type: "cross" } },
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
}
