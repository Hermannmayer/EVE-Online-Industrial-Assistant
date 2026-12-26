/** 市场脉搏板块走势/单品 K 线图表舞台展示组件。 */

import React from "react";
import type * as echarts from "echarts";
import { fmtIsk } from "../../../../lib/api";
import { RhineButton } from "../../../../components/ui/RhineControls";
import {
  type ChartRangeSelection,
  RhineChartStage,
  RhineEChart,
} from "../../../../components/chart/RhineEChart";
import type { ItemDetailPayload } from "../../types/pulse";
import { PulseChartToolbar } from "./PulseChartToolbar";

export const PulseChartStage: React.FC<{
  chartMode: "trend" | "kline";
  focusItem: { type_id: number; name: string } | null;
  activeChainName: string;
  spreadSummary: string;
  klinePayload: ItemDetailPayload | null;
  selectionRange: ChartRangeSelection | null;
  klineLoading: boolean;
  trendOption: echarts.EChartsOption;
  klineOption: echarts.EChartsOption;
  fullscreen: boolean;
  showScissors: boolean;
  showMa5: boolean;
  showMa10: boolean;
  showMa20: boolean;
  onShowTrend: () => void;
  onShowKline: () => void;
  onBackToTrend: () => void;
  onToggleScissors: () => void;
  onShowMa5Change: (checked: boolean) => void;
  onShowMa10Change: (checked: boolean) => void;
  onShowMa20Change: (checked: boolean) => void;
  onFullscreenChange: (expanded: boolean) => void;
  onAskSelectedRange: () => void;
  onClearSelection: () => void;
  onRangeSelect: (range: ChartRangeSelection) => void;
  onExpandDetail: () => void;
}> = ({
  chartMode,
  focusItem,
  activeChainName,
  spreadSummary,
  klinePayload,
  selectionRange,
  klineLoading,
  trendOption,
  klineOption,
  fullscreen,
  showScissors,
  showMa5,
  showMa10,
  showMa20,
  onShowTrend,
  onShowKline,
  onBackToTrend,
  onToggleScissors,
  onShowMa5Change,
  onShowMa10Change,
  onShowMa20Change,
  onFullscreenChange,
  onAskSelectedRange,
  onClearSelection,
  onRangeSelect,
  onExpandDetail,
}) => (
  <RhineChartStage
    title={
      chartMode === "kline"
        ? `单品 K 线 · ${focusItem?.name || "未选择"}`
        : `板块走势（利润趋势）· ${activeChainName}`
    }
    note="Shift+拖拽框选可问 AI"
    initialHeight={380}
    minHeight={280}
    persistKey="pulse_main_chart"
    expanded={fullscreen}
    onExpandedChange={onFullscreenChange}
    extra={
      <PulseChartToolbar
        chartMode={chartMode}
        showScissors={showScissors}
        showMa5={showMa5}
        showMa10={showMa10}
        showMa20={showMa20}
        canShowKline={Boolean(focusItem)}
        onShowTrend={onShowTrend}
        onShowKline={onShowKline}
        onToggleScissors={onToggleScissors}
        onShowMa5Change={onShowMa5Change}
        onShowMa10Change={onShowMa10Change}
        onShowMa20Change={onShowMa20Change}
      />
    }
  >
    <div className="h-full flex flex-col min-h-0">
      {chartMode === "trend" ? (
        <div
          className="shrink-0 mx-2 mt-1 px-2 py-1 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-primary)] truncate"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          {spreadSummary}
        </div>
      ) : (
        <div className="shrink-0 mx-2 mt-1 px-2 py-1 rounded-[2px] border border-[var(--primary)]/70 bg-[var(--bg-surface-light)] flex flex-wrap items-center gap-2" style={{ fontSize: "var(--fs-sm)" }}>
          <span className="font-semibold text-[var(--text-bright)]">
            {focusItem?.name || "请选择物品"}
          </span>
          <span className="text-[var(--text-secondary)] tabular-nums">
            卖 {fmtIsk(klinePayload?.latest_sell_price, 2)} · 买 {fmtIsk(klinePayload?.latest_buy_price, 2)}
          </span>
          <div className="flex-1" />
          {focusItem && (
            <RhineButton size="compact" onClick={onExpandDetail}>
              展开全量详情
            </RhineButton>
          )}
          <RhineButton size="compact" onClick={onBackToTrend}>
            返回板块走势
          </RhineButton>
        </div>
      )}

      {selectionRange && (
        <div
          className="shrink-0 mx-2 mt-1 px-2 py-1 rounded-[2px] border border-[var(--accent-cyan)] bg-[var(--accent-cyan)]/10 flex items-center gap-2"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          <span className="text-[var(--accent-cyan)] font-medium">
            已选区间：{selectionRange.fromLabel} ~ {selectionRange.toLabel}
          </span>
          <div className="flex-1" />
          <RhineButton size="compact" variant="primary" onClick={onAskSelectedRange}>
            带区间问 AI
          </RhineButton>
          <RhineButton size="compact" onClick={onClearSelection}>
            清除选区
          </RhineButton>
        </div>
      )}

      <div className="flex-1 min-h-0">
        {chartMode === "kline" && klineLoading ? (
          <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
            加载单品 K 线中...
          </div>
        ) : (
          <RhineEChart
            option={chartMode === "kline" ? klineOption : trendOption}
            height="100%"
            onRangeSelect={onRangeSelect}
          />
        )}
      </div>
    </div>
  </RhineChartStage>
);
