/** 市场脉搏板块全量行情表侧栏。 */

import React from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { RhineButton, RhineCard, RhineSearchField } from "../../../../components/ui/RhineControls";
import { RhineDataTable, type TableContextItem } from "../../../../components/table/RhineDataTable";
import type { CatalogRow } from "../../types/pulse";

export const PulseCatalogPanel: React.FC<{
  roleFilter: "product" | "material";
  catalogQuery: string;
  catalogRows: CatalogRow[];
  catalogColumns: ColumnDef<CatalogRow, unknown>[];
  catalogLoading: boolean;
  onCatalogQueryChange: (q: string) => void;
  onDebouncedSearch: (q: string) => void;
  onRoleSwitch: (nextRole: "product" | "material") => void;
  onRowClick: (row: CatalogRow) => void;
  getContextMenu: (row: CatalogRow, selected: CatalogRow[]) => TableContextItem<CatalogRow>[];
}> = ({
  roleFilter,
  catalogQuery,
  catalogRows,
  catalogColumns,
  catalogLoading,
  onCatalogQueryChange,
  onDebouncedSearch,
  onRoleSwitch,
  onRowClick,
  getContextMenu,
}) => (
  <div className="w-full xl:w-[596px] shrink-0 h-[380px] xl:h-auto xl:relative min-h-0">
    <RhineCard
      title="板块全量行情表"
      className="h-full xl:absolute xl:inset-0"
      extra={
        <span className="text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-sm)" }}>
          {catalogRows.length} 条
        </span>
      }
    >
      <div className="h-full flex flex-col gap-1.5 p-2 min-h-0">
        <div className="shrink-0 flex items-center gap-1.5">
          <RhineButton
            size="compact"
            variant={roleFilter === "product" ? "primary" : "default"}
            onClick={() => onRoleSwitch("product")}
          >
            成品
          </RhineButton>
          <RhineButton
            size="compact"
            variant={roleFilter === "material" ? "primary" : "default"}
            onClick={() => onRoleSwitch("material")}
          >
            上游原料
          </RhineButton>
          <RhineSearchField
            value={catalogQuery}
            onChange={onCatalogQueryChange}
            onDebouncedChange={onDebouncedSearch}
            placeholder="搜舰船/装备/原料名称…"
            debounceMs={180}
            className="flex-1 min-w-0"
          />
        </div>

        <div className="flex-1 min-h-0 border border-[var(--border)]/60 rounded-[2px]">
          <RhineDataTable
            data={catalogRows}
            columns={catalogColumns}
            persistKey={`pulse_catalog_${roleFilter}`}
            emptyText={catalogLoading ? "加载目录中..." : "未找到匹配的物品"}
            onRowClick={onRowClick}
            getContextMenu={getContextMenu}
          />
        </div>
      </div>
    </RhineCard>
  </div>
);
