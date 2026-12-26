/**
 * 机库管理 Tab：工具栏、库存表格与右键菜单接线。
 */

import React from "react";
import { RhineDataTable } from "../../../components/table/RhineDataTable";
import type { HangarOption } from "../../../components/dialogs/StorageDialogs";
import { buildItemContextMenu, type ItemContextMenuHandlers } from "./contextMenus";
import { ItemsToolbar } from "./ItemsToolbar";
import { ITEM_COLUMNS } from "./itemColumns";
import type { ImportMode, InventoryItemRow, InventoryTotals } from "../types";

export interface ItemsTabProps {
  items: InventoryItemRow[];
  itemTotals: InventoryTotals;
  itemsLoading: boolean;
  hangars: HangarOption[];
  hasOtherHangars: boolean;
  onOpenImport: (mode: ImportMode) => void;
  onOpenWalletImport: () => void;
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
  onOpenCoverage,
  menuHandlers,
}) => {
  return (
    <div className="flex-1 min-h-0 flex flex-col gap-2">
      <ItemsToolbar
        itemsLoading={itemsLoading}
        itemTotals={itemTotals}
        onOpenImport={onOpenImport}
        onOpenWalletImport={onOpenWalletImport}
        onOpenCoverage={onOpenCoverage}
      />

      <div className="flex-1 min-h-0 flex flex-col">
        <RhineDataTable<InventoryItemRow>
          data={items}
          columns={ITEM_COLUMNS}
          persistKey="storage_items_v2"
          showSearchBar
          searchPlaceholder="搜索物品名称或 Type ID..."
          getRowId={(r) => String(r.id)}
          emptyText={itemsLoading ? "加载机库数据中..." : "暂无机库库存记录"}
          getContextMenu={(row, selected) =>
            buildItemContextMenu(row, selected, hangars, hasOtherHangars, menuHandlers)
          }
        />
      </div>
    </div>
  );
};
