/**
 * 仓库管理页 StoragePage：共享机库切换、机库管理（10 列）与蓝图管理（14 列 + 双行价源 + 4 筛选器）
 * 双 Tab、全套右键多选菜单、剪贴板/钱包/蓝图导入审阅弹窗与底部可折叠 FAiDrawer 盘点摘要。
 */

import React from "react";
import { BlueprintsTab } from "./components/BlueprintsTab";
import { ItemsTab } from "./components/ItemsTab";
import { StorageDialogs } from "./components/StorageDialogs";
import { StorageDrawer } from "./components/StorageDrawer";
import { StorageHeader } from "./components/StorageHeader";
import { useStorageActions } from "./hooks/useStorageActions";
import { useStorageAi } from "./hooks/useStorageAi";
import { useStorageData } from "./hooks/useStorageData";
import { useStorageMenus } from "./hooks/useStorageMenus";

export const StoragePage: React.FC = () => {
  const data = useStorageData();
  const actions = useStorageActions(data);
  const menus = useStorageMenus(actions);
  const ai = useStorageAi(data);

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

      {data.activeTab === "items" && (
        <ItemsTab
          items={data.items}
          itemTotals={data.itemTotals}
          itemsLoading={data.itemsLoading}
          hangars={data.hangars}
          hasOtherHangars={data.otherHangarsForPick.length > 0}
          onOpenImport={actions.handleOpenImport}
          onOpenWalletImport={actions.openWalletImport}
          onOpenCoverage={actions.openCoverage}
          menuHandlers={menus.itemMenuHandlers}
        />
      )}

      {data.activeTab === "blueprints" && (
        <BlueprintsTab
          filteredBlueprints={data.filteredBlueprints}
          bpSummary={data.bpSummary}
          bpsLoading={data.bpsLoading}
          categories={data.categories}
          priceSettings={data.priceSettings}
          hangarId={data.hangarId}
          bpTypeFilter={data.bpTypeFilter}
          bpTechFilter={data.bpTechFilter}
          bpMarketGroupId={data.bpMarketGroupId}
          bpOnlyUnused={data.bpOnlyUnused}
          bpSearchInput={data.bpSearchInput}
          onTypeFilterChange={data.setBpTypeFilter}
          onTechFilterChange={data.setBpTechFilter}
          onMarketGroupChange={data.setBpMarketGroupId}
          onOnlyUnusedChange={data.setBpOnlyUnused}
          onSearchInputChange={data.setBpSearchInput}
          onPriceSettingsChange={data.handlePriceSettingsChange}
          onOpenImport={actions.openBpImport}
          onRefresh={actions.refreshBlueprints}
          onOpenClear={actions.openClearBp}
          onAutoFill={actions.handleAutoFillFiltered}
          menuHandlers={menus.blueprintMenuHandlers}
        />
      )}

      {/* 底部可折叠 AI 盘点抽屉 */}
      <StorageDrawer
        activeTab={data.activeTab}
        summary={data.drawerSummary}
        expanded={actions.drawerExpanded}
        busy={data.activeTab === "items" ? data.itemsLoading : data.bpsLoading}
        metrics={data.drawerMetrics}
        onToggle={actions.handleDrawerToggle}
        onRefresh={actions.handleDrawerRefresh}
        onPushToAi={ai.handlePushDrawerToAi}
      />

      <StorageDialogs data={data} actions={actions} ai={ai} />
    </div>
  );
};
