/**
 * 仓库管理页表格右键菜单构造：只接收数据与回调，不直接访问状态或副作用。
 */

import type { TFunction } from "i18next";
import type { TableContextItem } from "../../../components/table/RhineDataTable";
import {
  getHangarDisplayLabel,
  type BlueprintPlanActivity,
  type HangarOption,
} from "../../../components/dialogs/StorageDialogs";
import type { BlueprintEditMode, BlueprintRow, InventoryItemRow } from "../types";

export interface ItemContextMenuHandlers {
  onEditQty: (row: InventoryItemRow) => void;
  onBatchCost: (rows: InventoryItemRow[]) => void;
  onDelete: (rows: InventoryItemRow[]) => void;
  onMove: (rows: InventoryItemRow[], hangarId: number) => void;
  onPickFromOther: () => void;
  onCopyNames: (rows: InventoryItemRow[]) => void;
  onCopyTypeIds: (rows: InventoryItemRow[]) => void;
  onCopyMultibuy: (rows: InventoryItemRow[]) => void;
  onSendToEstimate: (rows: InventoryItemRow[]) => void;
  onViewDetails: (row: InventoryItemRow) => void;
  onOpenMarketInGame: (row: InventoryItemRow) => void;
  onAddWatchlist: (row: InventoryItemRow) => void;
  onAskAi: (row: InventoryItemRow) => void;
}

export interface BlueprintContextMenuHandlers {
  onResearch: (row: BlueprintRow) => void;
  onFindBpoNpcSeller?: (blueprintTypeId: number) => void;
  onCopyNames: (rows: BlueprintRow[]) => void;
  onCopyTypeIds: (rows: BlueprintRow[]) => void;
  onSendToEstimate: (rows: BlueprintRow[]) => void;
  onDelete: (rows: BlueprintRow[]) => void;
  onEdit: (rows: BlueprintRow[], mode: BlueprintEditMode) => void;
  onAutoFillCost: (rows: BlueprintRow[]) => void;
  onAddToPlan: (row: BlueprintRow, activity: BlueprintPlanActivity) => void;
  onBatchAddToManufacturingPlan: (rows: BlueprintRow[]) => void;
}

/** 除当前机库外还有其它机库时，在右键菜单末尾追加「从其他机库移入…」。 */
export function buildItemContextMenu(
  row: InventoryItemRow,
  selected: InventoryItemRow[],
  hangars: HangarOption[],
  hasOtherHangars: boolean,
  handlers: ItemContextMenuHandlers,
  t: TFunction
): TableContextItem<InventoryItemRow>[] {
  const targetRows = selected.length > 0 ? selected : [row];
  const single = targetRows.length === 1;
  const moveTargets = hangars.filter((h) => targetRows.some((r) => r.hangar_id !== h.id));
  const moveEntries: TableContextItem<InventoryItemRow>[] =
    moveTargets.length > 0
      ? [
          {
            label:
              targetRows.length > 1
                ? t("storage.menus.item.moveTo", { count: targetRows.length })
                : t("storage.menus.item.moveToSingle"),
            icon: "warehouse",
            children: moveTargets.map((h) => ({
              label: getHangarDisplayLabel(h),
              onClick: () => handlers.onMove(targetRows, h.id),
            })),
          },
        ]
      : [];
  return [
    ...(single
      ? [
          {
            label: t("storage.menus.item.editQty"),
            icon: "wrench",
            onClick: () => handlers.onEditQty(row),
          },
        ]
      : []),
    {
      label:
        targetRows.length > 1
          ? t("storage.menus.item.editCost", { count: targetRows.length })
          : t("storage.menus.item.editCostSingle"),
      icon: "coins",
      onClick: () => handlers.onBatchCost(targetRows),
    },
    {
      label:
        targetRows.length > 1
          ? t("storage.menus.item.delete", { count: targetRows.length })
          : t("storage.menus.item.deleteSingle"),
      icon: "trash",
      danger: true,
      onClick: () => handlers.onDelete(targetRows),
    },
    ...moveEntries,
    ...(hasOtherHangars
      ? [
          {
            label: t("storage.menus.item.pickFromOther"),
            icon: "package",
            onClick: () => handlers.onPickFromOther(),
          },
        ]
      : []),
    { separator: true, label: "" },
    {
      label: targetRows.length > 1 ? t("storage.menus.item.sendToEstimate", { count: targetRows.length }) : t("storage.menus.item.sendToEstimateSingle"),
      icon: "coins",
      onClick: () => handlers.onSendToEstimate(targetRows),
    },
    ...(single
      ? [
          {
            label: t("storage.menus.item.viewDetails"),
            icon: "magnifying-glass",
            onClick: () => handlers.onViewDetails(row),
          },
          {
            label: t("storage.menus.item.openMarketInGame"),
            icon: "arrow-square-out",
            onClick: () => handlers.onOpenMarketInGame(row),
          },
        ]
      : []),
    {
      label: targetRows.length > 1 ? t("storage.menus.item.copyMultibuy", { count: targetRows.length }) : t("storage.menus.item.copyMultibuySingle"),
      icon: "copy",
      onClick: () => handlers.onCopyMultibuy(targetRows),
    },
    { separator: true, label: "" },
    {
      label: t("storage.menus.item.copyName"),
      icon: "copy",
      onClick: () => handlers.onCopyNames(targetRows),
    },
    {
      label: t("storage.menus.copyTypeId"),
      icon: "copy",
      onClick: () => handlers.onCopyTypeIds(targetRows),
    },
    ...(single
      ? [
          { separator: true, label: "" },
          {
            label: t("storage.menus.item.addWatchlist"),
            icon: "star",
            onClick: () => handlers.onAddWatchlist(row),
          },
          {
            label: t("storage.menus.item.askAi"),
            icon: "lightbulb",
            onClick: () => handlers.onAskAi(row),
          },
        ]
      : []),
  ];
}

