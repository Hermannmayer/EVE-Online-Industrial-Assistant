/**
 * 合同市场页 ContractPage：统一莱茵紧凑套利工作台（物品交换 / 拍卖 / 公开快递）。
 */

import React, { useMemo, useRef } from "react";
import { useTranslation } from "react-i18next";
import { useShellStore } from "../../stores/useShellStore";
import { ContractFilters } from "./components/ContractFilters";
import { ContractMainPane } from "./components/ContractMainPane";
import { ContractStatusBar } from "./components/ContractStatusBar";
import { ContractTabsBar } from "./components/ContractTabsBar";
import { ContractToolbar } from "./components/ContractToolbar";
import { CourierTabPane } from "./components/CourierTabPane";
import { MyContractsTabPane } from "./components/MyContractsTabPane";
import { buildDetailColumns } from "./components/detailColumns";
import { buildMainColumns } from "./components/mainColumns";
import { useContractActions } from "./hooks/useContractActions";
import { useContractData } from "./hooks/useContractData";

type ContractSectionKey = "public_courier" | "my_contracts" | "market";

export const ContractPage: React.FC<{ active?: boolean }> = ({ active = true }) => {
  const { t } = useTranslation();
  const data = useContractData(active);
  const actions = useContractActions(data);
  const pushToast = useShellStore((s) => s.pushToast);

  const section: ContractSectionKey =
    data.tab === "public_courier"
      ? "public_courier"
      : data.tab === "my_contracts"
      ? "my_contracts"
      : "market";
  const mountedSectionsRef = useRef<Set<ContractSectionKey>>(new Set([section]));
  mountedSectionsRef.current.add(section);
  const mountedSections = mountedSectionsRef.current;

  const mainColumns = useMemo(() => buildMainColumns(t), [t]);
  const detailColumns = useMemo(
    () => buildDetailColumns(data.checkedDetailIds, data.selectedContract, data.setCheckedDetailIds, t),
    [data.checkedDetailIds, data.selectedContract, data.setCheckedDetailIds, t]
  );

  return (
    <div className="flex flex-col w-full h-full min-h-0 bg-[var(--page-bg)]">
      {section !== "public_courier" && (
        <ContractToolbar
          savedRegions={data.savedRegions}
          selectedRegionIds={data.selectedRegionIds}
          regionLabel={data.regionLabel}
          regionQuery={data.regionQuery}
          regionSuggests={data.regionSuggests}
          regionBoxRef={data.regionBoxRef}
          charName={data.charName}
          charOptions={data.charOptions}
          taxProfile={data.taxProfile}
          setRegionQuery={data.setRegionQuery}
          setRegionSuggests={data.setRegionSuggests}
          addSavedRegion={data.addSavedRegion}
          removeSavedRegion={data.removeSavedRegion}
          toggleSelectRegion={data.toggleSelectRegion}
          selectOnlyRegion={data.selectOnlyRegion}
          selectAllSavedRegions={data.selectAllSavedRegions}
          selectUniverseAll={data.selectUniverseAll}
          setCharName={data.setCharName}
        />
      )}
      <ContractStatusBar
        statusText={data.statusText}
        busy={data.taskState.busy}
        current={data.taskState.current}
        total={data.taskState.total}
        taskPct={data.taskPct}
        loading={data.loading}
      />
      <ContractTabsBar
        tab={data.tab}
        setTab={data.setTab}
        counts={data.counts}
        elapsedMs={data.elapsedMs}
        cached={data.cached}
        itemsFilledCount={data.itemsFilledCount}
        itemsTotalCount={data.itemsTotalCount}
        search={data.search}
        setSearch={data.setSearch}
        loadContracts={data.loadContracts}
      />
      {mountedSections.has("public_courier") && (
        <div className={section === "public_courier" ? "flex-1 min-h-0 flex flex-col" : "hidden"}>
          <CourierTabPane
            regionId={data.regionId}
            regionIds={data.selectedRegionIds}
            charName={data.charName}
            charOptions={data.charOptions}
            onChangeChar={data.setCharName}
          />
        </div>
      )}
      {mountedSections.has("my_contracts") && (
        <div className={section === "my_contracts" ? "flex-1 min-h-0 flex flex-col" : "hidden"}>
          <MyContractsTabPane charName={data.charName} characterId={data.selectedCharId} />
        </div>
      )}
      {mountedSections.has("market") && (
        <div className={section === "market" ? "flex-1 min-h-0 flex flex-col" : "hidden"}>
          <ContractFilters
            catalog={{
              categories: data.categories,
              techLevelOptions: data.techLevelOptions,
              activePreset: data.activePreset,
              applyPreset: data.applyPreset,
              setActivePreset: data.setActivePreset,
            }}
            category={{
              profitMode: data.profitMode,
              setProfitMode: data.setProfitMode,
              composition: data.composition,
              setComposition: data.setComposition,
              bpMode: data.bpMode,
              setBpMode: data.setBpMode,
              categoryId: data.categoryId,
              setCategoryId: data.setCategoryId,
              subCategoryId: data.subCategoryId,
              setSubCategoryId: data.setSubCategoryId,
              techLevels: data.techLevels,
              toggleTechLevel: data.toggleTechLevel,
            }}
            thresholds={{
              filterScam: data.filterScam,
              setFilterScam: data.setFilterScam,
              minProfit: data.minProfit,
              setMinProfit: data.setMinProfit,
              minRoiPct: data.minRoiPct,
              setMinRoiPct: data.setMinRoiPct,
              minDailyIsk: data.minDailyIsk,
              setMinDailyIsk: data.setMinDailyIsk,
              maxDeviationPct: data.maxDeviationPct,
              setMaxDeviationPct: data.setMaxDeviationPct,
              priceMin: data.priceMin,
              setPriceMin: data.setPriceMin,
              priceMax: data.priceMax,
              setPriceMax: data.setPriceMax,
              minHoursLeft: data.minHoursLeft,
              setMinHoursLeft: data.setMinHoursLeft,
              hideExpired: data.hideExpired,
              setHideExpired: data.setHideExpired,
              issuer: data.issuer,
              setIssuer: data.setIssuer,
            }}
            loadContracts={data.loadContracts}
            resetFilters={actions.resetFilters}
          />
          <ContractMainPane
            tab={data.tab === "auction" ? "auction" : "item_exchange"}
            items={data.items}
            mainColumns={mainColumns[data.tab === "auction" ? "auction" : "item_exchange"]}
            detailColumns={detailColumns}
            selectedIndex={data.selectedIndex}
            selectedContract={data.selectedContract}
            detailItems={data.detailItems}
            detailSummary={data.detailSummary}
            detailLoading={data.detailLoading}
            verifyingBids={data.verifyingBids}
            openingInGame={data.openingInGame}
            checkedDetailIds={data.checkedDetailIds}
            setSelectedIndex={data.setSelectedIndex}
            setSelectedContract={data.setSelectedContract}
            loadDetail={data.loadDetail}
            batchAddWatchlist={actions.batchAddWatchlist}
            addContractWholeToWatchlist={actions.addContractWholeToWatchlist}
            copySelectedIssuer={actions.copySelectedIssuer}
            handleAskAiContract={actions.handleAskAiContract}
            verifyAuctionBids={data.verifyAuctionBids}
            openContractInGame={data.openContractInGame}
            pushToast={pushToast}
          />
        </div>
      )}
    </div>
  );
};
