/** 市场脉搏板块走势、单品 K 线与产业链目录面板展示组件。 */

import React from "react";
import type { PulseChartPanelProps } from "../../types/pulse";
import { usePulseChartPanel } from "../../hooks/usePulseChartPanel";
import { PulseChartStage } from "./PulseChartStage";
import { PulseCatalogPanel } from "./PulseCatalogPanel";
import { PulseFullscreenChart } from "./PulseFullscreenChart";

export const PulseChartPanel: React.FC<PulseChartPanelProps> = ({
  regionId,
  days,
  overview,
  onSelectItem,
  onSearchCatalog,
  onAskAi,
}) => {
  const panel = usePulseChartPanel({ regionId, days, overview, onSelectItem, onSearchCatalog, onAskAi });

  return (
    <>
      <div className="flex flex-col xl:flex-row gap-2 min-w-0 items-stretch">
        <div className="flex-1 min-w-0">
          <PulseChartStage
            chartMode={panel.chartMode}
            focusItem={panel.focusItem}
            activeChainName={panel.activeChainName}
            spreadSummary={panel.spreadSummary}
            klinePayload={panel.klinePayload}
            selectionRange={panel.selectionRange}
            klineLoading={panel.klineLoading}
            trendOption={panel.trendOption}
            klineOption={panel.klineOption}
            fullscreen={panel.fullscreen}
            showScissors={panel.showScissors}
            showMa5={panel.showMa5}
            showMa10={panel.showMa10}
            showMa20={panel.showMa20}
            onShowTrend={panel.handleShowTrend}
            onShowKline={panel.handleShowKline}
            onBackToTrend={panel.handleBackToTrend}
            onToggleScissors={panel.handleToggleScissors}
            onShowMa5Change={panel.setShowMa5}
            onShowMa10Change={panel.setShowMa10}
            onShowMa20Change={panel.setShowMa20}
            onFullscreenChange={panel.setFullscreen}
            onAskSelectedRange={panel.handleAskSelectedRange}
            onClearSelection={panel.handleClearSelection}
            onRangeSelect={panel.setSelectionRange}
            onExpandDetail={panel.handleExpandDetail}
          />
        </div>
        <PulseCatalogPanel
          roleFilter={panel.roleFilter}
          catalogQuery={panel.catalogQuery}
          catalogRows={panel.catalogRows}
          catalogColumns={panel.catalogColumns}
          catalogLoading={panel.catalogLoading}
          onCatalogQueryChange={panel.setCatalogQuery}
          onDebouncedSearch={panel.handleDebouncedSearch}
          onRoleSwitch={panel.handleRoleSwitch}
          onRowClick={panel.handleCatalogRowClick}
          getContextMenu={panel.getCatalogContextMenu}
        />
      </div>

      {panel.fullscreen && (
        <PulseFullscreenChart
          chartMode={panel.chartMode}
          focusItem={panel.focusItem}
          activeChainName={panel.activeChainName}
          option={panel.chartMode === "kline" ? panel.klineOption : panel.trendOption}
          onRangeSelect={panel.setSelectionRange}
          onClose={panel.handleCloseFullscreen}
        />
      )}
    </>
  );
};
