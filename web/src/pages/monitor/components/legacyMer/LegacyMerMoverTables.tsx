/** 经典 MER 面板的篮子成分、达标异动与全市场异动三张明细表。 */

import React from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { RhineButton, RhineCard } from "../../../../components/ui/RhineControls";
import { RhineDataTable, type TableContextItem } from "../../../../components/table/RhineDataTable";
import type { MerMemberRow, MerMoverRow, TableViewTab } from "../../types/legacyMer";
import { rowTid } from "./legacyMerFormat";

interface LegacyMerMoverTablesProps {
  tableTab: TableViewTab;
  onTableTabChange: (tab: TableViewTab) => void;
  members: MerMemberRow[];
  qualifiedMovers: MerMoverRow[];
  marketMovers: MerMoverRow[];
  memberColumns: ColumnDef<MerMemberRow, unknown>[];
  moverColumns: ColumnDef<MerMoverRow, unknown>[];
  memberContextMenu: (row: MerMemberRow) => TableContextItem<MerMemberRow>[];
  moverContextMenu: (row: MerMoverRow) => TableContextItem<MerMoverRow>[];
  onSelectRow: (row: MerMemberRow | MerMoverRow) => void;
}

export const LegacyMerMoverTables: React.FC<LegacyMerMoverTablesProps> = ({
  tableTab,
  onTableTabChange,
  members,
  qualifiedMovers,
  marketMovers,
  memberColumns,
  moverColumns,
  memberContextMenu,
  moverContextMenu,
  onSelectRow,
}) => (
  <RhineCard
    title="篮子成分与异动榜"
    extra={
      <div className="flex items-center gap-1 flex-wrap">
        <RhineButton
          size="compact"
          variant={tableTab === "members" ? "primary" : "default"}
          onClick={() => onTableTabChange("members")}
        >
          篮子成分 ({members.length})
        </RhineButton>
        <RhineButton
          size="compact"
          variant={tableTab === "qualified_movers" ? "primary" : "default"}
          onClick={() => onTableTabChange("qualified_movers")}
        >
          达标异动 ({qualifiedMovers.length})
        </RhineButton>
        <RhineButton
          size="compact"
          variant={tableTab === "market_movers" ? "primary" : "default"}
          onClick={() => onTableTabChange("market_movers")}
        >
          全市场异动 ({marketMovers.length})
        </RhineButton>
        <RhineButton
          size="compact"
          variant={tableTab === "all" ? "primary" : "default"}
          onClick={() => onTableTabChange("all")}
        >
          全部并列
        </RhineButton>
      </div>
    }
    className="shrink-0"
  >
    {tableTab === "all" ? (
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-2 p-2">
        <div className="h-[300px] border border-[var(--border)] rounded-[2px] flex flex-col min-h-0">
          <div className="px-2 py-1 border-b border-[var(--border)] text-[var(--text-secondary)] font-semibold" style={{ fontSize: "var(--fs-sm)" }}>
            篮子成分 ({members.length})
          </div>
          <div className="flex-1 min-h-0">
            <RhineDataTable
              data={members}
              columns={memberColumns}
              persistKey="pulse.mer.members"
              emptyText="没有成分行"
              getRowId={(r, i) => String(rowTid(r) || i)}
              getContextMenu={memberContextMenu}
            />
          </div>
        </div>
        <div className="h-[300px] border border-[var(--border)] rounded-[2px] flex flex-col min-h-0">
          <div className="px-2 py-1 border-b border-[var(--border)] text-[var(--text-secondary)] font-semibold" style={{ fontSize: "var(--fs-sm)" }}>
            达标异动 ({qualifiedMovers.length})
          </div>
          <div className="flex-1 min-h-0">
            <RhineDataTable
              data={qualifiedMovers}
              columns={moverColumns}
              persistKey="pulse.mer.qualified"
              emptyText="暂无合格成分异动"
              getRowId={(r, i) => String(rowTid(r) || i)}
              getContextMenu={moverContextMenu}
            />
          </div>
        </div>
        <div className="h-[300px] border border-[var(--border)] rounded-[2px] flex flex-col min-h-0">
          <div className="px-2 py-1 border-b border-[var(--border)] text-[var(--text-secondary)] font-semibold" style={{ fontSize: "var(--fs-sm)" }}>
            全市场异动 ({marketMovers.length})
          </div>
          <div className="flex-1 min-h-0">
            <RhineDataTable
              data={marketMovers}
              columns={moverColumns}
              persistKey="pulse.mer.market"
              emptyText="暂无全市场异动数据"
              getRowId={(r, i) => String(rowTid(r) || i)}
              getContextMenu={moverContextMenu}
            />
          </div>
        </div>
      </div>
    ) : (
      <div className="h-[320px]">
        {tableTab === "members" && (
          <RhineDataTable
            data={members}
            columns={memberColumns}
            persistKey="pulse.mer.members"
            showSearchBar
            searchPlaceholder="筛选篮子成分..."
            initialSorting={[{ id: "weight", desc: true }]}
            emptyText="没有成分行"
            getRowId={(r, i) => String(rowTid(r) || i)}
            onRowDoubleClick={onSelectRow}
            getContextMenu={memberContextMenu}
          />
        )}
        {tableTab === "qualified_movers" && (
          <RhineDataTable
            data={qualifiedMovers}
            columns={moverColumns}
            persistKey="pulse.mer.qualified"
            showSearchBar
            searchPlaceholder="筛选达标异动..."
            initialSorting={[{ id: "chg", desc: true }]}
            emptyText="暂无合格成分异动"
            getRowId={(r, i) => String(rowTid(r) || i)}
            onRowDoubleClick={onSelectRow}
            getContextMenu={moverContextMenu}
          />
        )}
        {tableTab === "market_movers" && (
          <RhineDataTable
            data={marketMovers}
            columns={moverColumns}
            persistKey="pulse.mer.market"
            showSearchBar
            searchPlaceholder="筛选全市场异动..."
            initialSorting={[{ id: "chg", desc: true }]}
            emptyText="暂无全市场异动数据"
            getRowId={(r, i) => String(rowTid(r) || i)}
            onRowDoubleClick={onSelectRow}
            getContextMenu={moverContextMenu}
          />
        )}
      </div>
    )}
  </RhineCard>
);
