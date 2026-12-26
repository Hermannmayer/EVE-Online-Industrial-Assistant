/** 制造材料（BOM）表格的列定义构建。 */

import type { ColumnDef } from "@tanstack/react-table";
import type { TFunction } from "i18next";
import { fmtIsk, fmtNum } from "../../../../lib/api";
import type { BomRow } from "../../types/watchlist";
import { fmtPct, pctClass } from "./watchlistFormat";

export function buildBomColumns(t: TFunction): ColumnDef<BomRow, unknown>[] {
  return [
    {
      accessorKey: "name",
      header: t("monitor.watchlist.bom.material"),
      size: 190,
      meta: { stretch: true },
      cell: ({ row }) => (
        <span style={{ paddingLeft: `${row.original.indent || row.original.level * 12}px` }} className="inline-flex items-center gap-1">
          {row.original.level > 0 && <span className="text-[var(--text-secondary)]">└</span>}
          <span className="truncate">{row.original.name}</span>
        </span>
      ),
    },
    {
      accessorKey: "level",
      header: t("monitor.watchlist.bom.level"),
      size: 54,
      meta: { numeric: true },
      cell: ({ getValue }) => <span className="text-[var(--text-secondary)]">L{Number(getValue() ?? 0)}</span>,
    },
    {
      accessorKey: "qty",
      header: t("monitor.watchlist.bom.qty"),
      size: 76,
      meta: { numeric: true },
      cell: ({ getValue }) => fmtNum(Number(getValue() ?? 0), 2),
    },
    {
      accessorKey: "price",
      header: t("monitor.watchlist.bom.askPrice"),
      size: 96,
      meta: { numeric: true },
      cell: ({ getValue }) => fmtIsk(getValue() as number | null, 2),
    },
    {
      accessorKey: "price_30d_ago",
      header: t("monitor.watchlist.bom.price30dAgo"),
      size: 96,
      meta: { numeric: true },
      cell: ({ getValue }) => fmtIsk(getValue() as number | null, 2),
    },
    {
      accessorKey: "chg_30d_pct",
      header: t("monitor.watchlist.changePct"),
      size: 78,
      meta: { numeric: true },
      cell: ({ getValue }) => {
        const v = getValue() as number | null;
        return <span className={`font-medium ${pctClass(v)}`}>{fmtPct(v)}</span>;
      },
    },
  ];
}
