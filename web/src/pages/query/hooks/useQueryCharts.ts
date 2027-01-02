/** 生成查询页资产折线图与 90 日历史行情图的 ECharts 配置。 */

import { useMemo } from "react";
import { useTranslation } from "react-i18next";
import type { EChartsOption } from "echarts";
import { readThemeCssVar } from "../../../lib/themeColor";
import { formatAxisMoney, tokenToHex } from "../format";
import type { DashboardResp, ItemDetailResp } from "../types";

export function useQueryCharts(
  dashboard: DashboardResp | null,
  hiddenSeries: Record<string, boolean>,
  detail: ItemDetailResp | null
) {
  const { t } = useTranslation();
  const assetChartOption = useMemo<EChartsOption>(() => {
    const rows = dashboard?.asset_history ?? [];
    const dates = rows.map((r) => String(r.date ?? r.snap_date ?? ""));
    const meta = dashboard?.asset_series_meta?.length
      ? dashboard.asset_series_meta
      : [
          { key: "total", label: t("query.charts.total"), color_token: "PRIMARY" },
          { key: "orders", label: t("query.charts.orders"), color_token: "ACCENT_GREEN" },
          { key: "inventory", label: t("query.charts.inventory"), color_token: "ACCENT_CYAN" },
          { key: "line_value", label: t("query.charts.lineValue"), color_token: "ACCENT_PURPLE" },
          { key: "wallet", label: t("query.charts.wallet"), color_token: "ACCENT_YELLOW" },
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
  }, [dashboard, hiddenSeries, t]);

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
          name: t("query.charts.avgPrice"),
          type: "line" as const,
          data: rows.map((r) => r.average),
          smooth: true,
          showSymbol: false,
          lineStyle: { color: readThemeCssVar("--primary", "#ff6b2b"), width: 2 },
          xAxisIndex: 0,
          yAxisIndex: 0,
        },
        {
          name: t("query.charts.volume"),
          type: "bar" as const,
          data: rows.map((r) => r.volume),
          itemStyle: { color: readThemeCssVar("--accent-cyan", "#22d3ee"), opacity: 0.45 },
          xAxisIndex: 1,
          yAxisIndex: 1,
        },
      ],
    };
  }, [detail, t]);

  return { assetChartOption, historyChartOption };
}
