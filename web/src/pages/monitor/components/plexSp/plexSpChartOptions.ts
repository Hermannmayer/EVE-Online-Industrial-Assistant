/** PLEX 与 SP 图表的纯函数 option 构建器。 */

import type * as echarts from "echarts";
import type { TFunction } from "i18next";
import { fmtIsk } from "../../../../lib/api";
import { readThemeCssVar } from "../../../../lib/themeColor";
import type { PlexCandle, PlexResponse, PlexSpBrainMode, PricePercentiles } from "../../types/plexSp";
import { fmtSignedIsk } from "./plexSpFormat";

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

interface ItemKlineChartOptions {
  candles: PlexCandle[];
  fallbackSeries?: Array<number | null>;
  fallbackDates?: string[];
  currentPrice?: number | null;
  percentiles?: PricePercentiles;
  klineLabel: string;
  avgLabel: string;
  t: TFunction;
}

function buildItemKlineChartOption({
  candles,
  fallbackSeries = [],
  fallbackDates = [],
  currentPrice,
  percentiles,
  klineLabel,
  avgLabel,
  t,
}: ItemKlineChartOptions): echarts.EChartsOption {
  const dates = candles.length ? candles.map((c) => c.date) : fallbackDates;
  const closes = candles.length
    ? candles.map((c) => Number(c.close || 0))
    : fallbackSeries.map((v) => Number(v || 0));
  const ma5 = candles.length && candles[0]?.ma5 !== undefined ? candles.map((c) => c.ma5 ?? null) : computeMa(closes, 5);
  const ma10 = candles.length && candles[0]?.ma10 !== undefined ? candles.map((c) => c.ma10 ?? null) : computeMa(closes, 10);
  const ma20 = candles.length && candles[0]?.ma20 !== undefined ? candles.map((c) => c.ma20 ?? null) : computeMa(closes, 20);
  const volumes = candles.map((c) => Number(c.volume || 0));

  const cPrimary = readThemeCssVar("--primary", "#ff6b2b");
  const cCyan = readThemeCssVar("--accent-cyan", "#22d3ee");
  const cGreen = readThemeCssVar("--accent-green", "#34d399");
  const cRed = readThemeCssVar("--accent-red", "#ff4d5a");
  const cYellow = readThemeCssVar("--accent-yellow", "#f5b82e");
  const cPurple = readThemeCssVar("--accent-purple", "#a78bfa");

  const refPrices: Array<{ name: string; yAxis: number; lineStyle: { color: string; type: "dashed" | "dotted"; width: number } }> = [];
  const low365 = percentiles?.low_365d;
  const high365 = percentiles?.high_365d;
  if (low365 && low365 > 0) {
    refPrices.push({
      name: t("monitor.plex.chartYearLow", { price: fmtIsk(low365, 2) }),
      yAxis: low365,
      lineStyle: { color: cGreen, type: "dashed", width: 1 },
    });
  }
  if (high365 && high365 > 0) {
    refPrices.push({
      name: t("monitor.plex.chartYearHigh", { price: fmtIsk(high365, 2) }),
      yAxis: high365,
      lineStyle: { color: cRed, type: "dashed", width: 1 },
    });
  }
  if (currentPrice && currentPrice > 0) {
    const p90 = percentiles?.pct_90d;
    const p365 = percentiles?.pct_365d;
    const labelParts = [`${t("monitor.common.priceNow")} ${fmtIsk(currentPrice, 2)}`];
    if (p90 !== null && p90 !== undefined) labelParts.push(`90d:${p90.toFixed(0)}%`);
    if (p365 !== null && p365 !== undefined) labelParts.push(t("monitor.plex.chartYearPct", { pct: p365.toFixed(0) }));
    refPrices.push({
      name: labelParts.join(" · "),
      yAxis: currentPrice,
      lineStyle: { color: cPrimary, type: "dotted", width: 1.5 },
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
          name: avgLabel,
          type: "line",
          data: fallbackSeries,
          smooth: true,
          showSymbol: false,
          lineStyle: { color: cPrimary, width: 2 },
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
        name: klineLabel,
        type: "candlestick",
        data: candles.map((c) => [c.open, c.close, c.low, c.high]),
        itemStyle: {
          color: cGreen,
          color0: cRed,
          borderColor: cGreen,
          borderColor0: cRed,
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
        lineStyle: { width: 1.2, color: cYellow },
        xAxisIndex: 0,
        yAxisIndex: 0,
      },
      {
        name: "MA10",
        type: "line",
        data: ma10,
        smooth: true,
        showSymbol: false,
        lineStyle: { width: 1.2, color: cCyan },
        xAxisIndex: 0,
        yAxisIndex: 0,
      },
      {
        name: "MA20",
        type: "line",
        data: ma20,
        smooth: true,
        showSymbol: false,
        lineStyle: { width: 1.2, color: cPurple },
        xAxisIndex: 0,
        yAxisIndex: 0,
      },
      {
        name: t("monitor.common.volume"),
        type: "bar",
        data: volumes,
        itemStyle: { color: cPrimary, opacity: 0.42 },
        xAxisIndex: 1,
        yAxisIndex: 1,
      },
    ],
  };
}

export function buildPlexChartOption(data: PlexResponse | null, t: TFunction): echarts.EChartsOption {
  return buildItemKlineChartOption({
    candles: data?.plex_candles ?? [],
    fallbackSeries: data?.plex_series ?? [],
    fallbackDates: data?.dates ?? [],
    currentPrice: data?.plex_price,
    percentiles: data?.percentiles,
    klineLabel: t("monitor.plex.plexDailyKline"),
    avgLabel: t("monitor.plex.plexAvg"),
    t,
  });
}

export function buildExtractorChartOption(data: PlexResponse | null, t: TFunction): echarts.EChartsOption {
  return buildItemKlineChartOption({
    candles: data?.extractor_candles ?? [],
    fallbackDates: data?.dates ?? [],
    currentPrice: data?.extractor_price,
    percentiles: data?.extractor_percentiles,
    klineLabel: t("monitor.plex.extractorDailyKline"),
    avgLabel: t("monitor.plex.extractorAvg"),
    t,
  });
}

export function buildInjectorChartOption(data: PlexResponse | null, t: TFunction): echarts.EChartsOption {
  return buildItemKlineChartOption({
    candles: data?.injector_candles ?? [],
    fallbackDates: data?.dates ?? [],
    currentPrice: data?.injector_price,
    percentiles: data?.injector_percentiles,
    klineLabel: t("monitor.plex.injectorDailyKline"),
    avgLabel: t("monitor.plex.injectorAvg"),
    t,
  });
}

export function buildBrainChartOption(
  data: PlexResponse | null,
  brainMode: PlexSpBrainMode,
  selectedAccounts: number[],
  t: TFunction
): echarts.EChartsOption {
  const dates = data?.dates ?? [];
  const cPrimary = readThemeCssVar("--primary", "#ff6b2b");
  const cCyan = readThemeCssVar("--accent-cyan", "#22d3ee");
  const cGreen = readThemeCssVar("--accent-green", "#34d399");
  const cYellow = readThemeCssVar("--accent-yellow", "#f5b82e");
  const cSecondary = readThemeCssVar("--text-secondary", "#8b95a7");
  const palette: Record<number, string> = {
    1: cCyan,
    3: cGreen,
    5: cYellow,
    10: cPrimary,
  };

  const series: echarts.SeriesOption[] = [];
  if (brainMode === "tube") {
    series.push({
      name: t("monitor.plex.singleTubeNetAfterTax"),
      type: "line",
      data: data?.brain_tube_series ?? [],
      smooth: true,
      showSymbol: false,
      lineStyle: { color: cGreen, width: 2 },
      areaStyle: { color: cGreen, opacity: 0.12 },
      markLine: {
        symbol: "none",
        silent: true,
        data: [{ yAxis: 0, lineStyle: { color: cSecondary, type: "dashed", width: 1 } }],
      },
    });
  } else {
    const curves = data?.account_curves ?? {};
    for (const n of selectedAccounts) {
      const entry = curves[String(n)];
      if (!entry) continue;
      const arr = brainMode === "monthly_gross" ? entry.monthly_gross : entry.monthly_net;
      series.push({
        name: t(
          brainMode === "monthly_gross" ? "monitor.plex.accountMonthlyGross" : "monitor.plex.accountMonthlyNet",
          { n }
        ),
        type: "line",
        data: arr,
        smooth: true,
        showSymbol: false,
        lineStyle: { color: palette[n] ?? cPrimary, width: n === 1 ? 1.8 : 2 },
        markLine:
          n === selectedAccounts[0]
            ? {
                symbol: "none",
                silent: true,
                data: [{ yAxis: 0, lineStyle: { color: cSecondary, type: "dashed", width: 1 } }],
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
}
