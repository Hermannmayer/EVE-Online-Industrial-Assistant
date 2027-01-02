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
import { LpCorpStationsDialog } from "./components/lpStore/LpCorpStationsDialog";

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
    stationTarget,
    stationOriginRegionId,
    setStationOriginRegionId,
    stationHighsecOnly,
    setStationHighsecOnly,
    corpStations,
    corpStationsLoading,
    corpStationsError,
    openCorpStations,
    refreshCorpStations,
    closeCorpStations,
    copyStationName,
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
        selectedStationCorpId: stationTarget?.corpId,
        onOpenBpcPanel: openBpcPanel,
        onOpenCorpStations: openCorpStations,
        onSelectItem,
        onAskAi,
        t,
      }),
    [
      favoriteCorps,
      toggleFavCorp,
      priceBasis,
      selectedOffer?.offer_id,
      stationTarget?.corpId,
      openBpcPanel,
      openCorpStations,
      onSelectItem,
      onAskAi,
      t,
    ]
  );

  const bpcColumns = useMemo<ColumnDef<BpcMaterialRow, unknown>[]>(() => buildBpcMaterialColumns(t), [t]);

  return (
    <div className="flex flex-col gap-2 h-full min-h-0 overflow-hidden">
      <LpSummaryBanner data={data} rowsCount={rows.length} />
      <LpFilterBar
        corp={{
          faction,
          onFactionChange: changeFaction,
          corpId,
          onCorpIdChange: setCorpId,
          favOnly,
          onToggleFavOnly: () => setFavOnly((v) => !v),
          favoriteCorps,
          selectedCorpName,
          onToggleFavCorp: toggleFavCorp,
          onOpenCorpStations: openCorpStations,
          selectedStationCorpId: stationTarget?.corpId,
          factions: data?.factions ?? [],
          filteredCorps,
        }}
        filters={{
          offerType,
          onOfferTypeChange: setOfferType,
          priceBasis,
          onPriceBasisChange: setPriceBasis,
          searchInput,
          onSearchInputChange: setSearchInput,
          onSearchQueryChange: setSearchQuery,
          minDailyIsk,
          onMinDailyIskChange: setMinDailyIsk,
          minLiquidity,
          onMinLiquidityChange: setMinLiquidity,
          sortBy,
          onSortByChange: setSortBy,
        }}
        skills={{
          accountingLevel,
          onAccountingLevelChange: setAccountingLevel,
          brokerLevel,
          onBrokerLevelChange: setBrokerLevel,
        }}
        loading={loading}
        onRefresh={() => void loadLp()}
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
      <LpCorpStationsDialog
        open={stationTarget !== null}
        corpName={stationTarget?.corpName ?? ""}
        data={corpStations}
        loading={corpStationsLoading}
        error={corpStationsError}
        originRegionId={stationOriginRegionId}
        onOriginRegionIdChange={setStationOriginRegionId}
        highsecOnly={stationHighsecOnly}
        onToggleHighsecOnly={() => setStationHighsecOnly((v) => !v)}
        onCopyStation={copyStationName}
        onRefresh={refreshCorpStations}
        onClose={closeCorpStations}
      />
    </div>
  );
};
