/**
 * 机库管理 Tab：工具栏、库存表格与右键菜单接线。
 */

import React, { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { RhineDataTable } from "../../../components/table/RhineDataTable";
import type { HangarOption } from "../../../components/dialogs/StorageDialogs";
import { buildItemContextMenu, type ItemContextMenuHandlers } from "./contextMenus";
import { ItemsToolbar } from "./ItemsToolbar";
import { buildItemColumns } from "./itemColumns";
import type { ImportMode, InventoryItemRow, InventoryTotals } from "../types";

export interface ItemsTabProps {
  items: InventoryItemRow[];
  itemTotals: InventoryTotals;
  itemsLoading: boolean;
  hangars: HangarOption[];
  hasOtherHangars: boolean;
  onOpenImport: (mode: ImportMode) => void;
  onOpenWalletImport: () => void;
  onOpenEsiImport: () => void;
  onOpenCoverage: () => void;
  menuHandlers: ItemContextMenuHandlers;
}

export const ItemsTab: React.FC<ItemsTabProps> = ({
  items,
  itemTotals,
  itemsLoading,
  hangars,
  hasOtherHangars,
  onOpenImport,
  onOpenWalletImport,
  onOpenEsiImport,
  onOpenCoverage,
  menuHandlers,
}) => {
  const { t } = useTranslation();
  const columns = useMemo(() => buildItemColumns(t), [t]);

  return (
    <div className="flex-1 min-h-0 flex flex-col gap-2">
      <ItemsToolbar
        itemsLoading={itemsLoading}
        itemTotals={itemTotals}
        onOpenImport={onOpenImport}
        onOpenWalletImport={onOpenWalletImport}
        onOpenEsiImport={onOpenEsiImport}
        onOpenCoverage={onOpenCoverage}
      />

      <div className="flex-1 min-h-0 flex flex-col">
        <RhineDataTable<InventoryItemRow>
          data={items}
          columns={columns}
          persistKey="storage_items_v2"
          showSearchBar
          searchPlaceholder={t("storage.itemsTable.searchPlaceholder")}
          getRowId={(r) => String(r.id)}
          emptyText={
            itemsLoading ? t("storage.itemsTable.loading") : t("storage.itemsTable.empty")
          }
          getContextMenu={(row, selected) =>
            buildItemContextMenu(row, selected, hangars, hasOtherHangars, menuHandlers, t)
          }
        />
      </div>
    </div>
  );
};
