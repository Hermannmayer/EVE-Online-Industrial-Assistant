/** SP 获取成本阶梯表卡片。 */

import React from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { RhineCard } from "../../../../components/ui/RhineControls";
import { RhineDataTable } from "../../../../components/table/RhineDataTable";
import type { SpCostRow } from "../../types/plexSp";

interface PlexSpSpCostTableCardProps {
  spCostRows: SpCostRow[];
  spCostColumns: ColumnDef<SpCostRow, unknown>[];
}

export const PlexSpSpCostTableCard: React.FC<PlexSpSpCostTableCardProps> = ({ spCostRows, spCostColumns }) => {
  return (
    <RhineCard title={`SP 获取成本与加速器对照表（${spCostRows.length} 项）`} className="shrink-0 min-h-[260px]">
      <div className="h-[280px]">
        <RhineDataTable
          data={spCostRows}
          columns={spCostColumns}
          persistKey="pulse_sp_cost_table"
          initialSorting={[{ id: "isk_per_10k_sp", desc: false }]}
          emptyText="暂无 SP 成本数据，请先通过「数据同步」更新"
          getRowId={(row, idx) => `${row.method}-${idx}`}
        />
      </div>
    </RhineCard>
  );
};
