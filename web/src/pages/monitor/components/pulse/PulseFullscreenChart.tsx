/** 市场脉搏图表的全屏覆盖层。 */

import React from "react";
import type * as echarts from "echarts";
import { RhineButton } from "../../../../components/ui/RhineControls";
import { type ChartRangeSelection, RhineEChart } from "../../../../components/chart/RhineEChart";

export const PulseFullscreenChart: React.FC<{
  chartMode: "trend" | "kline";
  focusItem: { type_id: number; name: string } | null;
  activeChainName: string;
  option: echarts.EChartsOption;
  onRangeSelect: (range: ChartRangeSelection) => void;
  onClose: () => void;
}> = ({ chartMode, focusItem, activeChainName, option, onRangeSelect, onClose }) => (
  <div className="fixed inset-0 z-[120] bg-[var(--bg-dark)]/96 p-4 flex flex-col gap-2">
    <div className="flex items-center justify-between border-b border-[var(--border)] pb-2">
      <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
        {chartMode === "kline"
          ? `单品 K 线 · ${focusItem?.name || ""}`
          : `板块走势（利润趋势）· ${activeChainName}`}
      </div>
      <RhineButton size="compact" onClick={onClose}>
        返回（Esc）
      </RhineButton>
    </div>
    <div className="flex-1 min-h-0">
      <RhineEChart option={option} height="100%" onRangeSelect={onRangeSelect} />
    </div>
  </div>
);
