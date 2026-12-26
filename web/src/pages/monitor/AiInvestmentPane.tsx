/** AI 投资简报子面板：组合数据 Hook 与告警、工具栏、画像、简报、机会卡片、追问、复盘表及右键菜单展示组件。 */

import React from "react";
import type { AiInvestmentPaneProps } from "./types/aiInvestment";
import { useAiInvestment } from "./hooks/useAiInvestment";
import {
  AiInvestmentAlertsBanner,
  AiInvestmentErrorBanner,
  AiInvestmentPreviewBar,
} from "./components/aiInvestment/AiInvestmentAlerts";
import { AiInvestmentToolbar } from "./components/aiInvestment/AiInvestmentToolbar";
import { AiInvestmentProfileCard } from "./components/aiInvestment/AiInvestmentProfileCard";
import { AiInvestmentSummaryCard } from "./components/aiInvestment/AiInvestmentSummaryCard";
import { AiInvestmentOpportunityCards } from "./components/aiInvestment/AiInvestmentOpportunityCards";
import { AiInvestmentPromptsCard } from "./components/aiInvestment/AiInvestmentPromptsCard";
import { AiInvestmentHistoryCard } from "./components/aiInvestment/AiInvestmentHistoryCard";
import { AiInvestmentCardMenu } from "./components/aiInvestment/AiInvestmentCardMenu";

export const AiInvestmentPane: React.FC<AiInvestmentPaneProps> = ({
  regionId,
  refreshToken = 0,
  onSelectItem,
  onAskAi,
}) => {
  const {
    scope,
    setScope,
    alerts,
    preview,
    profile,
    savingProfile,
    generating,
    elapsedSec,
    brief,
    errorBanner,
    setErrorBanner,
    customQuestion,
    setCustomQuestion,
    watchedIds,
    cardMenu,
    setCardMenu,
    historyExpanded,
    setHistoryExpanded,
    historyFilter,
    setHistoryFilter,
    historyItems,
    historyStats,
    loadingHistory,
    loadHistory,
    updateProfile,
    handleGenerate,
    handleAddWatchlist,
    handleCopyMultibuy,
    handleAskCard,
    handleCreatePlanDraft,
    filteredHistory,
    historyColumns,
    getHistoryContextMenu,
    scopeLabel,
    summaryLines,
    cards,
    quickPrompts,
  } = useAiInvestment({ regionId, refreshToken, onSelectItem, onAskAi });

  return (
    <div className="flex flex-col gap-2.5 h-full min-h-0 overflow-y-auto pr-0.5">
      {alerts.count > 0 && (
        <AiInvestmentAlertsBanner alerts={alerts} generating={generating} onGenerate={handleGenerate} />
      )}

      <AiInvestmentToolbar
        scope={scope}
        onScopeChange={setScope}
        generating={generating}
        elapsedSec={elapsedSec}
        brief={brief}
        alertCount={alerts.count}
        onGenerate={handleGenerate}
      />

      {errorBanner && (
        <AiInvestmentErrorBanner
          message={errorBanner}
          generating={generating}
          onGenerate={handleGenerate}
          onClose={() => setErrorBanner("")}
        />
      )}

      <AiInvestmentPreviewBar preview={preview} scopeLabel={scopeLabel} />

      <AiInvestmentProfileCard profile={profile} savingProfile={savingProfile} onUpdateProfile={updateProfile} />

      <AiInvestmentSummaryCard summaryLines={summaryLines} />

      <AiInvestmentOpportunityCards
        cards={cards}
        degraded={brief?.degraded}
        watchedIds={watchedIds}
        showAskAi={Boolean(onAskAi)}
        onSelectItem={onSelectItem}
        onAskCard={handleAskCard}
        onAddWatchlist={handleAddWatchlist}
        onCopyMultibuy={handleCopyMultibuy}
        onOpenCardMenu={setCardMenu}
      />

      <AiInvestmentPromptsCard
        scopeLabel={scopeLabel}
        prompts={quickPrompts}
        customQuestion={customQuestion}
        onCustomQuestionChange={setCustomQuestion}
        onAskAi={onAskAi}
      />

      <AiInvestmentHistoryCard
        historyItems={historyItems}
        historyStats={historyStats}
        historyExpanded={historyExpanded}
        historyFilter={historyFilter}
        filteredHistory={filteredHistory}
        historyColumns={historyColumns}
        loadingHistory={loadingHistory}
        getHistoryContextMenu={getHistoryContextMenu}
        onSelectItem={onSelectItem}
        onRefreshHistory={() => void loadHistory()}
        onToggleExpanded={() => setHistoryExpanded((v) => !v)}
        onFilterChange={setHistoryFilter}
      />

      <AiInvestmentCardMenu
        cardMenu={cardMenu}
        watchedIds={watchedIds}
        showAskAi={Boolean(onAskAi)}
        onClose={() => setCardMenu(null)}
        onAddWatchlist={handleAddWatchlist}
        onCreatePlanDraft={handleCreatePlanDraft}
        onSelectItem={onSelectItem}
        onCopyMultibuy={handleCopyMultibuy}
        onAskCard={handleAskCard}
      />
    </div>
  );
};
