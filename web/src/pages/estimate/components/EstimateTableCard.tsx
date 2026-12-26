/** 估价表格卡片：承载 8 列表格、行双击编辑数量与完整右键菜单。 */

import React from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { RhineCard } from "../../../components/ui/RhineControls";
import { RhineDataTable, type TableContextItem } from "../../../components/table/RhineDataTable";
import type { EstimateRow } from "../types";

export interface EstimateTableCardProps {
  rows: EstimateRow[];
  columns: ColumnDef<EstimateRow, unknown>[];
  onStartQtyEdit: (row: EstimateRow) => void;
  onJumpDetail: (row: EstimateRow) => void;
  onAddToWatchlist: (row: EstimateRow) => void;
  onUpdateRow: (rowIndex: number, updater: (row: EstimateRow) => EstimateRow, refreshPrices?: boolean) => void;
  onOpenBpDialog: (row: EstimateRow) => void;
  onOpenPriceDialog: (row: EstimateRow) => void;
  onRemoveRow: (rowIndex: number) => void;
  onClearAll: () => void;
  onCopyName: (name: string) => void;
  onCopyTypeId: (typeId: number) => void;
  onCopyRowDetail: (row: EstimateRow) => void;
}

function buildRowContextMenu(row: EstimateRow, props: EstimateTableCardProps): TableContextItem<EstimateRow>[] {
  return [
    {
      label: "查看物品详情",
      disabled: !row.matched || !row.type_id,
      onClick: () => props.onJumpDetail(row),
    },
    {
      label: "加入市场关注",
      disabled: !row.matched || !row.type_id,
      onClick: () => void props.onAddToWatchlist(row),
    },
    { separator: true, label: "" },
    {
      label: "修改数量",
      onClick: () => props.onStartQtyEdit(row),
    },
    {
      label: "数量翻倍 (×2)",
      onClick: () => props.onUpdateRow(row.row_index, (r) => ({ ...r, qty: r.qty * 2 }), false),
    },
    {
      label: "修改蓝图 (ME/TE)",
      disabled: !row.matched,
      onClick: () => props.onOpenBpDialog(row),
    },
    {
      label: row.custom_price !== null ? "修改自定义单价" : "设置自定义单价",
      disabled: !row.matched,
      onClick: () => props.onOpenPriceDialog(row),
    },
    ...(row.custom_price !== null
      ? [
          {
            label: "恢复市场单价",
            onClick: () => props.onUpdateRow(row.row_index, (r) => ({ ...r, custom_price: null }), false),
          },
        ]
      : []),
    {
      label: row.selected ? "取消勾选（不入库）" : "勾选此行（纳入入库）",
      disabled: !row.matched,
      onClick: () => props.onUpdateRow(row.row_index, (r) => ({ ...r, selected: !r.selected }), false),
    },
    { separator: true, label: "" },
    { label: "复制名称", onClick: () => props.onCopyName(row.name) },
    ...(row.type_id ? [{ label: "复制 Type ID", onClick: () => props.onCopyTypeId(row.type_id as number) }] : []),
    {
      label: "复制单行明细",
      onClick: () => props.onCopyRowDetail(row),
    },
    { separator: true, label: "" },
    {
      label: "删除条目",
      danger: true,
      onClick: () => props.onRemoveRow(row.row_index),
    },
    {
      label: "清空表格",
      danger: true,
      onClick: () => props.onClearAll(),
    },
  ];
}

export function EstimateTableCard(props: EstimateTableCardProps) {
  const { rows, columns } = props;
  return (
    <RhineCard className="flex-1 min-h-0" rhineFrame>
      <RhineDataTable
        data={rows}
        columns={columns}
        persistKey="estimate_table_v3"
        rowHeight={36}
        getRowId={(r) => String(r.row_index)}
        emptyText="从游戏内复制物品列表后点击「粘贴剪贴板」，或点击「手动粘贴」输入"
        onRowDoubleClick={(row, _index, columnId) => {
          if (columnId === "qty") {
            props.onStartQtyEdit(row);
          }
        }}
        getContextMenu={(row) => buildRowContextMenu(row, props)}
      />
    </RhineCard>
  );
}
