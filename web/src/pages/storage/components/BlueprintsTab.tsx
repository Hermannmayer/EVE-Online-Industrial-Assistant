/**
 * 蓝图管理 Tab：工具栏、筛选后的蓝图表格、右键菜单接线与底部统计。
 */

import React from "react";
import { RhineDataTable } from "../../../components/table/RhineDataTable";
import { buildBlueprintContextMenu, type BlueprintContextMenuHandlers } from "./contextMenus";
import { BlueprintsToolbar } from "./BlueprintsToolbar";
import { BLUEPRINT_COLUMNS } from "./blueprintColumns";
import type {
  BlueprintRow,
  BlueprintSummary,
  MarketCategory,
  PriceSettings,
} from "../types";

export interface BlueprintsTabProps {
  filteredBlueprints: BlueprintRow[];
  bpSummary: BlueprintSummary;
  bpsLoading: boolean;
  categories: MarketCategory[];
  priceSettings: PriceSettings;
  hangarId: number | null;
  bpTypeFilter: string;
  bpTechFilter: string;
  bpMarketGroupId: number | null;
  bpOnlyUnused: boolean;
  bpSearchInput: string;
  onTypeFilterChange: (value: string) => void;
  onTechFilterChange: (value: string) => void;
  onMarketGroupChange: (value: number | null) => void;
  onOnlyUnusedChange: (value: boolean) => void;
  onSearchInputChange: (value: string) => void;
  onPriceSettingsChange: (patch: Partial<PriceSettings>) => void;
  onOpenImport: () => void;
  onRefresh: () => void;
  onOpenClear: () => void;
  onAutoFill: () => void;
  menuHandlers: BlueprintContextMenuHandlers;
}

export const BlueprintsTab: React.FC<BlueprintsTabProps> = ({
  filteredBlueprints,
  bpSummary,
  bpsLoading,
  categories,
  priceSettings,
  hangarId,
  bpTypeFilter,
  bpTechFilter,
  bpMarketGroupId,
  bpOnlyUnused,
  bpSearchInput,
  onTypeFilterChange,
  onTechFilterChange,
  onMarketGroupChange,
  onOnlyUnusedChange,
  onSearchInputChange,
  onPriceSettingsChange,
  onOpenImport,
  onRefresh,
  onOpenClear,
  onAutoFill,
  menuHandlers,
}) => {
  return (
    <div className="flex-1 min-h-0 flex flex-col gap-2">
      <BlueprintsToolbar
        hangarId={hangarId}
        bpSummary={bpSummary}
        bpsLoading={bpsLoading}
        categories={categories}
        priceSettings={priceSettings}
        bpTypeFilter={bpTypeFilter}
        bpTechFilter={bpTechFilter}
        bpMarketGroupId={bpMarketGroupId}
        bpOnlyUnused={bpOnlyUnused}
        bpSearchInput={bpSearchInput}
        onTypeFilterChange={onTypeFilterChange}
        onTechFilterChange={onTechFilterChange}
        onMarketGroupChange={onMarketGroupChange}
        onOnlyUnusedChange={onOnlyUnusedChange}
        onSearchInputChange={onSearchInputChange}
        onPriceSettingsChange={onPriceSettingsChange}
        onOpenImport={onOpenImport}
        onRefresh={onRefresh}
        onOpenClear={onOpenClear}
        onAutoFill={onAutoFill}
      />

      <div className="flex-1 min-h-0 flex flex-col">
        <RhineDataTable<BlueprintRow>
          data={filteredBlueprints}
          columns={BLUEPRINT_COLUMNS}
          persistKey="storage_blueprints_v2"
          getRowId={(r) => String(r.id)}
          emptyText={bpsLoading ? "加载蓝图数据中..." : "暂无蓝图记录"}
          getContextMenu={(row, selected) =>
            buildBlueprintContextMenu(row, selected, menuHandlers)
          }
        />
      </div>

      <div
        style={{ fontSize: "var(--fs-sm)" }}
        className="shrink-0 flex items-center justify-between px-1 text-[var(--text-secondary)] tabular-nums"
      >
        <span>
          当前显示 {filteredBlueprints.length} / {bpSummary.total} 张（BPO {bpSummary.bpo} · BPC {bpSummary.bpc} ·
          从未使用 {bpSummary.unused}）
        </span>
        <span>右键蓝图可批量修改参数、移动机库、自动填充成本或加入规划</span>
      </div>
    </div>
  );
};
