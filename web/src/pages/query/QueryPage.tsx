/** 查询页入口：组装工具栏、全物品浏览器、详情视图与看板视图。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { CompareItemsDialog } from "../../components/dialogs/AdvancedDialogs";
import { MarketAdviceDialog } from "../../components/dialogs/ExtendedDialogs";
import { ItemSearchDialog, OrderChangeDialog } from "../../components/dialogs/QueryDialogs";
import { AllItemsBrowser } from "./components/AllItemsBrowser";
import { DetailView } from "./components/DetailView";
import { QueryToolbar } from "./components/QueryToolbar";
import { useQueryPage } from "./hooks/useQueryPage";

export { AllItemsBrowser };

export const QueryPage: React.FC<{ active?: boolean }> = ({ active = true }) => {
  const { t } = useTranslation();
  const query = useQueryPage(active);
  const { selectedId, detail, statusText, busy } = query;

  return (
    <div className="flex flex-col w-full h-full p-2.5 gap-1.5 min-h-0">
      <QueryToolbar
        queryText={query.queryText}
        onQueryTextChange={query.handleQueryTextChange}
        onDebouncedQueryChange={query.handleDebouncedQueryChange}
        onSubmitSearch={query.handleSubmitSearch}
        searchInputRef={query.searchInputRef}
        onSearchFocus={query.handleSearchFocus}
        onSearchBlur={query.handleSearchBlur}
        dropdownList={query.dropdownList}
        suggestions={query.suggestions}
        onSelectItem={query.selectItem}
        onClear={query.handleClear}
        onOpenSearchDialog={query.handleOpenSearchDialog}
        selectedId={selectedId}
        onCompare={query.handleOpenCompare}
        onAdvice={query.handleOpenAdvice}
        onAddToWatchlist={query.handleAddToWatchlist}
        onAskAi={query.handleAskAi}
        region={query.region}
        onRegionChange={query.handleRegionChange}
      />

      <div className="h-[3px] w-full bg-[var(--bg-surface-light)] overflow-hidden shrink-0">
        {busy && <div className="h-full w-1/3 bg-[var(--primary)] animate-pulse" />}
      </div>
      {statusText && (
        <div
          className="text-[11px] text-[var(--text-secondary)] text-right truncate shrink-0 px-1"
          title={statusText}
        >
          {statusText}
        </div>
      )}

      <div className="flex-1 min-h-0">
        {selectedId ? (
          <DetailView
            selectedId={selectedId}
            detail={query.detail}
            showHistoryChart={query.showHistoryChart}
            onToggleHistoryChart={query.handleToggleHistoryChart}
            onBackToBoard={query.handleBackToBoard}
            onOpenMarketInGame={query.handleOpenMarketInGame}
            dashboard={query.dashboard}
            historyChartOption={query.historyChartOption}
            refine={{
              refineChar: query.refineChar,
              refineQty: query.refineQty,
              refineFacility: query.refineFacility,
              refineEffInput: query.refineEffInput,
              refineData: query.refineData,
              onRefineCharChange: query.handleRefineCharChange,
              onRefineQtyChange: query.handleRefineQtyChange,
              onRefineFacilityChange: query.handleRefineFacilityChange,
              onRefineEffInputChange: query.handleRefineEffInputChange,
            }}
            liveOrders={{
              liveOrders: query.liveOrders,
              liveOrdersBusy: query.liveOrdersBusy,
              onRefresh: query.handleRefreshLiveOrders,
              onCopyBestSell: query.handleCopyBestSell,
              onCopyBestBuy: query.handleCopyBestBuy,
            }}
            materials={{
              matQty: query.matQty,
              matMe: query.matMe,
              matHub: query.matHub,
              matData: query.matData,
              onMatQtyChange: query.handleMatQtyChange,
              onMatMeChange: query.handleMatMeChange,
              onMatHubChange: query.handleMatHubChange,
            }}
          />
        ) : (
          <AllItemsBrowser
            region={query.region}
            onRegionChange={query.handleAllItemsRegionChange}
            onSelectItem={query.selectItem}
            onStatusChange={query.handleStatusChange}
          />
        )}
      </div>

      <ItemSearchDialog
        open={query.searchDialogOpen}
        onOpenChange={query.setSearchDialogOpen}
        onSelect={query.handleSelectSearchResult}
        title={t("query.search.title")}
      />
      <OrderChangeDialog
        open={query.orderChangeOpen}
        onOpenChange={query.setOrderChangeOpen}
        onApplied={query.handleOrderChangeApplied}
        onError={query.handleOrderChangeError}
      />
      <MarketAdviceDialog
        open={query.adviceOpen}
        onOpenChange={query.setAdviceOpen}
        typeId={selectedId ?? undefined}
        itemName={detail?.item.zh_name || detail?.item.en_name}
        region={query.region}
        onAskAi={query.handleAskAiPrompt}
      />
      <CompareItemsDialog
        open={query.compareOpen}
        onOpenChange={query.setCompareOpen}
        defaultHub={query.region}
        initialItems={
          selectedId && detail
            ? [
                {
                  type_id: selectedId,
                  name: detail.item.zh_name || detail.item.en_name || `#${selectedId}`,
                },
              ]
            : undefined
        }
      />
    </div>
  );
};
