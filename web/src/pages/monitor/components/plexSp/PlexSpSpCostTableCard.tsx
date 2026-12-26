/** SP 获取成本阶梯表卡片。 */

import React from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import { RhineCard } from "../../../../components/ui/RhineControls";
import { RhineDataTable } from "../../../../components/table/RhineDataTable";
import type { SpCostRow } from "../../types/plexSp";

interface PlexSpSpCostTableCardProps {
  spCostRows: SpCostRow[];
  spCostColumns: ColumnDef<SpCostRow, unknown>[];
}

export const PlexSpSpCostTableCard: React.FC<PlexSpSpCostTableCardProps> = ({ spCostRows, spCostColumns }) => {
  const { t } = useTranslation();
  return (
    <RhineCard
      title={t("monitor.plex.spCostTableTitle", { total: spCostRows.length })}
      className="shrink-0 min-h-[260px]"
    >
      <div className="h-[280px]">
        <RhineDataTable
          data={spCostRows}
          columns={spCostColumns}
          persistKey="pulse_sp_cost_table"
          initialSorting={[{ id: "isk_per_10k_sp", desc: false }]}
          emptyText={t("monitor.plex.spCostEmpty")}
          getRowId={(row, idx) => `${row.method}-${idx}`}
        />
      </div>
    </RhineCard>
  );
};
