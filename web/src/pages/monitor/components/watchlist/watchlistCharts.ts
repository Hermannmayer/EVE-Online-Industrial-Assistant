/** 关注列表面板的 K 线与制造材料 ECharts 配置构建纯函数。 */

import type * as echarts from "echarts";
import type { TFunction } from "i18next";
import { fmtIsk } from "../../../../lib/api";
import type { WatchDetailPayload } from "../../types/watchlist";

export function buildKlineOption(detail: WatchDetailPayload | null, t: TFunction): echarts.EChartsOption {
  const klineLabel = t("monitor.common.kline");
  const volumeLabel = t("monitor.common.volume");
  const candles = detail?.candles || [];
  const dates = candles.map((c) => c.date);
  const ohlc = candles.map((c) => [c.open, c.close, c.low, c.high]);
  const ma5 = candles.map((c) => c.ma5);
  const ma10 = candles.map((c) => c.ma10);
  const ma20 = candles.map((c) => c.ma20);
  const vols = candles.map((c) => ({
    value: c.volume,
    itemStyle: {
      color: c.close >= c.open ? "rgba(52,211,153,0.45)" : "rgba(255,77,90,0.45)",
    },
  }));
  const markLines = (detail?.ref_lines || []).map((r) => ({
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

  return {
    animation: false,
    legend: {
      top: 2,
      left: 8,
      textStyle: { fontSize: 10 },
      data: [klineLabel, "MA5", "MA10", "MA20"],
    },
    tooltip: { trigger: "axis", axisPointer: { type: "cross" } },
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    grid: [
      { left: 62, right: 20, top: 28, height: "58%" },
      { left: 62, right: 20, top: "74%", height: "16%" },
    ],
    xAxis: [
      { type: "category", data: dates, boundaryGap: true, axisLabel: { show: false } },
      { type: "category", gridIndex: 1, data: dates, boundaryGap: true },
    ],
    yAxis: [
      { scale: true, axisLabel: { formatter: (v: number) => fmtIsk(v) } },
      {
        gridIndex: 1,
        splitNumber: 2,
        axisLabel: { formatter: (v: number) => fmtIsk(v) },
      },
    ],
    dataZoom: [
      { type: "inside", xAxisIndex: [0, 1], start: 0, end: 100 },
    ],
    series: [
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
        markLine: markLines.length > 0 ? { symbol: "none", silent: true, data: markLines } : undefined,
      },
      { name: "MA5", type: "line", data: ma5, smooth: true, showSymbol: false, lineStyle: { width: 1.2, color: "#f5b82e" } },
      { name: "MA10", type: "line", data: ma10, smooth: true, showSymbol: false, lineStyle: { width: 1.2, color: "#22d3ee" } },
      { name: "MA20", type: "line", data: ma20, smooth: true, showSymbol: false, lineStyle: { width: 1.2, color: "#a78bfa" } },
      { name: volumeLabel, type: "bar", xAxisIndex: 1, yAxisIndex: 1, data: vols },
    ],
  };
}

export function buildBomOption(detail: WatchDetailPayload | null): echarts.EChartsOption {
  const seriesList = detail?.bom_series || [];
  const dateSet = new Set<string>();
  for (const s of seriesList) {
    for (const pt of s.points) dateSet.add(pt.date);
  }
  const dates = Array.from(dateSet).sort();
  const series: echarts.SeriesOption[] = seriesList.map((s) => {
    const map = new Map(s.points.map((p) => [p.date, p.value]));
    return {
      name: s.label,
      type: "line",
      showSymbol: false,
      smooth: true,
      lineStyle: { width: 1.6, color: s.color },
      itemStyle: { color: s.color },
      data: dates.map((d) => map.get(d) ?? null),
    };
  });
  return {
    animation: false,
    legend: { top: 2, left: 8, type: "scroll", textStyle: { fontSize: 10 } },
    tooltip: { trigger: "axis" },
    grid: { left: 48, right: 20, top: 30, bottom: 26 },
    xAxis: { type: "category", data: dates },
    yAxis: {
      scale: true,
      axisLabel: { formatter: (v: number) => `${v.toFixed(0)}` },
    },
    dataZoom: [{ type: "inside", start: 0, end: 100 }],
    series,
  };
}
