/** 经典 MER 5 指数视图子面板，组合状态 Hook 与各展示子组件。 */

import React from "react";
import { useLegacyMer } from "./hooks/useLegacyMer";
import { LegacyMerToolbar } from "./components/legacyMer/LegacyMerToolbar";
import { LegacyMerDiagnosisCard } from "./components/legacyMer/LegacyMerDiagnosisCard";
import { LegacyMerIndexCards } from "./components/legacyMer/LegacyMerIndexCards";
import { LegacyMerChartSection } from "./components/legacyMer/LegacyMerChartSection";
import { LegacyMerBreadthCard } from "./components/legacyMer/LegacyMerBreadthCard";
import { LegacyMerMoverTables } from "./components/legacyMer/LegacyMerMoverTables";
import { LegacyMerHubStatusCard } from "./components/legacyMer/LegacyMerHubStatusCard";

export const LegacyMerPane: React.FC<{
  regionId: number;
  refreshToken?: number;
  onSelectItem?: (typeId: number, name: string) => void;
}> = ({ regionId, refreshToken = 0, onSelectItem }) => {
  const mer = useLegacyMer(regionId, refreshToken, onSelectItem);

  return (
    <div className="flex flex-col gap-2.5 h-full min-h-0 overflow-y-auto pr-0.5">
      <LegacyMerToolbar
        days={mer.days}
        showMa7={mer.showMa7}
        loading={mer.loading}
        onDaysChange={mer.setDays}
        onShowMa7Change={mer.setShowMa7}
        onRefresh={() => void mer.loadMer()}
      />
      <LegacyMerDiagnosisCard diagnosis={mer.diagnosis} />
      <LegacyMerIndexCards
        cards={mer.cards}
        selectedKey={mer.selectedKey}
        onSelect={mer.setSelectedKey}
      />
      <LegacyMerChartSection
        activeSeries={mer.activeSeries}
        selectedKey={mer.selectedKey}
        chartOption={mer.chartOption}
        pinnedDateIdx={mer.pinnedDateIdx}
        rangeSel={mer.rangeSel}
        pinnedRows={mer.pinnedRows}
        rangeStatsRows={mer.rangeStatsRows}
        allDates={mer.allDates}
        onPointClick={mer.handlePointClick}
        onRangeSelect={mer.handleRangeSelect}
        onClearSelection={mer.clearSelection}
      />
      <LegacyMerBreadthCard breadth={mer.breadth} />
      <LegacyMerMoverTables
        tableTab={mer.tableTab}
        onTableTabChange={mer.setTableTab}
        members={mer.members}
        qualifiedMovers={mer.qualifiedMovers}
        marketMovers={mer.marketMovers}
        memberColumns={mer.memberColumns}
        moverColumns={mer.moverColumns}
        memberContextMenu={mer.memberContextMenu}
        moverContextMenu={mer.moverContextMenu}
        onSelectRow={mer.selectRowByItem}
      />
      <LegacyMerHubStatusCard hubs={mer.hubs} />
    </div>
  );
};
