/**
 * 仓库管理页表格右键菜单构造：只接收数据与回调，不直接访问状态或副作用。
 */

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
  onViewDetails: (row: InventoryItemRow) => void;
  onAddWatchlist: (row: InventoryItemRow) => void;
  onAskAi: (row: InventoryItemRow) => void;
}

export interface BlueprintContextMenuHandlers {
  onResearch: (row: BlueprintRow) => void;
  onCopyNames: (rows: BlueprintRow[]) => void;
  onCopyTypeIds: (rows: BlueprintRow[]) => void;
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
  handlers: ItemContextMenuHandlers
): TableContextItem<InventoryItemRow>[] {
  const targetRows = selected.length > 0 ? selected : [row];
  const single = targetRows.length === 1;
  const moveTargets = hangars.filter((h) => targetRows.some((r) => r.hangar_id !== h.id));
  const moveEntries: TableContextItem<InventoryItemRow>[] =
    moveTargets.length > 0
      ? [
          {
            label: targetRows.length > 1 ? `移动到 (${targetRows.length} 项)` : "移动到",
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
            label: "编辑数量",
            icon: "wrench",
            onClick: () => handlers.onEditQty(row),
          },
        ]
      : []),
    {
      label: targetRows.length > 1 ? `编辑成本价 (${targetRows.length} 项)` : "编辑成本价",
      icon: "coins",
      onClick: () => handlers.onBatchCost(targetRows),
    },
    {
      label: targetRows.length > 1 ? `删除 (${targetRows.length})` : "删除",
      icon: "trash",
      danger: true,
      onClick: () => handlers.onDelete(targetRows),
    },
    ...moveEntries,
    ...(hasOtherHangars
      ? [
          {
            label: "从其他机库移入…",
            icon: "package",
            onClick: () => handlers.onPickFromOther(),
          },
        ]
      : []),
    { separator: true, label: "" },
    {
      label: "复制名称",
      icon: "copy",
      onClick: () => handlers.onCopyNames(targetRows),
    },
    {
      label: "复制 Type ID",
      icon: "copy",
      onClick: () => handlers.onCopyTypeIds(targetRows),
    },
    ...(single
      ? [
          { separator: true, label: "" },
          {
            label: "查看物品详情",
            icon: "magnifying-glass",
            onClick: () => handlers.onViewDetails(row),
          },
          {
            label: "加入关注",
            icon: "star",
            onClick: () => handlers.onAddWatchlist(row),
          },
          {
            label: "问 AI 分析此物品",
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
  handlers: BlueprintContextMenuHandlers
): TableContextItem<BlueprintRow>[] {
  const targetRows = selected.length > 0 ? selected : [row];
  const single = targetRows.length === 1;
  return [
    {
      label: "研究分析",
      onClick: () => handlers.onResearch(row),
    },
    {
      label: "复制蓝图名称",
      onClick: () => handlers.onCopyNames(targetRows),
    },
    {
      label: "复制 Type ID",
      onClick: () => handlers.onCopyTypeIds(targetRows),
    },
    { separator: true, label: "" },
    {
      label: targetRows.length > 1 ? `删除行 (${targetRows.length})` : "删除行",
      danger: true,
      onClick: () => handlers.onDelete(targetRows),
    },
    { separator: true, label: "" },
    {
      label: "修改蓝图所在机库",
      onClick: () => handlers.onEdit(targetRows, "hangar"),
    },
    {
      label: "修改蓝图每流程成本",
      onClick: () => handlers.onEdit(targetRows, "cost"),
    },
    {
      label: "自动填写每流程成本(T2/T3发明)",
      onClick: () => handlers.onAutoFillCost(targetRows),
    },
    { separator: true, label: "" },
    {
      label: single ? "加入制造业规划" : `批量加入制造业规划 (${targetRows.length})`,
      onClick: () =>
        single
          ? handlers.onAddToPlan(row, "manufacturing")
          : handlers.onBatchAddToManufacturingPlan(targetRows),
    },
    {
      label: "加入拷贝规划",
      onClick: () => handlers.onAddToPlan(row, "copying"),
    },
    {
      label: "加入发明规划",
      onClick: () => handlers.onAddToPlan(row, "invention"),
    },
    {
      label: "加入效率研究规划",
      onClick: () => handlers.onAddToPlan(row, "research_material"),
    },
    { separator: true, label: "" },
    {
      label: "修改蓝图等级 (ME/TE)",
      onClick: () => handlers.onEdit(targetRows, "levels"),
    },
    {
      label: "修改流程数",
      onClick: () => handlers.onEdit(targetRows, "runs"),
    },
    {
      label: "编辑全部蓝图参数…",
      onClick: () => handlers.onEdit(targetRows, "full"),
    },
  ];
}
