/** 关注列表面板的 K 线与制造材料全屏放大覆层。 */

import React from "react";
import type * as echarts from "echarts";
import { RhineButton } from "../../../../components/ui/RhineControls";
import { RhineEChart } from "../../../../components/chart/RhineEChart";
import type { FullscreenChart, WatchItem } from "../../types/watchlist";

export interface WatchlistFullscreenOverlayProps {
  activeItem: WatchItem | null;
  fullscreenChart: FullscreenChart | null;
  klineOption: echarts.EChartsOption;
  bomChartOption: echarts.EChartsOption;
  onExit: () => void;
}

export const WatchlistFullscreenOverlay: React.FC<WatchlistFullscreenOverlayProps> = ({
  activeItem,
  fullscreenChart,
  klineOption,
  bomChartOption,
  onExit,
}) => {
  if (!fullscreenChart || !activeItem) return null;
  return (
    <div className="fixed inset-0 z-[120] bg-[var(--bg-dark)]/96 p-4 flex flex-col gap-2">
      <div className="flex items-center justify-between gap-2 border-b border-[var(--border)] pb-2">
        <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
          {activeItem.name} · {fullscreenChart === "kline" ? "单品 K 线与价格参考线" : "制造材料走势（基期=100）"}
        </div>
        <RhineButton size="compact" onClick={onExit}>
          返回（Esc）
        </RhineButton>
      </div>
      <div className="flex-1 min-h-0">
        <RhineEChart
          option={fullscreenChart === "kline" ? klineOption : bomChartOption}
          height="100%"
        />
      </div>
    </div>
  );
};
