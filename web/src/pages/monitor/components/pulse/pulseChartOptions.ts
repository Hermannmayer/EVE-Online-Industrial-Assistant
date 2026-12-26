/** 市场脉搏趋势、K 线与单品详情图表的 ECharts option 构建函数。 */

import type * as echarts from "echarts";
import type { TFunction } from "i18next";
import { fmtIsk } from "../../../../lib/api";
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

  const series: echarts.SeriesOption[] = [];
  if (showScissors && (prod.length > 0 || cost.length > 0)) {
    series.push(
      {
        name: t("monitor.pulse.seriesProductIndex"),
        type: "line",
        showSymbol: false,
        smooth: true,
        data: prod,
        lineStyle: { width: 2, color: "#ff6b2b" },
        itemStyle: { color: "#ff6b2b" },
      },
      {
        name: t("monitor.pulse.seriesMaterialCostIndex"),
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
      name: t("monitor.pulse.seriesDailyChangePct"),
      type: "bar",
      data: dailyChg.map((v) => ({
        value: v ?? 0,
        itemStyle: { color: (v ?? 0) >= 0 ? "#34d399" : "#ff4d5a" },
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
}

/** 构建单品 K 线与成交量图表的 option。 */
export function buildPulseKlineOption(
  klinePayload: ItemDetailPayload | null,
  showMa5: boolean,
  showMa10: boolean,
  showMa20: boolean,
  t: TFunction
): echarts.EChartsOption {
  const klineLabel = t("monitor.common.kline");
  const volumeLabel = t("monitor.common.volume");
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
      name: klineLabel,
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
  const klineLabel = t("monitor.common.kline");
  const volumeLabel = t("monitor.common.volume");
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
            name: klineLabel,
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
            areaStyle: { color: "rgba(34, 211, 238, 0.16)" },
          },
          {
            name: t("monitor.pulse.seriesAveragePrice"),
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
    name: volumeLabel,
    type: "bar",
    xAxisIndex: 1,
    yAxisIndex: 1,
    data: vols,
    itemStyle: { color: "rgba(139,149,167,0.42)" },
  });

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
}
