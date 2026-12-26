/** 制造材料（BOM）表格的列定义构建。 */

import type { ColumnDef } from "@tanstack/react-table";
import { fmtIsk, fmtNum } from "../../../../lib/api";
import type { BomRow } from "../../types/watchlist";
import { fmtPct, pctClass } from "./watchlistFormat";

export function buildBomColumns(): ColumnDef<BomRow, unknown>[] {
  return [
    {
      accessorKey: "name",
      header: "材料",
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
      header: "层级",
      size: 54,
      meta: { numeric: true },
      cell: ({ getValue }) => <span className="text-[var(--text-secondary)]">L{Number(getValue() ?? 0)}</span>,
    },
    {
      accessorKey: "qty",
      header: "数量",
      size: 76,
      meta: { numeric: true },
      cell: ({ getValue }) => fmtNum(Number(getValue() ?? 0), 2),
    },
    {
      accessorKey: "price",
      header: "挂单价",
      size: 96,
      meta: { numeric: true },
      cell: ({ getValue }) => fmtIsk(getValue() as number | null, 2),
    },
    {
      accessorKey: "price_30d_ago",
      header: "30天前",
      size: 96,
      meta: { numeric: true },
      cell: ({ getValue }) => fmtIsk(getValue() as number | null, 2),
    },
    {
      accessorKey: "chg_30d_pct",
      header: "涨跌%",
      size: 78,
      meta: { numeric: true },
      cell: ({ getValue }) => {
        const v = getValue() as number | null;
        return <span className={`font-medium ${pctClass(v)}`}>{fmtPct(v)}</span>;
      },
    },
  ];
}
