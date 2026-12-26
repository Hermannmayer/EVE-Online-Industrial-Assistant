/** 市场贸易套利页 12 列排行表与行操作菜单。 */

import React from "react";
import type { ColumnDef } from "@tanstack/react-table";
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
          { label: "加入贸易购物车", onClick: () => void onAddToCart(row) },
          { label: "加入关注列表", onClick: () => void onAddToWatchlist(row) },
          { label: "挂单建议 (1-tick)", onClick: () => void onOpenAdvice(row) },
          { separator: true, label: "" },
          { label: "复制物品名称", onClick: () => void copyToClipboard(row.z || row.name) },
          { label: "复制英文名称", onClick: () => void copyToClipboard(row.e || row.en_name || "") },
          { label: "复制 Type ID", onClick: () => void copyToClipboard(String(row.type_id ?? row.id)) },
        ]}
      />
    </div>
  );
};
