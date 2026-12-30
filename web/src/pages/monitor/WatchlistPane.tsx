/**
 * 关注列表与单品监控详情双栏面板：组合关注列表 Hook 与展示子组件。
 */

import React from "react";
import { RhineSplitView } from "../../components/ui/RhineControls";
import { WatchlistAlertBanner } from "./components/watchlist/WatchlistAlertBanner";
import { WatchlistContextMenu } from "./components/watchlist/WatchlistContextMenu";
import { WatchlistDialogs } from "./components/watchlist/WatchlistDialogs";
import { WatchlistFullscreenOverlay } from "./components/watchlist/WatchlistFullscreenOverlay";
import { WatchlistLeftPane } from "./components/watchlist/WatchlistLeftPane";
import { WatchlistRightPane } from "./components/watchlist/WatchlistRightPane";
import { WatchlistToolbar } from "./components/watchlist/WatchlistToolbar";
import { useWatchlist } from "./hooks/useWatchlist";

export interface WatchlistPaneProps {
  active?: boolean;
  onOpenItemDetail?: (typeId: number, name: string, regionId?: number) => void;
  onAskAi?: (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => void;
  sseVersion?: number;
}

export const WatchlistPane: React.FC<WatchlistPaneProps> = ({
  active = true,
  onOpenItemDetail,
  onAskAi,
  sseVersion = 0,
}) => {
  const { data, edit, search, klineOption, bomChartOption, bomColumns } = useWatchlist({
    onAskAi,
    sseVersion,
    active,
  });

  return (
    <div className="h-full w-full flex flex-col gap-2 min-h-0 min-w-0">
      <WatchlistToolbar
        searchText={search.searchText}
        suggests={search.suggests}
        suggestOpen={search.suggestOpen}
        pickedItem={search.pickedItem}
        hubs={data.hubs}
        addRegion={search.addRegion}
        addNote={search.addNote}
        addHint={search.addHint}
        adding={search.adding}
        searchWrapRef={search.searchWrapRef}
        onSearchChange={search.handleSearchChange}
        onPickSuggestion={search.handlePickSuggestion}
        onAddRegionChange={search.setAddRegion}
        onAddNoteChange={search.setAddNote}
        onAdd={search.handleAdd}
      />

      {data.triggeredCount > 0 && (
        <WatchlistAlertBanner
          triggeredCount={data.triggeredCount}
          summary={data.alertState.summary}
          checkingAlerts={data.checkingAlerts}
          onCheckAlerts={() => data.checkAlerts(true)}
        />
      )}

      <div className="flex-1 min-h-0 min-w-0">
        <RhineSplitView
          direction="horizontal"
          persistKey="watchlist_split"
          initialRatio={0.26}
          minFirstPx={260}
          maxFirstPx={440}
          first={
            <WatchlistLeftPane
              items={data.items}
              hubs={data.hubs}
              loading={data.loading}
              filterRegion={data.filterRegion}
              sortKey={data.sortKey}
              selectedId={data.selectedId}
              activeItem={data.activeItem}
              listRef={edit.listRef}
              onFilterRegionChange={data.setFilterRegion}
              onSortKeyChange={data.setSortKey}
              onSelect={edit.handleSelectItem}
              onOpenThreshold={edit.openThreshold}
              onItemContextMenu={edit.openContextMenu}
              onListKeyDown={edit.handleListKeyDown}
              onRefresh={() => void data.loadList(true, true)}
              onCheckAlerts={() => void data.checkAlerts(true)}
              checkingAlerts={data.checkingAlerts}
              onDeleteActive={edit.requestDeleteActive}
            />
          }
          second={
            <WatchlistRightPane
              activeItem={data.activeItem}
              detail={data.detail}
              detailLoading={data.detailLoading}
              noteDraft={edit.noteDraft}
              savingNote={edit.savingNote}
              klineDays={data.klineDays}
              showMaterials={data.showMaterials}
              fullscreenChart={edit.fullscreenChart}
              klineOption={klineOption}
              bomChartOption={bomChartOption}
              bomColumns={bomColumns}
              onNoteDraftChange={edit.setNoteDraft}
              onSaveNote={edit.handleSaveNote}
              onOpenThreshold={edit.openThreshold}
              onCopyMultibuy={edit.copyMultibuy}
              onOpenItemDetail={onOpenItemDetail}
              onAskWithRefLines={edit.handleAskWithRefLines}
              onKlineDaysChange={data.setKlineDays}
              onShowMaterialsChange={data.setShowMaterials}
              onFullscreenChange={edit.setFullscreenChart}
            />
          }
        />
      </div>

      <WatchlistContextMenu
        ctxMenu={edit.ctxMenu}
        onClose={() => edit.setCtxMenu(null)}
        onOpenThreshold={edit.openThreshold}
        onCopyMultibuy={edit.copyMultibuy}
        onOpenItemDetail={onOpenItemDetail}
        onRequestDelete={edit.requestDelete}
      />

      <WatchlistFullscreenOverlay
        activeItem={data.activeItem}
        fullscreenChart={edit.fullscreenChart}
        klineOption={klineOption}
        bomChartOption={bomChartOption}
        onExit={() => edit.setFullscreenChart(null)}
      />

      <WatchlistDialogs
        thresholdDlg={edit.thresholdDlg}
        deleteTarget={edit.deleteTarget}
        deleting={edit.deleting}
        onThresholdOpenChange={edit.handleThresholdOpenChange}
        onThresholdValueChange={edit.handleThresholdValueChange}
        onThresholdBuyModeChange={edit.handleThresholdBuyModeChange}
        onThresholdCancel={edit.handleThresholdCancel}
        onSubmitThreshold={edit.submitThreshold}
        onDeleteOpenChange={edit.handleDeleteOpenChange}
        onDeleteCancel={edit.handleDeleteCancel}
        onConfirmDelete={edit.confirmDelete}
      />
    </div>
  );
};
