/** 市场贸易套利页 TradePage 入口：组装工具栏、分类树、排行表与状态栏。 */

import React from "react";
import { MarketAdviceDialog } from "../../components/dialogs/ExtendedDialogs";
import { useTradePage } from "./hooks/useTradePage";
import { useTradeColumns } from "./hooks/useTradeColumns";
import { TradeDirectionBar } from "./components/TradeDirectionBar";
import { TradeFilterBar } from "./components/TradeFilterBar";
import { TradeTreePanel } from "./components/TradeTreePanel";
import { TradeRankTable } from "./components/TradeRankTable";
import { TradeFooter } from "./components/TradeFooter";

export const TradePage: React.FC = () => {
  const trade = useTradePage();
  const { srcRegion, dstRegion, fromSide, toSide } = trade;
  const columns = useTradeColumns({
    srcRegion,
    dstRegion,
    fromSide,
    toSide,
    onAddToCart: trade.addToCart,
  });

  return (
    <div className="flex flex-col w-full h-full min-h-0 bg-[var(--page-bg)]">
      <TradeDirectionBar
        srcRegion={srcRegion}
        dstRegion={dstRegion}
        fromSide={fromSide}
        toSide={toSide}
        loading={trade.loading}
        onSrcRegionChange={trade.handleSrcRegionChange}
        onDstRegionChange={trade.handleDstRegionChange}
        onFromSideChange={trade.handleFromSideChange}
        onToSideChange={trade.handleToSideChange}
        onSwap={trade.handleSwapDirection}
        onAiBuild={trade.handleAiBuild}
        onRunRank={trade.handleRunRank}
      />

      <TradeFilterBar
        topCategories={trade.topCategories}
        selectedTopCatId={trade.selectedTopCatId}
        hideUnprofitable={trade.hideUnprofitable}
        minLiquidity={trade.minLiquidity}
        minProfit={trade.minProfit}
        minMargin={trade.minMargin}
        changeDays={trade.changeDays}
        keyword={trade.keyword}
        hintText={trade.hintText}
        onTopCatChange={trade.handleTopCatChange}
        onHideUnprofitableChange={trade.handleHideUnprofitableChange}
        onMinLiquidityChange={trade.handleMinLiquidityChange}
        onMinProfitChange={trade.setMinProfit}
        onMinMarginChange={trade.setMinMargin}
        onChangeDaysChange={trade.handleChangeDaysChange}
        onKeywordChange={trade.setKeyword}
        onSearchSubmit={trade.handleRunRank}
      />

      <div className="flex-1 min-h-0 flex gap-2 px-2 pb-2">
        <TradeTreePanel
          rows={trade.visibleTreeRows}
          selectedTreeId={trade.selectedTreeId}
          onToggle={trade.toggleTreeNode}
          onSelect={trade.selectTreeNode}
          onClearSelection={trade.clearTreeSelection}
        />

        <TradeRankTable
          rows={trade.visibleRows}
          columns={columns}
          emptyText={trade.emptyText}
          onAddToCart={trade.addToCart}
          onAddToWatchlist={trade.addToWatchlist}
          onOpenAdvice={trade.handleOpenAdvice}
        />
      </div>

      <TradeFooter
        statusText={trade.statusText}
        dirtyHint={trade.dirtyHint}
        cartSummaryText={trade.cartSummaryText}
        cartCount={trade.cartSummary.count}
        onOpenCart={trade.handleOpenCart}
      />

      <MarketAdviceDialog {...trade.adviceDialogProps} />
    </div>
  );
};
