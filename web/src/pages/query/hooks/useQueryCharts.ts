/** 生成查询页资产折线图与 90 日历史行情图的 ECharts 配置。 */

import { useMemo } from "react";
import type { EChartsOption } from "echarts";
import { formatAxisMoney, tokenToHex } from "../format";
import type { DashboardResp, ItemDetailResp } from "../types";

export function useQueryCharts(
  dashboard: DashboardResp | null,
  hiddenSeries: Record<string, boolean>,
  detail: ItemDetailResp | null
) {
  const assetChartOption = useMemo<EChartsOption>(() => {
    const rows = dashboard?.asset_history ?? [];
    const dates = rows.map((r) => String(r.date ?? r.snap_date ?? ""));
    const meta = dashboard?.asset_series_meta?.length
      ? dashboard.asset_series_meta
      : [
          { key: "total", label: "总计资产", color_token: "PRIMARY" },
          { key: "orders", label: "挂单金额", color_token: "ACCENT_GREEN" },
          { key: "inventory", label: "库存材料", color_token: "ACCENT_CYAN" },
          { key: "line_value", label: "产线价值", color_token: "ACCENT_PURPLE" },
          { key: "wallet", label: "钱包余额", color_token: "ACCENT_YELLOW" },
        ];
    const activeSeries = meta.filter((m) => !hiddenSeries[m.key]);
    return {
      tooltip: { trigger: "axis" as const },
      grid: { left: 56, right: 14, top: 12, bottom: 24 },
      xAxis: { type: "category" as const, data: dates, boundaryGap: false },
      yAxis: {
        type: "value" as const,
        scale: true,
        axisLabel: { formatter: (v: number) => formatAxisMoney(v) },
      },
      series: activeSeries.map((m, idx) => ({
        name: m.label,
        type: "line" as const,
        data: rows.map((r) => Number(r[m.key] ?? 0)),
        smooth: true,
        showSymbol: rows.length <= 2,
        z: activeSeries.length - idx,
        lineStyle: { width: m.key === "total" ? 2.2 : 1.7, color: tokenToHex(m.color_token) },
        itemStyle: { color: tokenToHex(m.color_token) },
      })),
    };
  }, [dashboard, hiddenSeries]);

  const historyChartOption = useMemo<EChartsOption>(() => {
    const rows = detail?.history ?? [];
    return {
      tooltip: { trigger: "axis" as const },
      grid: [
        { left: 60, right: 16, top: 16, height: "58%" },
        { left: 60, right: 16, top: "78%", height: "16%" },
      ],
      xAxis: [
        { type: "category" as const, data: rows.map((r) => r.date), gridIndex: 0 },
        { type: "category" as const, data: rows.map((r) => r.date), gridIndex: 1, axisLabel: { show: false } },
      ],
      yAxis: [
        { type: "value" as const, scale: true, gridIndex: 0, axisLabel: { formatter: (v: number) => formatAxisMoney(v) } },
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

  return { assetChartOption, historyChartOption };
}
