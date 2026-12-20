/**
 * 基于 ECharts 5 的通用莱茵行情图组件：支持多折线、K 线、MA 均线、底部成交量、参考线、缩放与自适应尺寸。
 */

import React, { useEffect, useRef } from "react";
import * as echarts from "echarts";
import { useShellStore } from "../../stores/useShellStore";

interface RhineEChartProps {
  option: echarts.EChartsOption;
  height?: number | string;
  className?: string;
  onPointClick?: (params: unknown) => void;
}

export const RhineEChart: React.FC<RhineEChartProps> = ({
  option,
  height = 280,
  className = "",
  onPointClick,
}) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const themeId = useShellStore((s) => s.themeId);

  useEffect(() => {
    if (!containerRef.current) return;
    const chart = echarts.init(containerRef.current, undefined, { renderer: "canvas" });
    chartRef.current = chart;
    const ro = new ResizeObserver(() => chart.resize());
    ro.observe(containerRef.current);
    return () => {
      ro.disconnect();
      chart.dispose();
      chartRef.current = null;
    };
  }, []);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const isLight = themeId === "rhine-lab-light";
    const textColor = isLight ? "#5f6878" : "#8b95a7";
    const splitColor = isLight ? "rgba(212,206,192,0.5)" : "rgba(42,50,66,0.6)";
    const baseOpt: echarts.EChartsOption = {
      backgroundColor: "transparent",
      textStyle: {
        fontFamily: '"Microsoft YaHei UI", "Segoe UI", sans-serif',
        color: textColor,
        fontSize: 11,
      },
      tooltip: {
        trigger: "axis",
        backgroundColor: isLight ? "#fcfbf7" : "#141820",
        borderColor: isLight ? "#d4cec0" : "#2a3242",
        textStyle: { color: isLight ? "#1d222b" : "#e8ecf2", fontSize: 11 },
      },
      ...option,
      xAxis: Array.isArray(option.xAxis)
        ? option.xAxis
        : option.xAxis
        ? {
            axisLine: { lineStyle: { color: splitColor } },
            axisLabel: { color: textColor, fontSize: 10 },
            ...(option.xAxis as object),
          }
        : undefined,
      yAxis: Array.isArray(option.yAxis)
        ? option.yAxis
        : option.yAxis
        ? {
            splitLine: { lineStyle: { color: splitColor, type: "dashed" } },
            axisLabel: { color: textColor, fontSize: 10 },
            ...(option.yAxis as object),
          }
        : undefined,
    };
    chart.setOption(baseOpt, true);
  }, [option, themeId]);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart || !onPointClick) return;
    chart.off("click");
    chart.on("click", onPointClick);
  }, [onPointClick]);

  return <div ref={containerRef} style={{ width: "100%", height }} className={className} />;
};
