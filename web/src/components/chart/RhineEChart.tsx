/**
 * 基于 ECharts 5 的通用莱茵行情图组件与 RhineChartStage 图表舞台容器：
 * 动态读取计算后 CSS 变量随主题/强调色实时更新；支持 Shift+拖拽框选/brushEnd 回调与单击钉住十字准星。
 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import * as echarts from "echarts/core";
import type { EChartsOption } from "echarts";
import { BarChart, CandlestickChart, LineChart, PieChart, ScatterChart } from "echarts/charts";
import {
  AxisPointerComponent,
  BrushComponent,
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  MarkPointComponent,
  TitleComponent,
  ToolboxComponent,
  TooltipComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { useTranslation } from "react-i18next";
import { useShellStore } from "../../stores/useShellStore";

echarts.use([
  BarChart,
  CandlestickChart,
  LineChart,
  PieChart,
  ScatterChart,
  AxisPointerComponent,
  BrushComponent,
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  MarkPointComponent,
  TitleComponent,
  ToolboxComponent,
  TooltipComponent,
  CanvasRenderer,
]);

export interface ChartRangeSelection {
  fromIdx: number;
  toIdx: number;
  fromLabel: string;
  toLabel: string;
}

interface RhineEChartProps {
  option: EChartsOption;
  height?: number | string;
  className?: string;
  onPointClick?: (params: unknown) => void;
  onRangeSelect?: (range: ChartRangeSelection) => void;
}

function readCssVar(name: string, fallback: string): string {
  if (typeof window === "undefined") return fallback;
  const val = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return val || fallback;
}

function extractXLabels(option: EChartsOption): string[] {
  const xAxis = Array.isArray(option.xAxis) ? option.xAxis[0] : option.xAxis;
  if (!xAxis || typeof xAxis !== "object") return [];
  const data = (xAxis as { data?: unknown[] }).data;
  if (!Array.isArray(data)) return [];
  return data.map((v) => (v === null || v === undefined ? "" : String(v)));
}

function mergeAxis(
  axis: EChartsOption["xAxis"] | EChartsOption["yAxis"],
  defaults: Record<string, unknown>
) {
  if (!axis) return undefined;
  const mergeOne = (one: unknown) => {
    if (!one || typeof one !== "object") return one;
    const obj = one as Record<string, unknown>;
    const merged: Record<string, unknown> = { ...defaults, ...obj };
    for (const key of ["axisLine", "axisLabel", "splitLine"] as const) {
      if (defaults[key] && obj[key] && typeof obj[key] === "object") {
        const dSub = defaults[key] as Record<string, unknown>;
        const oSub = obj[key] as Record<string, unknown>;
        const subMerged: Record<string, unknown> = { ...dSub, ...oSub };
        if (dSub.lineStyle && oSub.lineStyle && typeof oSub.lineStyle === "object") {
          subMerged.lineStyle = {
            ...(dSub.lineStyle as Record<string, unknown>),
            ...(oSub.lineStyle as Record<string, unknown>),
          };
        }
        merged[key] = subMerged;
      }
    }
    return merged;
  };
  return Array.isArray(axis) ? axis.map(mergeOne) : mergeOne(axis);
}

export const RhineEChart: React.FC<RhineEChartProps> = ({
  option,
  height = 280,
  className = "",
  onPointClick,
  onRangeSelect,
}) => {
  const hostRef = useRef<HTMLDivElement>(null);
  const chartDivRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const optionRef = useRef(option);
  optionRef.current = option;

  const themeId = useShellStore((s) => s.themeId);
  const accentId = useShellStore((s) => s.rhine.accent);
  const fontSize = useShellStore((s) => s.fontSize);
  const { t } = useTranslation();

  const [pinnedIdx, setPinnedIdx] = useState<number | null>(null);
  const [pinnedX, setPinnedX] = useState<number | null>(null);
  const [dragBox, setDragBox] = useState<{ left: number; width: number } | null>(null);
  const dragStartRef = useRef<{ x: number; idx: number } | null>(null);
  const dragCleanupRef = useRef<(() => void) | null>(null);
  const pinnedIdxRef = useRef<number | null>(null);
  pinnedIdxRef.current = pinnedIdx;

  useEffect(() => {
    return () => {
      dragCleanupRef.current?.();
      dragCleanupRef.current = null;
    };
  }, []);

  const resolveIndexAtPx = useCallback((px: number, py: number): number | null => {
    const chart = chartRef.current;
    if (!chart) return null;
    const labels = extractXLabels(optionRef.current);
    if (labels.length === 0) return null;
    try {
      const pt = chart.convertFromPixel({ seriesIndex: 0 }, [px, py]);
      if (Array.isArray(pt) && Number.isFinite(pt[0])) {
        return Math.min(labels.length - 1, Math.max(0, Math.round(pt[0])));
      }
    } catch {
      return null;
    }
    return null;
  }, []);

  const updatePinPosition = useCallback((idx: number | null) => {
    const chart = chartRef.current;
    if (!chart || idx === null) {
      setPinnedX(null);
      return;
    }
    try {
      const pt = chart.convertToPixel({ seriesIndex: 0 }, [idx, 0]);
      if (Array.isArray(pt) && Number.isFinite(pt[0])) {
        setPinnedX(pt[0]);
        return;
      }
    } catch {
      // ignore charts without cartesian grid
    }
    setPinnedX(null);
  }, []);

  const prevSeriesSigRef = useRef<string>("");

  useEffect(() => {
    if (!chartDivRef.current) return;
    const chart = echarts.init(chartDivRef.current, undefined, { renderer: "canvas" });
    chartRef.current = chart;
    let rafId: number | null = null;
    const ro = new ResizeObserver(() => {
      if (rafId !== null) return;
      rafId = window.requestAnimationFrame(() => {
        rafId = null;
        chart.resize();
        if (pinnedIdxRef.current !== null) updatePinPosition(pinnedIdxRef.current);
      });
    });
    ro.observe(chartDivRef.current);
    return () => {
      if (rafId !== null) window.cancelAnimationFrame(rafId);
      ro.disconnect();
      chart.dispose();
      chartRef.current = null;
    };
  }, [updatePinPosition]);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;

    const primary = readCssVar("--primary", "#ff6b2b");
    const textPrimary = readCssVar("--text-primary", "#e8ecf2");
    const textSecondary = readCssVar("--text-secondary", "#8b95a7");
    const border = readCssVar("--border", "#2a3242");
    const bgSurface = readCssVar("--bg-surface", "#141820");
    const accentCyan = readCssVar("--accent-cyan", "#22d3ee");
    const accentGreen = readCssVar("--accent-green", "#34d399");
    const accentYellow = readCssVar("--accent-yellow", "#f5b82e");
    const accentPurple = readCssVar("--accent-purple", "#a78bfa");
    const accentRed = readCssVar("--accent-red", "#ff4d5a");
    const scale = fontSize > 0 ? fontSize / 13 : 1;
    const splitLineColor =
      themeId === "rhine-lab-light" ? "rgba(180,174,160,0.45)" : "rgba(42,50,66,0.65)";

    const defaultTooltip: Record<string, unknown> = {
      trigger: "axis",
      backgroundColor: bgSurface,
      borderColor: border,
      textStyle: { color: textPrimary, fontSize: Math.round(11 * scale) },
      axisPointer: {
        lineStyle: { color: textSecondary, width: 1, type: "dashed" },
        crossStyle: { color: textSecondary },
      },
    };
    const mergedTooltip =
      option.tooltip && typeof option.tooltip === "object" && !Array.isArray(option.tooltip)
        ? { ...defaultTooltip, ...option.tooltip }
        : option.tooltip ?? defaultTooltip;

    const baseOpt: EChartsOption = {
      backgroundColor: "transparent",
      color: [primary, accentCyan, accentGreen, accentYellow, accentPurple, accentRed],
      textStyle: {
        fontFamily: '"Microsoft YaHei UI", "Segoe UI", sans-serif',
        color: textSecondary,
        fontSize: Math.round(11 * scale),
      },
      ...option,
      tooltip: mergedTooltip as EChartsOption["tooltip"],
      xAxis: mergeAxis(option.xAxis, {
        axisLine: { lineStyle: { color: border } },
        axisLabel: { color: textSecondary, fontSize: Math.round(10 * scale) },
      }) as EChartsOption["xAxis"],
      yAxis: mergeAxis(option.yAxis, {
        splitLine: { lineStyle: { color: splitLineColor, type: "dashed" } },
        axisLabel: { color: textSecondary, fontSize: Math.round(10 * scale) },
      }) as EChartsOption["yAxis"],
    };
    const rawSeries = Array.isArray(option.series)
      ? option.series
      : option.series
      ? [option.series]
      : [];
    const seriesSig = rawSeries
      .map((s) => (s && typeof s === "object" ? String((s as { type?: string }).type || "") : ""))
      .join(",");
    const needsFullMerge = prevSeriesSigRef.current !== "" && prevSeriesSigRef.current !== seriesSig;
    prevSeriesSigRef.current = seriesSig;
    if (needsFullMerge) {
      chart.setOption(baseOpt, true);
    } else {
      chart.setOption(baseOpt, { notMerge: false, lazyUpdate: true });
    }
    if (pinnedIdxRef.current !== null) updatePinPosition(pinnedIdxRef.current);
  }, [option, themeId, accentId, fontSize, updatePinPosition]);

  const onPointClickRef = useRef(onPointClick);
  const onRangeSelectRef = useRef(onRangeSelect);
  useEffect(() => {
    onPointClickRef.current = onPointClick;
  }, [onPointClick]);
  useEffect(() => {
    onRangeSelectRef.current = onRangeSelect;
  }, [onRangeSelect]);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    chart.off("click");
    chart.on("click", (params: unknown) => {
      const p = params as { dataIndex?: number };
      if (typeof p?.dataIndex === "number") {
        const next = pinnedIdxRef.current === p.dataIndex ? null : p.dataIndex;
        setPinnedIdx(next);
        updatePinPosition(next);
      }
      onPointClickRef.current?.(params);
    });
  }, [updatePinPosition]);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    chart.off("brushEnd");
    chart.on("brushEnd", (params: unknown) => {
      if (!onRangeSelectRef.current) return;
      const p = params as { areas?: Array<{ coordRange?: [number, number] }> };
      const range = p?.areas?.[0]?.coordRange;
      if (!Array.isArray(range) || range.length < 2) return;
      const labels = extractXLabels(optionRef.current);
      if (labels.length === 0) return;
      const fromIdx = Math.min(labels.length - 1, Math.max(0, Math.round(Math.min(range[0], range[1]))));
      const toIdx = Math.min(labels.length - 1, Math.max(0, Math.round(Math.max(range[0], range[1]))));
      onRangeSelectRef.current({
        fromIdx,
        toIdx,
        fromLabel: labels[fromIdx] ?? String(fromIdx),
        toLabel: labels[toIdx] ?? String(toIdx),
      });
    });
  }, []);

  useEffect(() => {
    if (pinnedIdx === null) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setPinnedIdx(null);
        setPinnedX(null);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [pinnedIdx]);

  const handleMouseDown = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!onRangeSelect || !e.shiftKey || e.button !== 0 || !hostRef.current) return;
    const rect = hostRef.current.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;
    const idx = resolveIndexAtPx(x, y);
    if (idx === null) return;
    e.preventDefault();
    dragCleanupRef.current?.();
    dragStartRef.current = { x, idx };
    setDragBox({ left: x, width: 0 });

    const onMove = (ev: MouseEvent) => {
      if (!dragStartRef.current || !hostRef.current) return;
      const curX = Math.max(0, Math.min(rect.width, ev.clientX - rect.left));
      setDragBox({
        left: Math.min(dragStartRef.current.x, curX),
        width: Math.abs(curX - dragStartRef.current.x),
      });
    };

    const cleanup = () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
      dragCleanupRef.current = null;
    };

    const onUp = (ev: MouseEvent) => {
      cleanup();
      const start = dragStartRef.current;
      dragStartRef.current = null;
      setDragBox(null);
      if (!start) return;
      const curX = Math.max(0, Math.min(rect.width, ev.clientX - rect.left));
      const curY = ev.clientY - rect.top;
      const endIdx = resolveIndexAtPx(curX, curY);
      if (endIdx === null) return;
      const labels = extractXLabels(optionRef.current);
      const fromIdx = Math.min(start.idx, endIdx);
      const toIdx = Math.max(start.idx, endIdx);
      if (fromIdx === toIdx && Math.abs(curX - start.x) < 6) return;
      onRangeSelect({
        fromIdx,
        toIdx,
        fromLabel: labels[fromIdx] ?? String(fromIdx),
        toLabel: labels[toIdx] ?? String(toIdx),
      });
    };

    dragCleanupRef.current = cleanup;
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  const pinnedLabels = extractXLabels(option);
  const pinnedLabel = pinnedIdx !== null ? pinnedLabels[pinnedIdx] ?? "" : "";

  return (
    <div
      ref={hostRef}
      style={{ width: "100%", height }}
      className={`relative select-none ${className}`}
      onMouseDown={handleMouseDown}
      onDoubleClick={() => {
        if (pinnedIdx !== null) {
          setPinnedIdx(null);
          setPinnedX(null);
        }
      }}
    >
      <div ref={chartDivRef} className="w-full h-full" />

      {dragBox && (
        <div
          className="pointer-events-none absolute top-0 bottom-0 border-x"
          style={{
            left: dragBox.left,
            width: Math.max(1, dragBox.width),
            backgroundColor: "color-mix(in srgb, var(--primary) 16%, transparent)",
            borderColor: "var(--primary)",
          }}
        />
      )}

      {pinnedIdx !== null && pinnedX !== null && (
        <>
          <div
            className="pointer-events-none absolute top-0 bottom-0 w-[2px]"
            style={{ left: pinnedX, backgroundColor: "var(--primary)" }}
          />
          <div
            className="pointer-events-none absolute top-1 px-1.5 py-0.5 rounded-[2px] border border-[var(--primary)] bg-[var(--bg-elevated)]/95 text-[var(--primary)] whitespace-nowrap"
            style={{
              left: Math.max(4, Math.min(pinnedX + 6, Math.max(4, (hostRef.current?.clientWidth || 320) - 140))),
              fontSize: "var(--fs-xs)",
            }}
          >
            {pinnedLabel ? t("chart.pinnedWith", { label: pinnedLabel }) : t("chart.pinned")}
          </div>
        </>
      )}
    </div>
  );
};

export interface RhineChartStageProps {
  title?: string;
  note?: string;
  initialHeight?: number;
  minHeight?: number;
  maxHeight?: number;
  resizable?: boolean;
  persistKey?: string;
  expanded?: boolean;
  onExpandedChange?: (expanded: boolean) => void;
  onHeightChange?: (height: number) => void;
  extra?: React.ReactNode;
  className?: string;
  children: React.ReactNode | ((ctx: { height: number; expanded: boolean }) => React.ReactNode);
}

export const RhineChartStage: React.FC<RhineChartStageProps> = ({
  title = "",
  note = "",
  initialHeight = 320,
  minHeight = 200,
  maxHeight = 1200,
  resizable = true,
  persistKey,
  expanded: controlledExpanded,
  onExpandedChange,
  onHeightChange,
  extra,
  className = "",
  children,
}) => {
  const getUiLayout = useShellStore((s) => s.getUiLayout);
  const setUiLayout = useShellStore((s) => s.setUiLayout);
  const { t } = useTranslation();

  const [internalExpanded, setInternalExpanded] = useState(false);
  const expanded = controlledExpanded !== undefined ? controlledExpanded : internalExpanded;

  const clampH = useCallback(
    (h: number) => Math.max(minHeight, Math.min(maxHeight, Math.round(h))),
    [minHeight, maxHeight]
  );

  const [height, setHeight] = useState<number>(() => {
    if (!persistKey) return clampH(initialHeight);
    try {
      const local = Number(localStorage.getItem(`rhine_chart_h_${persistKey}`));
      if (Number.isFinite(local) && local >= minHeight && local <= maxHeight) {
        return Math.round(local);
      }
    } catch {
      // ignore storage errors
    }
    const saved = getUiLayout<number | null>(`chart.${persistKey}.height`, null);
    if (typeof saved === "number" && Number.isFinite(saved)) return clampH(saved);
    return clampH(initialHeight);
  });

  const persistedHeight = useShellStore((s) =>
    persistKey ? s.uiLayout[`chart.${persistKey}.height`] : undefined
  );
  const draggingRef = useRef(false);
  const stageDragCleanupRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    return () => {
      stageDragCleanupRef.current?.();
      stageDragCleanupRef.current = null;
    };
  }, []);

  useEffect(() => {
    if (!persistKey || draggingRef.current) return;
    if (typeof persistedHeight === "number" && Number.isFinite(persistedHeight)) {
      const next = clampH(persistedHeight);
      setHeight(next);
      try {
        localStorage.setItem(`rhine_chart_h_${persistKey}`, String(next));
      } catch {
        // ignore storage errors
      }
    }
  }, [persistKey, persistedHeight, clampH]);

  const toggleExpanded = () => {
    const next = !expanded;
    if (onExpandedChange) onExpandedChange(next);
    else setInternalExpanded(next);
  };

  const onDragStart = (e: React.MouseEvent<HTMLDivElement>) => {
    if (e.button !== 0 || !resizable) return;
    e.preventDefault();
    stageDragCleanupRef.current?.();
    draggingRef.current = true;
    const baseHeight = height;
    const startY = e.clientY;
    let latest = baseHeight;

    const onMove = (ev: MouseEvent) => {
      latest = clampH(baseHeight + (ev.clientY - startY));
      setHeight(latest);
    };

    const cleanup = () => {
      draggingRef.current = false;
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
      stageDragCleanupRef.current = null;
    };

    const onUp = () => {
      cleanup();
      if (persistKey) {
        try {
          localStorage.setItem(`rhine_chart_h_${persistKey}`, String(latest));
        } catch {
          // ignore storage errors
        }
        setUiLayout(`chart.${persistKey}.height`, latest);
      }
      onHeightChange?.(latest);
    };

    stageDragCleanupRef.current = cleanup;
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  const hasHeader = Boolean(title || note || extra);
  const contentHeight = expanded ? Math.max(height, 560) : height;

  return (
    <div
      className={`flex flex-col bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] min-w-0 ${className}`}
      style={{ height: expanded ? "100%" : contentHeight, minHeight: expanded ? Math.max(minHeight, 480) : undefined }}
    >
      {hasHeader && (
        <div
          className="shrink-0 flex items-center gap-2 px-2 py-1 border-b border-[var(--border)]/60"
          style={{ fontSize: "var(--fs-base)" }}
        >
          <span
            className="truncate font-medium text-[var(--text-secondary)] min-w-0 flex-1"
            title={title}
          >
            {title}
          </span>
          {note && (
            <span
              className="truncate text-right text-[var(--text-secondary)] max-w-[45%]"
              style={{ fontSize: "var(--fs-sm)" }}
              title={note}
            >
              {note}
            </span>
          )}
          {extra && <div className="flex items-center gap-1 shrink-0">{extra}</div>}
          <button
            type="button"
            onClick={toggleExpanded}
            className="shrink-0 px-1.5 py-0.5 rounded-[2px] text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:bg-[var(--bg-hover)] cursor-pointer transition-colors"
            style={{ fontSize: "var(--fs-base)" }}
          >
            {expanded ? t("chart.restore") : t("chart.expand")}
          </button>
        </div>
      )}

      <div className="flex-1 min-h-0 min-w-0 overflow-hidden">
        {typeof children === "function"
          ? children({ height: contentHeight, expanded })
          : children}
      </div>

      {resizable && !expanded && (
        <div
          onMouseDown={onDragStart}
          title={t("chart.resizeTitle")}
          className="shrink-0 flex items-center cursor-ns-resize group"
          style={{ height: "calc(8px * var(--font-scale, 1))" }}
        >
          <div className="w-full h-[1px] bg-transparent group-hover:bg-[var(--border)] group-active:bg-[var(--primary)] transition-colors" />
        </div>
      )}
    </div>
  );
};
