/**
 * 蓝图管理 Tab：工具栏、筛选后的蓝图表格、右键菜单接线与底部统计。
 */

import React, { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { RhineDataTable } from "../../../components/table/RhineDataTable";
import { buildBlueprintContextMenu, type BlueprintContextMenuHandlers } from "./contextMenus";
import { BlueprintsToolbar } from "./BlueprintsToolbar";
import { buildBlueprintColumns } from "./blueprintColumns";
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
  bpOnlyProfitable: boolean;
  bpOnlyReady: boolean;
  bpSearchInput: string;
  onTypeFilterChange: (value: string) => void;
  onTechFilterChange: (value: string) => void;
  onMarketGroupChange: (value: number | null) => void;
  onOnlyUnusedChange: (value: boolean) => void;
  onOnlyProfitableChange: (value: boolean) => void;
  onOnlyReadyChange: (value: boolean) => void;
  onSearchInputChange: (value: string) => void;
  onPriceSettingsChange: (patch: Partial<PriceSettings>) => void;
  onOpenImport: () => void;
  onOpenEsiImport: () => void;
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
  bpOnlyProfitable,
  bpOnlyReady,
  bpSearchInput,
  onTypeFilterChange,
  onTechFilterChange,
  onMarketGroupChange,
  onOnlyUnusedChange,
  onOnlyProfitableChange,
  onOnlyReadyChange,
  onSearchInputChange,
  onPriceSettingsChange,
  onOpenImport,
  onOpenEsiImport,
  onRefresh,
  onOpenClear,
  onAutoFill,
  menuHandlers,
}) => {
  const { t } = useTranslation();
  const columns = useMemo(() => buildBlueprintColumns(t), [t]);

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
        bpOnlyProfitable={bpOnlyProfitable}
        bpOnlyReady={bpOnlyReady}
        bpSearchInput={bpSearchInput}
        onTypeFilterChange={onTypeFilterChange}
        onTechFilterChange={onTechFilterChange}
        onMarketGroupChange={onMarketGroupChange}
        onOnlyUnusedChange={onOnlyUnusedChange}
        onOnlyProfitableChange={onOnlyProfitableChange}
        onOnlyReadyChange={onOnlyReadyChange}
        onSearchInputChange={onSearchInputChange}
        onPriceSettingsChange={onPriceSettingsChange}
        onOpenImport={onOpenImport}
        onOpenEsiImport={onOpenEsiImport}
        onRefresh={onRefresh}
        onOpenClear={onOpenClear}
        onAutoFill={onAutoFill}
      />

      <div className="flex-1 min-h-0 flex flex-col">
        <RhineDataTable<BlueprintRow>
          data={filteredBlueprints}
          columns={columns}
          persistKey="storage_blueprints_v2"
          getRowId={(r) => String(r.id)}
          emptyText={
            bpsLoading ? t("storage.blueprintsTable.loading") : t("storage.blueprintsTable.empty")
          }
          getContextMenu={(row, selected) =>
            buildBlueprintContextMenu(row, selected, menuHandlers, t)
          }
        />
      </div>

      <div
        style={{ fontSize: "var(--fs-sm)" }}
        className="shrink-0 flex items-center justify-between px-1 text-[var(--text-secondary)] tabular-nums"
      >
        <span>
          {t("storage.blueprintsTable.stats", {
            shown: filteredBlueprints.length,
            total: bpSummary.total,
            bpo: bpSummary.bpo,
            bpc: bpSummary.bpc,
            unused: bpSummary.unused,
          })}
        </span>
        <span>{t("storage.blueprintsTable.hint")}</span>
      </div>
    </div>
  );
};
