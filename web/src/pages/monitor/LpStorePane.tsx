/** LP 商店兑换率分析面板的组装入口。 */

import React, { useMemo } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import type { BpcMaterialRow, LpRow, LpStorePaneProps } from "./types/lpStore";
import { useLpStore } from "./hooks/useLpStore";
import { buildBpcMaterialColumns, buildLpColumns } from "./components/lpStore/lpColumns";
import { LpSummaryBanner } from "./components/lpStore/LpSummaryBanner";
import { LpFilterBar } from "./components/lpStore/LpFilterBar";
import { LpRankingCard } from "./components/lpStore/LpRankingCard";
import { LpBpcPanel } from "./components/lpStore/LpBpcPanel";

export const LpStorePane: React.FC<LpStorePaneProps> = ({ regionId, refreshToken = 0, onSelectItem, onAskAi }) => {
  const {
    faction,
    changeFaction,
    corpId,
    setCorpId,
    favOnly,
    setFavOnly,
    favoriteCorps,
    offerType,
    setOfferType,
    priceBasis,
    setPriceBasis,
    minDailyIsk,
    setMinDailyIsk,
    minLiquidity,
    setMinLiquidity,
    sortBy,
    setSortBy,
    accountingLevel,
    setAccountingLevel,
    brokerLevel,
    setBrokerLevel,
    searchInput,
    setSearchInput,
    setSearchQuery,
    data,
    loading,
    hangars,
    selectedOffer,
    bpcHangarId,
    setBpcHangarId,
    bpcRuns,
    setBpcRuns,
    bpcMe,
    setBpcMe,
    bpcGaps,
    bpcLoading,
    filteredCorps,
    selectedCorpName,
    rows,
    cleanMultibuy,
    toggleFavCorp,
    loadLp,
    openBpcPanel,
    copyBpcMultibuy,
    closeBpcPanel,
    getContextMenu,
  } = useLpStore({ regionId, refreshToken, onSelectItem, onAskAi });

  const columns = useMemo<ColumnDef<LpRow, unknown>[]>(
    () =>
      buildLpColumns({
        favoriteCorps,
        onToggleFavCorp: toggleFavCorp,
        priceBasis,
        selectedOfferId: selectedOffer?.offer_id,
        onOpenBpcPanel: openBpcPanel,
        onSelectItem,
        onAskAi,
      }),
    [favoriteCorps, toggleFavCorp, priceBasis, selectedOffer?.offer_id, openBpcPanel, onSelectItem, onAskAi]
  );

  const bpcColumns = useMemo<ColumnDef<BpcMaterialRow, unknown>[]>(() => buildBpcMaterialColumns(), []);

  return (
    <div className="flex flex-col gap-2 h-full min-h-0 overflow-hidden">
      <LpSummaryBanner data={data} rowsCount={rows.length} />
      <LpFilterBar
        faction={faction}
        onFactionChange={changeFaction}
        corpId={corpId}
        onCorpIdChange={setCorpId}
        favOnly={favOnly}
        onToggleFavOnly={() => setFavOnly((v) => !v)}
        favoriteCorps={favoriteCorps}
        selectedCorpName={selectedCorpName}
        onToggleFavCorp={toggleFavCorp}
        offerType={offerType}
        onOfferTypeChange={setOfferType}
        priceBasis={priceBasis}
        onPriceBasisChange={setPriceBasis}
        searchInput={searchInput}
        onSearchInputChange={setSearchInput}
        onSearchQueryChange={setSearchQuery}
        minDailyIsk={minDailyIsk}
        onMinDailyIskChange={setMinDailyIsk}
        minLiquidity={minLiquidity}
        onMinLiquidityChange={setMinLiquidity}
        sortBy={sortBy}
        onSortByChange={setSortBy}
        accountingLevel={accountingLevel}
        onAccountingLevelChange={setAccountingLevel}
        brokerLevel={brokerLevel}
        onBrokerLevelChange={setBrokerLevel}
        loading={loading}
        onRefresh={() => void loadLp()}
        factions={data?.factions ?? []}
        filteredCorps={filteredCorps}
      />
      <LpRankingCard
        rows={rows}
        columns={columns}
        emptyText={data?.hint || (data?.synced ? "无匹配的 LP 兑换项。" : "暂无 LP 商店数据，请先通过「数据同步」更新。")}
        onRowClick={(row) => {
          if (String(row.offer_type || "").toLowerCase() === "bpc") {
            openBpcPanel(row);
          }
        }}
        onRowDoubleClick={(row) => onSelectItem?.(row.type_id, row.name)}
        getContextMenu={getContextMenu}
      />
      {selectedOffer && (
        <LpBpcPanel
          selectedOffer={selectedOffer}
          hangars={hangars}
          bpcHangarId={bpcHangarId}
          onBpcHangarIdChange={setBpcHangarId}
          bpcRuns={bpcRuns}
          onBpcRunsChange={setBpcRuns}
          bpcMe={bpcMe}
          onBpcMeChange={setBpcMe}
          bpcGaps={bpcGaps}
          bpcLoading={bpcLoading}
          cleanMultibuy={cleanMultibuy}
          onCopyMultibuy={copyBpcMultibuy}
          onCollapse={closeBpcPanel}
          bpcColumns={bpcColumns}
        />
      )}
    </div>
  );
};
