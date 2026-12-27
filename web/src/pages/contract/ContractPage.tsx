/**
 * 合同市场页 ContractPage：1:1 复刻 ui_qml ContractPage + ContractTabPane，含 ESI 抓取/补齐进度条、全宇宙星域模糊搜索、3 定制主表、RhineSplitView 下半区 13 列物品明细与批量关注。
 */

import React, { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { useShellStore } from "../../stores/useShellStore";
import { ContractFilters } from "./components/ContractFilters";
import { ContractMainPane } from "./components/ContractMainPane";
import { ContractStatusBar } from "./components/ContractStatusBar";
import { ContractTabsBar } from "./components/ContractTabsBar";
import { ContractToolbar } from "./components/ContractToolbar";
import { CourierTabPane } from "./components/CourierTabPane";
import { buildDetailColumns } from "./components/detailColumns";
import { buildMainColumns } from "./components/mainColumns";
import { useContractActions } from "./hooks/useContractActions";
import { useContractData } from "./hooks/useContractData";

export const ContractPage: React.FC = () => {
  const { t } = useTranslation();
  const data = useContractData();
  const actions = useContractActions(data);
  const pushToast = useShellStore((s) => s.pushToast);

  const mainColumns = useMemo(() => buildMainColumns(t), [t]);
  const detailColumns = useMemo(
    () => buildDetailColumns(data.checkedDetailIds, data.selectedContract, data.setCheckedDetailIds, t),
    [data.checkedDetailIds, data.selectedContract, data.setCheckedDetailIds, t]
  );

  return (
    <div className="flex flex-col w-full h-full min-h-0 bg-[var(--page-bg)]">
      <ContractToolbar
        currentHubName={data.currentHubName}
        regionLabel={data.regionLabel}
        regionQuery={data.regionQuery}
        regionSuggests={data.regionSuggests}
        suggestOpen={data.suggestOpen}
        regionBoxRef={data.regionBoxRef}
        issuer={data.issuer}
        busy={data.taskState.busy}
        setRegionId={data.setRegionId}
        setRegionLabel={data.setRegionLabel}
        setRegionQuery={data.setRegionQuery}
        setRegionSuggests={data.setRegionSuggests}
        setSuggestOpen={data.setSuggestOpen}
        setIssuer={data.setIssuer}
        loadContracts={data.loadContracts}
        handleFetchContracts={data.handleFetchContracts}
        handleFillItems={data.handleFillItems}
        handleCancelTask={data.handleCancelTask}
      />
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
        priceType={data.priceType}
        setPriceType={data.setPriceType}
        search={data.search}
        setSearch={data.setSearch}
        loadContracts={data.loadContracts}
      />
      {data.tab === "public_courier" ? (
        <CourierTabPane regionId={data.regionId} />
      ) : (
        <>
          <ContractFilters
            tab={data.tab}
            priceMin={data.priceMin}
            setPriceMin={data.setPriceMin}
            priceMax={data.priceMax}
            setPriceMax={data.setPriceMax}
            blueprintOnly={data.blueprintOnly}
            setBlueprintOnly={data.setBlueprintOnly}
            minHoursLeft={data.minHoursLeft}
            setMinHoursLeft={data.setMinHoursLeft}
            hideExpired={data.hideExpired}
            setHideExpired={data.setHideExpired}
            jumpMode={data.jumpMode}
            setJumpMode={data.setJumpMode}
            minSecurity={data.minSecurity}
            setMinSecurity={data.setMinSecurity}
            loadContracts={data.loadContracts}
            resetFilters={actions.resetFilters}
          />
          <ContractMainPane
            tab={data.tab}
            items={data.items}
            mainColumns={mainColumns[data.tab]}
            detailColumns={detailColumns}
            selectedIndex={data.selectedIndex}
            selectedContract={data.selectedContract}
            detailItems={data.detailItems}
            detailLoading={data.detailLoading}
            checkedDetailIds={data.checkedDetailIds}
            setSelectedIndex={data.setSelectedIndex}
            setSelectedContract={data.setSelectedContract}
            loadDetail={data.loadDetail}
            batchAddWatchlist={actions.batchAddWatchlist}
            addContractWholeToWatchlist={actions.addContractWholeToWatchlist}
            copySelectedIssuer={actions.copySelectedIssuer}
            handleAskAiContract={actions.handleAskAiContract}
            pushToast={pushToast}
          />
        </>
      )}
    </div>
  );
};
