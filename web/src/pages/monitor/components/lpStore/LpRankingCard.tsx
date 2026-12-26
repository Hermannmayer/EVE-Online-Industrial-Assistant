/** LP 商店兑换排行卡片的展示组件。 */

import React from "react";
import type { ColumnDef } from "@tanstack/react-table";
import type { TableContextItem } from "../../../../components/table/RhineDataTable";
import { RhineDataTable } from "../../../../components/table/RhineDataTable";
import { RhineCard } from "../../../../components/ui/RhineControls";
import type { LpRow } from "../../types/lpStore";

export interface LpRankingCardProps {
  rows: LpRow[];
  columns: ColumnDef<LpRow, unknown>[];
  emptyText: string;
  onRowClick: (row: LpRow) => void;
  onRowDoubleClick: (row: LpRow) => void;
  getContextMenu: (row: LpRow) => TableContextItem<LpRow>[];
}

export const LpRankingCard: React.FC<LpRankingCardProps> = ({
  rows,
  columns,
  emptyText,
  onRowClick,
  onRowDoubleClick,
  getContextMenu,
}) => (
  <RhineCard title="LP 兑换排行（12 列核心指标）" className="flex-1 min-h-[200px]">
    <RhineDataTable
      data={rows}
      columns={columns}
      persistKey="pulse_lp_store_table"
      initialSorting={[{ id: "isk_per_lp", desc: true }]}
      emptyText={emptyText}
      getRowId={(row) => `${row.offer_id}-${row.corp_id}-${row.type_id}`}
      onRowClick={onRowClick}
      onRowDoubleClick={onRowDoubleClick}
      getContextMenu={getContextMenu}
    />
  </RhineCard>
);
