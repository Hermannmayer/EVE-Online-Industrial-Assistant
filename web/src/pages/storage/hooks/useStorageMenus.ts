/**
 * 仓库管理页右键菜单回调 Hook：复制内容、物品详情跳转与 AI 上下文推送。
 */

import { copyToClipboard, formatBlueprintGameName } from "../../../lib/desktop";
import { fmtNum } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";
import type {
  BlueprintContextMenuHandlers,
  ItemContextMenuHandlers,
} from "../components/contextMenus";
import {
  bpDisplayName,
  itemDisplayName,
  type BlueprintRow,
  type InventoryItemRow,
} from "../types";
import type { StorageActions } from "./useStorageActions";

export interface StorageMenuHandlers {
  itemMenuHandlers: ItemContextMenuHandlers;
  blueprintMenuHandlers: BlueprintContextMenuHandlers;
}

export function useStorageMenus(actions: StorageActions): StorageMenuHandlers {
  const askAi = useShellStore((s) => s.askAi);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);
  const pushToast = useShellStore((s) => s.pushToast);
  const setNav = useShellStore((s) => s.setNav);

  const handleEditQty = (row: InventoryItemRow) => {
    actions.setEditQtyRow(row);
    actions.setEditQtyVal(Number(row.quantity ?? 0));
  };

  const handleCopyItemNames = (rows: InventoryItemRow[]) => {
    void copyToClipboard(rows.map((r) => itemDisplayName(r)).join("\n"));
  };

  const handleCopyItemTypeIds = (rows: InventoryItemRow[]) => {
    void copyToClipboard(rows.map((r) => String(r.type_id)).join("\n"));
  };

  const handleViewItemDetails = (row: InventoryItemRow) => {
    void copyToClipboard(String(row.type_id));
    setNav("query");
    pushToast("已复制 Type ID", `请在物品查询页查看 ${itemDisplayName(row)} (${row.type_id})`, "info");
  };

  const handleAskAiAboutItem = (row: InventoryItemRow) => {
    const name = itemDisplayName(row);
    addAiContextPill({
      id: `item:${row.type_id}`,
      label: name,
      type: "item",
      data: { type_id: row.type_id, quantity: row.quantity, cost_price: row.cost_price },
    });
    askAi(
      `请帮我分析 ${name} (type_id=${row.type_id}) 的当前库存成本（${fmtNum(
        row.cost_price,
        2
      )} ISK，共 ${fmtNum(row.quantity)} 个）、近期市场行情与处理建议（留用、制造还是出售）。`
    );
  };

  const handleCopyBlueprintNames = (rows: BlueprintRow[]) => {
    const text = rows.map((r) => formatBlueprintGameName(bpDisplayName(r))).join("\n");
    void copyToClipboard(text);
    pushToast(
      "已复制蓝图名称",
      rows.length === 1 ? text : `已复制 ${rows.length} 个蓝图名称`,
      "success"
    );
  };

  const handleCopyBlueprintTypeIds = (rows: BlueprintRow[]) => {
    void copyToClipboard(rows.map((r) => String(r.blueprint_type_id)).join("\n"));
  };

  return {
    itemMenuHandlers: {
      onEditQty: handleEditQty,
      onBatchCost: actions.openBatchCost,
      onDelete: actions.handleDeleteItems,
      onMove: actions.handleMoveItems,
      onPickFromOther: () => actions.setPickSourceSelectOpen(true),
      onCopyNames: handleCopyItemNames,
      onCopyTypeIds: handleCopyItemTypeIds,
      onViewDetails: handleViewItemDetails,
      onAddWatchlist: actions.handleAddWatchlist,
      onAskAi: handleAskAiAboutItem,
    },
    blueprintMenuHandlers: {
      onResearch: actions.setResearchTarget,
      onCopyNames: handleCopyBlueprintNames,
      onCopyTypeIds: handleCopyBlueprintTypeIds,
      onDelete: actions.handleDeleteBlueprints,
      onEdit: actions.openBpEdit,
      onAutoFillCost: actions.handleAutoFillCost,
      onAddToPlan: actions.openBlueprintPlan,
      onBatchAddToManufacturingPlan: actions.handleBatchAddToManufacturingPlan,
    },
  };
}
