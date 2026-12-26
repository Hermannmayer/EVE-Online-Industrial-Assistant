/** 经典 MER 面板的篮子成分、达标异动与全市场异动三张明细表。 */

import React from "react";
import { useTranslation } from "react-i18next";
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
}) => {
  const { t } = useTranslation();
  return (
    <RhineCard
      title={t("monitor.mer.tablesTitle")}
      extra={
        <div className="flex items-center gap-1 flex-wrap">
          <RhineButton
            size="compact"
            variant={tableTab === "members" ? "primary" : "default"}
            onClick={() => onTableTabChange("members")}
          >
            {t("monitor.mer.basketMembers", { count: members.length })}
          </RhineButton>
          <RhineButton
            size="compact"
            variant={tableTab === "qualified_movers" ? "primary" : "default"}
            onClick={() => onTableTabChange("qualified_movers")}
          >
            {t("monitor.mer.qualifiedMovers", { count: qualifiedMovers.length })}
          </RhineButton>
          <RhineButton
            size="compact"
            variant={tableTab === "market_movers" ? "primary" : "default"}
            onClick={() => onTableTabChange("market_movers")}
          >
            {t("monitor.mer.marketMovers", { count: marketMovers.length })}
          </RhineButton>
          <RhineButton
            size="compact"
            variant={tableTab === "all" ? "primary" : "default"}
            onClick={() => onTableTabChange("all")}
          >
            {t("monitor.mer.allSideBySide")}
          </RhineButton>
        </div>
      }
      className="shrink-0"
    >
      {tableTab === "all" ? (
        <div className="grid grid-cols-1 xl:grid-cols-3 gap-2 p-2">
          <div className="h-[300px] border border-[var(--border)] rounded-[2px] flex flex-col min-h-0">
            <div className="px-2 py-1 border-b border-[var(--border)] text-[var(--text-secondary)] font-semibold" style={{ fontSize: "var(--fs-sm)" }}>
              {t("monitor.mer.basketMembers", { count: members.length })}
            </div>
            <div className="flex-1 min-h-0">
              <RhineDataTable
                data={members}
                columns={memberColumns}
                persistKey="pulse.mer.members"
                emptyText={t("monitor.mer.noMemberRows")}
                getRowId={(r, i) => String(rowTid(r) || i)}
                getContextMenu={memberContextMenu}
              />
            </div>
          </div>
          <div className="h-[300px] border border-[var(--border)] rounded-[2px] flex flex-col min-h-0">
            <div className="px-2 py-1 border-b border-[var(--border)] text-[var(--text-secondary)] font-semibold" style={{ fontSize: "var(--fs-sm)" }}>
              {t("monitor.mer.qualifiedMovers", { count: qualifiedMovers.length })}
            </div>
            <div className="flex-1 min-h-0">
              <RhineDataTable
                data={qualifiedMovers}
                columns={moverColumns}
                persistKey="pulse.mer.qualified"
                emptyText={t("monitor.mer.noQualifiedMovers")}
                getRowId={(r, i) => String(rowTid(r) || i)}
                getContextMenu={moverContextMenu}
              />
            </div>
          </div>
          <div className="h-[300px] border border-[var(--border)] rounded-[2px] flex flex-col min-h-0">
            <div className="px-2 py-1 border-b border-[var(--border)] text-[var(--text-secondary)] font-semibold" style={{ fontSize: "var(--fs-sm)" }}>
              {t("monitor.mer.marketMovers", { count: marketMovers.length })}
            </div>
            <div className="flex-1 min-h-0">
              <RhineDataTable
                data={marketMovers}
                columns={moverColumns}
                persistKey="pulse.mer.market"
                emptyText={t("monitor.mer.noMarketMovers")}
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
              searchPlaceholder={t("monitor.mer.filterMembers")}
              initialSorting={[{ id: "weight", desc: true }]}
              emptyText={t("monitor.mer.noMemberRows")}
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
              searchPlaceholder={t("monitor.mer.filterQualifiedMovers")}
              initialSorting={[{ id: "chg", desc: true }]}
              emptyText={t("monitor.mer.noQualifiedMovers")}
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
              searchPlaceholder={t("monitor.mer.filterMarketMovers")}
              initialSorting={[{ id: "chg", desc: true }]}
              emptyText={t("monitor.mer.noMarketMovers")}
              getRowId={(r, i) => String(rowTid(r) || i)}
              onRowDoubleClick={onSelectRow}
              getContextMenu={moverContextMenu}
            />
          )}
        </div>
      )}
    </RhineCard>
  );
};
