/** LP 商店兑换率分析面板的组装入口。 */

import React, { useMemo } from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import type { BpcMaterialRow, LpRow, LpStorePaneProps } from "./types/lpStore";
import { useLpStore } from "./hooks/useLpStore";
import { buildBpcMaterialColumns, buildLpColumns } from "./components/lpStore/lpColumns";
import { LpSummaryBanner } from "./components/lpStore/LpSummaryBanner";
import { LpFilterBar } from "./components/lpStore/LpFilterBar";
import { LpRankingCard } from "./components/lpStore/LpRankingCard";
import { LpBpcPanel } from "./components/lpStore/LpBpcPanel";

export const LpStorePane: React.FC<LpStorePaneProps> = ({
  regionId,
  refreshToken = 0,
  isActive = true,
  onSelectItem,
  onAskAi,
}) => {
  const { t } = useTranslation();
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
  } = useLpStore({ regionId, refreshToken, isActive, onSelectItem, onAskAi });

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
        t,
      }),
    [favoriteCorps, toggleFavCorp, priceBasis, selectedOffer?.offer_id, openBpcPanel, onSelectItem, onAskAi, t]
  );

  const bpcColumns = useMemo<ColumnDef<BpcMaterialRow, unknown>[]>(() => buildBpcMaterialColumns(t), [t]);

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
        emptyText={
          data?.hint ||
          (data?.synced ? t("monitor.lp.emptyNoMatch") : t("monitor.lp.emptyNoData"))
        }
        onRowClick={(row) => {
          if (String(row.offer_type || "").toLowerCase() === "bpc") {
            openBpcPanel(row);
          }
        }}
        onRowDoubleClick={(row) => {
          const isBpc = String(row.offer_type || "").toLowerCase() === "bpc";
          const tid = isBpc && row.product_type_id && row.product_type_id > 0 ? row.product_type_id : row.type_id;
          const nm = isBpc && row.product_name ? row.product_name : row.name;
          onSelectItem?.(tid, nm);
        }}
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
