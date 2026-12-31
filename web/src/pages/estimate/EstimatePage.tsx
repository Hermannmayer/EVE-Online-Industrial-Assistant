/**
 * 估价页入口：组装工具栏、估价表格、总计栏与蓝图/自定义单价/入库弹窗；
 * 布局对照 ui_qml/qml/pages/EstimatePage.qml 4 段与精确 8 列，状态与请求见 hooks/useEstimatePage。
 */

import React from "react";
import { EftDoctrinePlanDialog } from "./components/EftDoctrinePlanDialog";
import { EstimateBlueprintDialog } from "./components/EstimateBlueprintDialog";
import { EstimateHangarDialog } from "./components/EstimateHangarDialog";
import { EstimatePriceDialog } from "./components/EstimatePriceDialog";
import { EstimateTableCard } from "./components/EstimateTableCard";
import { EstimateToolbar } from "./components/EstimateToolbar";
import { MarketSourceHealthBanner } from "../../components/commerce/MarketSourceHealthBanner";
import { EstimateTotalsBar } from "./components/EstimateTotalsBar";
import { useEstimatePage } from "./hooks/useEstimatePage";

export const EstimatePage: React.FC<{ active?: boolean }> = ({ active = true }) => {
  const page = useEstimatePage(active);

  return (
    <div className="flex flex-col w-full h-full p-2.5 gap-2 min-h-0">
      <EstimateToolbar
        paste={{
          loading: page.loading,
          pasteOpen: page.pasteOpen,
          rawText: page.rawText,
          onPasteFromClipboard: page.handlePasteFromClipboard,
          onClearAll: page.clearAll,
          onTogglePaste: page.handleTogglePasteOpen,
          onRawTextChange: page.setRawText,
          onRunParse: page.runParse,
          onClosePaste: page.handleClosePaste,
          history: page.history,
          onSelectHistory: page.handleSelectHistory,
          onClearHistory: page.handleClearHistory,
        }}
        params={{
          hub: page.hub,
          discount: page.discount,
          characters: page.characters,
          charName: page.charName,
          isPlayerFacility: page.isPlayerFacility,
          onHubChange: page.handleHubChange,
          onDiscountChange: page.handleDiscountChange,
          onDiscountCommit: page.handleDiscountCommit,
          onDiscountPreset: page.handleDiscountPreset,
          onCharNameChange: page.handleCharNameChange,
          onFacilityChange: page.handleFacilityChange,
        }}
        stats={{
          rowsCount: page.rows.length,
          matchedCount: page.matchedCount,
          selectedCount: page.selectedCount,
          unmatchedCount: page.unmatched.length,
          refineFailed: page.refineFailed,
          sourceFormat: page.sourceFormat,
          fitMeta: page.fitMeta,
          fitMultiplier: page.fitMultiplier,
          onFitMultiplierChange: page.handleFitMultiplierChange,
          onOpenDoctrinePlan: () => page.setDoctrineDialogOpen(true),
          mergedGroups: page.mergedGroups,
          statusMsg: page.statusMsg,
          onToggleSelectAll: page.handleToggleSelectAll,
          onAskAi: page.handleAskAiEstimate,
        }}
      />

      <MarketSourceHealthBanner sourceIdOrHub={page.hub} />

      <EstimateTableCard
        rows={page.rows}
        columns={page.columns}
        onStartQtyEdit={page.handleStartQtyEdit}
        onJumpDetail={page.handleJumpDetail}
        onAddToWatchlist={page.handleAddToWatchlist}
        onUpdateRow={page.updateRowAndRecalc}
        onOpenBpDialog={page.handleOpenBlueprintDialog}
        onOpenPriceDialog={page.handleOpenPriceDialog}
        onRemoveRow={page.removeRowByIndex}
        onClearAll={page.clearAll}
        onCopyName={page.handleCopyName}
        onCopyTypeId={page.handleCopyTypeId}
        onCopyRowDetail={page.handleCopyRowDetail}
      />

      <EstimateTotalsBar
        rowsCount={page.rows.length}
        matchedCount={page.matchedCount}
        selectedCount={page.selectedCount}
        displayTotals={page.displayTotals}
        refineComparableSell={page.refineComparableSell}
        sourceFormat={page.sourceFormat}
        fitMultiplier={page.fitMultiplier}
        hangars={page.hangars}
        targetHangarId={page.targetHangarId}
        sendingToPlan={page.sendingToPlan}
        onTargetHangarChange={page.handleTargetHangarChange}
        onCopyTotal={page.copyTotalValue}
        onCopyMultibuy={page.handleCopyMultibuy}
        onSendToPlan={page.handleSendToPlan}
        onOpenHangarModal={page.handleOpenHangarModal}
      />

      <EstimateBlueprintDialog
        row={page.bpDialogRow}
        me={page.bpMe}
        te={page.bpTe}
        onMeChange={page.setBpMe}
        onTeChange={page.setBpTe}
        onClose={page.handleCloseBlueprintDialog}
        onConfirm={page.handleBlueprintConfirm}
      />

      <EstimatePriceDialog
        row={page.priceDialogRow}
        hub={page.hub}
        priceInput={page.customPriceInput}
        onPriceInputChange={page.setCustomPriceInput}
        onClose={page.handleClosePriceDialog}
        onRestore={page.handleRestoreMarketPrice}
        onConfirm={page.handleCustomPriceConfirm}
      />

      <EstimateHangarDialog
        open={page.hangarModalOpen}
        selectedCount={page.selectedCount}
        rowsCount={page.rows.length}
        hangars={page.hangars}
        targetHangarId={page.targetHangarId}
        priceBasis={page.priceBasis}
        selectedTotals={page.selectedTotals}
        addingToHangar={page.addingToHangar}
        onOpenChange={page.handleHangarModalOpenChange}
        onTargetHangarChange={page.handleTargetHangarChange}
        onPriceBasisChange={page.handlePriceBasisChange}
        onConfirm={page.handleConfirmAddToHangar}
      />

      <EftDoctrinePlanDialog
        open={page.doctrineDialogOpen}
        onOpenChange={page.setDoctrineDialogOpen}
        fitName={page.fitMeta?.fit_name}
        fitMultiplier={page.fitMultiplier}
        rows={page.rows}
        onConfirm={page.handleSendDoctrineToPlan}
      />
    </div>
  );
};
