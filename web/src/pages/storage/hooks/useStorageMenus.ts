/**
 * 仓库管理页右键菜单回调 Hook：复制内容、物品详情跳转与 AI 上下文推送。
 */

import { useTranslation } from "react-i18next";
import { copyToClipboard, formatBlueprintGameName } from "../../../lib/desktop";
import { apiSend, fmtNum } from "../../../lib/api";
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

export function useStorageMenus(
  actions: StorageActions,
  options?: { onFindBpoNpcSeller?: (blueprintTypeId: number) => void }
): StorageMenuHandlers {
  const { t } = useTranslation();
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

  const handleCopyItemMultibuy = (rows: InventoryItemRow[]) => {
    const text = rows
      .map((r) => `${itemDisplayName(r)}\t${Math.max(1, Math.round(Number(r.quantity || 1)))}`)
      .join("\n");
    void copyToClipboard(text);
    pushToast(t("storage.toasts.multibuyCopiedTitle"), t("storage.toasts.multibuyCopiedMsg", { count: rows.length }), "success");
  };

  const handleSendItemsToEstimate = (rows: InventoryItemRow[]) => {
    const text = rows
      .map((r) => `${itemDisplayName(r)}\t${Math.max(1, Math.round(Number(r.quantity || 1)))}`)
      .join("\n");
    if (!text) return;
    window.sessionStorage.setItem("eve_pending_estimate_text", text);
    setNav("estimate");
  };

  const handleViewItemDetails = (row: InventoryItemRow) => {
    window.sessionStorage.setItem("eve_pending_query_type_id", String(row.type_id));
    setNav("query");
  };

  const handleOpenMarketInGame = (row: InventoryItemRow) => {
    const name = itemDisplayName(row);
    void apiSend<{ ok?: boolean; message?: string; error?: string }>(
      "POST",
      "/api/query/open-market-in-game",
      { type_id: row.type_id }
    )
      .then((res) => {
        pushToast(
          res.ok === false ? t("storage.toasts.openMarketFailed") : t("storage.toasts.openMarketSent"),
          res.message || res.error || `${name} (#${row.type_id})`,
          res.ok === false ? "warning" : "success"
        );
      })
      .catch((err) => {
        pushToast(t("storage.toasts.openMarketFailed"), String(err), "error");
      });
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
      t("storage.ai.itemPrompt", {
        name,
        id: row.type_id,
        cost: fmtNum(row.cost_price, 2),
        quantity: fmtNum(row.quantity),
      })
    );
  };

  const handleCopyBlueprintNames = (rows: BlueprintRow[]) => {
    const text = rows.map((r) => formatBlueprintGameName(bpDisplayName(r))).join("\n");
    void copyToClipboard(text);
    pushToast(
      t("storage.toasts.copiedBlueprintNames"),
      rows.length === 1
        ? text
        : t("storage.toasts.copiedBlueprintNamesMsg", { count: rows.length }),
      "success"
    );
  };

  const handleCopyBlueprintTypeIds = (rows: BlueprintRow[]) => {
    void copyToClipboard(rows.map((r) => String(r.blueprint_type_id)).join("\n"));
  };

  const handleSendBlueprintsToEstimate = (rows: BlueprintRow[]) => {
    const text = rows
      .map((r) => {
        const name = r.product_name || bpDisplayName(r);
        const qty = Math.max(1, Math.round(Number(r.product_quantity || 1)));
        return `${name}\t${qty}`;
      })
      .join("\n");
    if (!text) return;
    window.sessionStorage.setItem("eve_pending_estimate_text", text);
    setNav("estimate");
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
      onCopyMultibuy: handleCopyItemMultibuy,
      onSendToEstimate: handleSendItemsToEstimate,
      onViewDetails: handleViewItemDetails,
      onOpenMarketInGame: handleOpenMarketInGame,
      onAddWatchlist: actions.handleAddWatchlist,
      onAskAi: handleAskAiAboutItem,
    },
    blueprintMenuHandlers: {
      onResearch: actions.setResearchTarget,
      onFindBpoNpcSeller: options?.onFindBpoNpcSeller,
      onCopyNames: handleCopyBlueprintNames,
      onCopyTypeIds: handleCopyBlueprintTypeIds,
      onSendToEstimate: handleSendBlueprintsToEstimate,
      onDelete: actions.handleDeleteBlueprints,
      onEdit: actions.openBpEdit,
      onAutoFillCost: actions.handleAutoFillCost,
      onAddToPlan: actions.openBlueprintPlan,
      onBatchAddToManufacturingPlan: actions.handleBatchAddToManufacturingPlan,
    },
  };
}
