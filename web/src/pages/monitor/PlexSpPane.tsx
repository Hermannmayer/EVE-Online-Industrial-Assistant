/** PLEX 与 SP 农场分析面板，组合数据 Hook 与纯展示子组件。 */

import React from "react";
import { PlexSpChartPanel } from "./components/plexSp/PlexSpChartPanel";
import { PlexSpHoldingsCard } from "./components/plexSp/PlexSpHoldingsCard";
import { PlexSpIntroBar } from "./components/plexSp/PlexSpIntroBar";
import { PlexSpMetricCards } from "./components/plexSp/PlexSpMetricCards";
import { PlexSpSpCostTableCard } from "./components/plexSp/PlexSpSpCostTableCard";
import { PlexSpTaxBar } from "./components/plexSp/PlexSpTaxBar";
import { PlexSpTrainingCard } from "./components/plexSp/PlexSpTrainingCard";
import { usePlexSp } from "./hooks/usePlexSp";

export const PlexSpPane: React.FC<{
  regionId: number;
  refreshToken?: number;
  isActive?: boolean;
  onAskAi?: (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => void;
}> = ({ regionId, refreshToken = 0, isActive = true, onAskAi }) => {
  const {
    days,
    setDays,
    remapMode,
    setRemapMode,
    implantBonus,
    setImplantBonus,
    biologyLevel,
    setBiologyLevel,
    spTier,
    setSpTier,
    accountingLevel,
    setAccountingLevel,
    brokerLevel,
    setBrokerLevel,
    monthlyPlex,
    setMonthlyPlex,
    updateMonthlyPlex,
    tradeMode,
    setTradeMode,
    data,
    loading,
    savingHoldings,
    draft,
    updateDraftField,
    handleHoldingKeyDown,
    loadPlex,
    commitHoldings,
    syncFromAssets,
    holdingsRows,
    spCostRows,
    chartMode,
    setChartMode,
    brainMode,
    setBrainMode,
    selectedAccounts,
    toggleAccountSeries,
    plexChartOption,
    extractorChartOption,
    injectorChartOption,
    brainChartOption,
    spCostColumns,
  } = usePlexSp(regionId, refreshToken, isActive);

  return (
    <div className="flex flex-col gap-2.5 h-full min-h-0 overflow-y-auto pr-0.5">
      <PlexSpIntroBar data={data} loading={loading} onRefresh={() => void loadPlex()} onAskAi={onAskAi} />
      <PlexSpMetricCards data={data} chartMode={chartMode} onSelectChartMode={setChartMode} />
      <PlexSpTaxBar
        data={data}
        tradeMode={tradeMode}
        setTradeMode={setTradeMode}
        accountingLevel={accountingLevel}
        setAccountingLevel={setAccountingLevel}
        brokerLevel={brokerLevel}
        setBrokerLevel={setBrokerLevel}
      />
      <PlexSpHoldingsCard
        holdingsRows={holdingsRows}
        totalPnl={data?.holdings?.total_pnl}
        draft={draft}
        updateDraftField={updateDraftField}
        handleHoldingKeyDown={handleHoldingKeyDown}
        savingHoldings={savingHoldings}
        commitHoldings={commitHoldings}
        syncFromAssets={syncFromAssets}
        chartMode={chartMode}
        onSelectChartMode={setChartMode}
      />
      <PlexSpChartPanel
        chartMode={chartMode}
        setChartMode={setChartMode}
        brainMode={brainMode}
        setBrainMode={setBrainMode}
        selectedAccounts={selectedAccounts}
        toggleAccountSeries={toggleAccountSeries}
        days={days}
        setDays={setDays}
        note={data?.price_basis_text ?? ""}
        plexChartOption={plexChartOption}
        extractorChartOption={extractorChartOption}
        injectorChartOption={injectorChartOption}
        brainChartOption={brainChartOption}
      />
      <PlexSpTrainingCard
        remapMode={remapMode}
        setRemapMode={setRemapMode}
        implantBonus={implantBonus}
        setImplantBonus={setImplantBonus}
        biologyLevel={biologyLevel}
        setBiologyLevel={setBiologyLevel}
        spTier={spTier}
        setSpTier={setSpTier}
        monthlyPlex={monthlyPlex}
        setMonthlyPlex={setMonthlyPlex}
        updateMonthlyPlex={updateMonthlyPlex}
        profile={data?.training_profile}
        skillFarmMonthlyNet={data?.skill_farm_monthly_net}
      />
      <PlexSpSpCostTableCard spCostRows={spCostRows} spCostColumns={spCostColumns} />
    </div>
  );
};
