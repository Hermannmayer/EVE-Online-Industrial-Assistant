/** 市场贸易套利页 12 列排行表与行操作菜单。 */

import React from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { useTranslation } from "react-i18next";
import { RhineDataTable } from "../../../components/table/RhineDataTable";
import { copyToClipboard } from "../../../lib/desktop";
import type { TradeRow } from "../types";

interface TradeRankTableProps {
  rows: TradeRow[];
  columns: ColumnDef<TradeRow, unknown>[];
  emptyText: string;
  onAddToCart: (row: TradeRow) => void;
  onAddToWatchlist: (row: TradeRow) => void;
  onOpenAdvice: (row: TradeRow) => void;
}

export const TradeRankTable: React.FC<TradeRankTableProps> = ({
  rows,
  columns,
  emptyText,
  onAddToCart,
  onAddToWatchlist,
  onOpenAdvice,
}) => {
  const { t } = useTranslation();

  return (
    <div className="flex-1 min-w-0 min-h-0 border border-[var(--border)] rounded-[2px] overflow-hidden bg-[var(--bg-surface)]">
      <RhineDataTable
        data={rows}
        columns={columns}
        persistKey="trade_rank_v3"
        rowHeight={26}
        initialSorting={[{ id: "pm3", desc: true }]}
        getRowId={(r) => String(r.id ?? r.type_id)}
        emptyText={emptyText}
        onRowDoubleClick={(row) => void onAddToCart(row)}
        getContextMenu={(row) => [
          { label: t("trade.table.addToTradeCart"), onClick: () => void onAddToCart(row) },
          { label: t("trade.table.addToWatchlist"), onClick: () => void onAddToWatchlist(row) },
          { label: t("trade.table.orderAdvice"), onClick: () => void onOpenAdvice(row) },
          { separator: true, label: "" },
          { label: t("trade.table.copyItemName"), onClick: () => void copyToClipboard(row.z || row.name) },
          { label: t("trade.table.copyEnglishName"), onClick: () => void copyToClipboard(row.e || row.en_name || "") },
          { label: t("trade.table.copyTypeId"), onClick: () => void copyToClipboard(String(row.type_id ?? row.id)) },
        ]}
      />
    </div>
  );
};
