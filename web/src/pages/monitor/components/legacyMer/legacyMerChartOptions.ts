/** 经典 MER 面板的 ECharts 归一化指数曲线配置构建。 */

import type * as echarts from "echarts";
import type { MerSeries } from "../../types/legacyMer";

interface LegacyMerChartOptionParams {
  seriesList: MerSeries[];
  activeSeries: MerSeries | null;
  selectedKey: string;
  showMa7: boolean;
  allDates: string[];
}

export function buildLegacyMerChartOption({
  seriesList,
  activeSeries,
  selectedKey,
  showMa7,
  allDates,
}: LegacyMerChartOptionParams): echarts.EChartsOption {
  const lineSeries: echarts.SeriesOption[] = seriesList.map((s) => {
    const isActive = s.key.toLowerCase() === (activeSeries?.key ?? selectedKey).toLowerCase();
    return {
      name: s.label,
      type: "line",
      data: s.points.map((p) => p.value),
      smooth: false,
      showSymbol: false,
      lineStyle: {
        color: s.color,
        width: isActive ? 2.4 : 1.3,
        opacity: isActive ? 1 : 0.55,
      },
      emphasis: { focus: "series" },
      z: isActive ? 10 : 2,
    };
  });

  if (showMa7 && activeSeries?.points?.some((p) => p.ma7 !== null && p.ma7 !== undefined)) {
    lineSeries.push({
      name: `${activeSeries.label} MA7`,
      type: "line",
      data: activeSeries.points.map((p) => p.ma7 ?? null),
      smooth: true,
      showSymbol: false,
      lineStyle: {
        color: "#f5b82e",
        width: 1.6,
        type: "dashed",
      },
      z: 12,
    });
  }

  return {
    tooltip: {
      trigger: "axis",
    },
    legend: {
      top: 0,
      left: 10,
      textStyle: { fontSize: 10 },
    },
    dataZoom: [
      { type: "inside" },
      { type: "slider", bottom: 2, height: 14 },
    ],
    grid: { left: 56, right: 20, top: 32, bottom: 26 },
    xAxis: { type: "category", data: allDates },
    yAxis: {
      type: "value",
      scale: true,
      axisLabel: { formatter: (v: number) => v.toFixed(1) },
    },
    series: lineSeries,
  };
}
