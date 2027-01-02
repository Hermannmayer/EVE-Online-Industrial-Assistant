/**
 * 仓库管理页 StoragePage：共享机库切换、机库管理（10 列）与蓝图管理（14 列 + 双行价源 + 筛选器）
 * 双 Tab、全套右键多选菜单、跨页联动出口与剪贴板/钱包/ESI 同步导入弹窗。
 */

import React, { useCallback, useRef, useState } from "react";
import { BlueprintsTab } from "./components/BlueprintsTab";
import { BpoNpcSellersTab } from "./components/BpoNpcSellersTab";
import { ItemsTab } from "./components/ItemsTab";
import { StorageDialogs } from "./components/StorageDialogs";
import { StorageHeader } from "./components/StorageHeader";
import { useStorageActions } from "./hooks/useStorageActions";
import { useStorageAi } from "./hooks/useStorageAi";
import { useStorageData } from "./hooks/useStorageData";
import { useStorageMenus } from "./hooks/useStorageMenus";
import type { StorageTab } from "./types";

export const StoragePage: React.FC<{ active?: boolean }> = ({ active = true }) => {
  const data = useStorageData(active);
  const actions = useStorageActions(data);
  const [bpoFocusTypeId, setBpoFocusTypeId] = useState<number | null>(null);
  const handleFindBpoNpcSeller = useCallback(
    (blueprintTypeId: number) => {
      setBpoFocusTypeId(blueprintTypeId);
      data.setActiveTab("bpo_npc");
    },
    [data.setActiveTab]
  );
  const menus = useStorageMenus(actions, { onFindBpoNpcSeller: handleFindBpoNpcSeller });
  const ai = useStorageAi(data);
  const mountedTabsRef = useRef<Set<StorageTab>>(new Set([data.activeTab]));
  mountedTabsRef.current.add(data.activeTab);
  const mountedTabs = mountedTabsRef.current;

  return (
    <div className="flex flex-col w-full h-full p-2.5 gap-2 min-h-0">
      <StorageHeader
        hangars={data.hangars}
        hangarId={data.hangarId}
        activeTab={data.activeTab}
        onHangarChange={data.setHangarId}
        onOpenHangarSettings={actions.openHangarSettings}
        onRefresh={actions.handleRefreshAll}
        onTabChange={data.setActiveTab}
      />

      {mountedTabs.has("items") && (
        <div className={data.activeTab === "items" ? "flex-1 min-h-0 flex flex-col" : "hidden"}>
          <ItemsTab
            items={data.items}
            itemTotals={data.itemTotals}
            itemsLoading={data.itemsLoading}
            hangars={data.hangars}
            hasOtherHangars={data.otherHangarsForPick.length > 0}
            onOpenImport={actions.handleOpenImport}
            onOpenWalletImport={actions.openWalletImport}
            onOpenEsiImport={() => actions.openEsiImport("items")}
            onOpenCoverage={actions.openCoverage}
            menuHandlers={menus.itemMenuHandlers}
          />
        </div>
      )}

      {mountedTabs.has("blueprints") && (
        <div className={data.activeTab === "blueprints" ? "flex-1 min-h-0 flex flex-col" : "hidden"}>
          <BlueprintsTab
            filteredBlueprints={data.filteredBlueprints}
            bpSummary={data.bpSummary}
            bpsLoading={data.bpsLoading}
            categories={data.categories}
            priceSettings={data.priceSettings}
            hangarId={data.hangarId}
            filters={{
              bpTypeFilter: data.bpTypeFilter,
              bpTechFilter: data.bpTechFilter,
              bpMarketGroupId: data.bpMarketGroupId,
              bpOnlyUnused: data.bpOnlyUnused,
              bpOnlyProfitable: data.bpOnlyProfitable,
              bpOnlyReady: data.bpOnlyReady,
              bpSearchInput: data.bpSearchInput,
              onTypeFilterChange: data.setBpTypeFilter,
              onTechFilterChange: data.setBpTechFilter,
              onMarketGroupChange: data.setBpMarketGroupId,
              onOnlyUnusedChange: data.setBpOnlyUnused,
              onOnlyProfitableChange: data.setBpOnlyProfitable,
              onOnlyReadyChange: data.setBpOnlyReady,
              onSearchInputChange: data.setBpSearchInput,
            }}
            actions={{
              onPriceSettingsChange: data.handlePriceSettingsChange,
              onOpenImport: actions.openBpImport,
              onOpenEsiImport: () => actions.openEsiImport("blueprints"),
              onRefresh: actions.refreshBlueprints,
              onOpenClear: actions.openClearBp,
              onAutoFill: actions.handleAutoFillFiltered,
            }}
            menuHandlers={menus.blueprintMenuHandlers}
          />
        </div>
      )}

      {mountedTabs.has("bpo_npc") && (
        <div className={data.activeTab === "bpo_npc" ? "flex-1 min-h-0 flex flex-col" : "hidden"}>
          <BpoNpcSellersTab
            hangarId={data.hangarId}
            focusTypeId={bpoFocusTypeId}
            onConsumeFocusTypeId={() => setBpoFocusTypeId(null)}
          />
        </div>
      )}

      <StorageDialogs data={data} actions={actions} ai={ai} />
    </div>
  );
};
