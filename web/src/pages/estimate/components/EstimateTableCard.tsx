/** 估价表格卡片：承载 8 列表格、行双击编辑数量与完整右键菜单。 */

import React from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import type { TFunction } from "i18next";
import { RhineCard } from "../../../components/ui/RhineControls";
import { RhineDataTable, type TableContextItem } from "../../../components/table/RhineDataTable";
import { apiSend } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";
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

function buildRowContextMenu(
  row: EstimateRow,
  props: EstimateTableCardProps,
  t: TFunction
): TableContextItem<EstimateRow>[] {
  return [
    {
      label: t("estimate.contextMenu.viewDetail"),
      disabled: !row.matched || !row.type_id,
      onClick: () => props.onJumpDetail(row),
    },
    {
      label: t("estimate.contextMenu.openMarketInGame"),
      disabled: !row.matched || !row.type_id,
      onClick: () => {
        if (!row.type_id) return;
        const pushToast = useShellStore.getState().pushToast;
        void apiSend("POST", "/api/query/open-market-in-game", { type_id: row.type_id })
          .then(() => {
            pushToast(t("estimate.toasts.openMarketSentTitle"), t("estimate.toasts.openMarketSentMsg", { name: row.name }), "success");
          })
          .catch((err) => {
            pushToast(t("estimate.toasts.openMarketFailTitle"), String(err), "error");
          });
      },
    },
    {
      label: t("estimate.contextMenu.addWatchlist"),
      disabled: !row.matched || !row.type_id,
      onClick: () => void props.onAddToWatchlist(row),
    },
    { separator: true, label: "" },
    {
      label: t("estimate.contextMenu.editQty"),
      onClick: () => props.onStartQtyEdit(row),
    },
    {
      label: t("estimate.contextMenu.doubleQty"),
      onClick: () => props.onUpdateRow(row.row_index, (r) => ({ ...r, qty: r.qty * 2 }), false),
    },
    {
      label: t("estimate.contextMenu.editBlueprint"),
      disabled: !row.matched,
      onClick: () => props.onOpenBpDialog(row),
    },
    {
      label:
        row.custom_price !== null
          ? t("estimate.contextMenu.editCustomPrice")
          : t("estimate.contextMenu.setCustomPrice"),
      disabled: !row.matched,
      onClick: () => props.onOpenPriceDialog(row),
    },
    ...(row.custom_price !== null
      ? [
          {
            label: t("estimate.contextMenu.restoreMarketPrice"),
            onClick: () => props.onUpdateRow(row.row_index, (r) => ({ ...r, custom_price: null }), false),
          },
        ]
      : []),
    {
      label: row.selected ? t("estimate.contextMenu.deselectRow") : t("estimate.contextMenu.selectRow"),
      disabled: !row.matched,
      onClick: () => props.onUpdateRow(row.row_index, (r) => ({ ...r, selected: !r.selected }), false),
    },
    { separator: true, label: "" },
    { label: t("estimate.contextMenu.copyName"), onClick: () => props.onCopyName(row.name) },
    ...(row.type_id
      ? [{ label: t("estimate.contextMenu.copyTypeId"), onClick: () => props.onCopyTypeId(row.type_id as number) }]
      : []),
    {
      label: t("estimate.contextMenu.copyRowDetail"),
      onClick: () => props.onCopyRowDetail(row),
    },
    { separator: true, label: "" },
    {
      label: t("estimate.contextMenu.deleteRow"),
      danger: true,
      onClick: () => props.onRemoveRow(row.row_index),
    },
    {
      label: t("estimate.contextMenu.clearTable"),
      danger: true,
      onClick: () => props.onClearAll(),
    },
  ];
}

export function EstimateTableCard(props: EstimateTableCardProps) {
  const { rows, columns } = props;
  const { t } = useTranslation();
  return (
    <RhineCard className="flex-1 min-h-0" rhineFrame>
      <RhineDataTable
        data={rows}
        columns={columns}
        persistKey="estimate_table_v3"
        rowHeight={36}
        getRowId={(r) => String(r.row_index)}
        emptyText={t("estimate.empty.tableV2")}
        onRowDoubleClick={(row, _index, columnId) => {
          if (columnId === "qty") {
            props.onStartQtyEdit(row);
          }
        }}
        getContextMenu={(row) => buildRowContextMenu(row, props, t)}
      />
    </RhineCard>
  );
}