/** 蓝图右键菜单：参数编辑、移动机库、自动填成本与四种规划入口。 */
export function buildBlueprintContextMenu(
  row: BlueprintRow,
  selected: BlueprintRow[],
  handlers: BlueprintContextMenuHandlers,
  t: TFunction
): TableContextItem<BlueprintRow>[] {
  const targetRows = selected.length > 0 ? selected : [row];
  const single = targetRows.length === 1;
  return [
    {
      label: t("storage.menus.blueprint.research"),
      onClick: () => handlers.onResearch(row),
    },
    ...(single && handlers.onFindBpoNpcSeller
      ? [
          {
            label: t("storage.menus.blueprint.findNpcSeller"),
            onClick: () => handlers.onFindBpoNpcSeller?.(row.blueprint_type_id || row.type_id),
          },
        ]
      : []),
    {
      label: t("storage.menus.blueprint.copyName"),
      onClick: () => handlers.onCopyNames(targetRows),
    },
    {
      label: t("storage.menus.copyTypeId"),
      onClick: () => handlers.onCopyTypeIds(targetRows),
    },
    { separator: true, label: "" },
    {
      label:
        targetRows.length > 1
          ? t("storage.menus.blueprint.deleteRow", { count: targetRows.length })
          : t("storage.menus.blueprint.deleteRowSingle"),
      danger: true,
      onClick: () => handlers.onDelete(targetRows),
    },
    { separator: true, label: "" },
    {
      label: t("storage.menus.blueprint.editHangar"),
      onClick: () => handlers.onEdit(targetRows, "hangar"),
    },
    {
      label: t("storage.menus.blueprint.editCost"),
      onClick: () => handlers.onEdit(targetRows, "cost"),
    },
    {
      label: t("storage.menus.blueprint.autoFillCost"),
      onClick: () => handlers.onAutoFillCost(targetRows),
    },
    { separator: true, label: "" },
    {
      label: single
        ? t("storage.menus.blueprint.batchAddToMfgSingle")
        : t("storage.menus.blueprint.batchAddToMfg", { count: targetRows.length }),
      icon: "factory",
      onClick: () => handlers.onBatchAddToManufacturingPlan(targetRows),
    },
    {
      label: targetRows.length > 1 ? t("storage.menus.blueprint.sendToEstimate", { count: targetRows.length }) : t("storage.menus.blueprint.sendToEstimateSingle"),
      icon: "coins",
      onClick: () => handlers.onSendToEstimate(targetRows),
    },
    ...(single
      ? [
          {
            label: t("storage.menus.blueprint.addToManufacturing"),
            onClick: () => handlers.onAddToPlan(row, "manufacturing"),
          },
        ]
      : []),
    {
      label: t("storage.menus.blueprint.addToCopy"),
      onClick: () => handlers.onAddToPlan(row, "copying"),
    },
    {
      label: t("storage.menus.blueprint.addToInvention"),
      onClick: () => handlers.onAddToPlan(row, "invention"),
    },
    {
      label: t("storage.menus.blueprint.addToResearch"),
      onClick: () => handlers.onAddToPlan(row, "research_material"),
    },
    { separator: true, label: "" },
    {
      label: t("storage.menus.blueprint.editLevels"),
      onClick: () => handlers.onEdit(targetRows, "levels"),
    },
    {
      label: t("storage.menus.blueprint.editRuns"),
      onClick: () => handlers.onEdit(targetRows, "runs"),
    },
    {
      label: t("storage.menus.blueprint.editAll"),
      onClick: () => handlers.onEdit(targetRows, "full"),
    },
  ];
}
