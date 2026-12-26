/** 查询页各数据表的列配置。 */

import type { ColumnDef } from "@tanstack/react-table";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { fmtExact, fmtInt } from "../format";
import type {
  AllItemRow,
  FlatMaterialRow,
  LiveOrderRow,
  OpenOrderRow,
  RefineOutputRow,
  RefineResp,
} from "../types";

export const allItemCols: ColumnDef<AllItemRow, unknown>[] = [
  {
    id: "icon",
    header: "图标",
    size: 38,
    enableSorting: false,
    meta: { align: "center" },
    cell: (c) => {
      const r = c.row.original;
      return <ItemIcon typeId={r.type_id} url={r.icon_url} size={20} className="mx-auto" />;
    },
  },
  {
    id: "zh_name",
    header: "中文名",
    accessorKey: "zh_name",
    size: 170,
    meta: { stretch: true, tooltip: (r) => r.zh_name || r.en_name },
    cell: (c) => <span className="truncate block">{c.row.original.zh_name || c.row.original.en_name}</span>,
  },
  {
    id: "en_name",
    header: "English",
    accessorKey: "en_name",
    size: 180,
    meta: { tooltip: (r) => r.en_name },
  },
  {
    id: "buy_price",
    header: "买价",
    accessorKey: "buy_price",
    size: 105,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const v = Number(c.getValue() || 0);
      return <span className="tabular-nums text-[var(--accent-green)]">{v > 0 ? fmtExact(v) : "—"}</span>;
    },
  },
  {
    id: "sell_price",
    header: "卖价",
    accessorKey: "sell_price",
    size: 105,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const v = Number(c.getValue() || 0);
      return <span className="tabular-nums text-[var(--accent-red)]">{v > 0 ? fmtExact(v) : "—"}</span>;
    },
  },
  {
    id: "avg_price",
    header: "均价",
    accessorKey: "avg_price",
    size: 98,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const v = Number(c.getValue() || 0);
      return <span className="tabular-nums">{v > 0 ? fmtExact(v) : "—"}</span>;
    },
  },
  {
    id: "volume",
    header: "体积",
    accessorKey: "volume",
    size: 80,
    meta: { align: "right", numeric: true },
    cell: (c) => <span className="tabular-nums">{fmtExact(c.getValue() as number)}</span>,
  },
];

export const openOrderCols: ColumnDef<OpenOrderRow, unknown>[] = [
  {
    id: "name",
    header: "物品",
    accessorKey: "name",
    size: 110,
    meta: {
      stretch: true,
      tooltip: (r) => `${r.name} · ${r.position_detail}`,
    },
    cell: (c) => {
      const r = c.row.original;
      return (
        <div className={`flex items-center gap-1 min-w-0 ${r.is_not_first ? "text-[var(--accent-red)] font-medium" : ""}`}>
          {r.is_not_first && <span className="inline-block w-1 h-3.5 bg-[var(--accent-red)] shrink-0" />}
          <span className="truncate">{r.name}</span>
        </div>
      );
    },
  },
  {
    id: "position",
    header: "位次",
    accessorKey: "position_text",
    size: 72,
    meta: {
      align: "center",
      tooltip: (r) =>
        r.market_best_price !== null
          ? `${r.position_detail}（市场最优 ${fmtExact(r.market_best_price)}）`
          : r.position_detail,
    },
    cell: (c) => {
      const r = c.row.original;
      return (
        <span
          className={
            r.is_not_first
              ? "text-[var(--accent-red)] font-semibold"
              : r.position_status === "unknown"
              ? "text-[var(--text-secondary)]"
              : "text-[var(--text-primary)]"
          }
        >
          {r.position_text}
        </span>
      );
    },
  },
  {
    id: "price",
    header: "价格",
    accessorKey: "price",
    size: 96,
    meta: { align: "right", numeric: true },
    cell: (c) => (
      <span className={`tabular-nums ${c.row.original.is_not_first ? "text-[var(--accent-red)]" : ""}`}>
        {fmtExact(c.getValue() as number)}
      </span>
    ),
  },
  {
    id: "vol",
    header: "剩余/总量",
    size: 80,
    meta: { align: "right" },
    cell: (c) => {
      const r = c.row.original;
      return (
        <span className={`tabular-nums ${r.is_not_first ? "text-[var(--accent-red)]" : ""}`}>
          {fmtInt(r.volume_remain)}/{fmtInt(r.volume_total)}
        </span>
      );
    },
  },
  {
    id: "location_name",
    header: "位置",
    accessorKey: "location_name",
    size: 100,
    meta: { tooltip: (r) => r.location_name },
    cell: (c) => (
      <span className={`truncate block ${c.row.original.is_not_first ? "text-[var(--accent-red)]" : ""}`}>
        {String(c.getValue() ?? "—")}
      </span>
    ),
  },
  {
    id: "char_name",
    header: "角色",
    accessorKey: "char_name",
    size: 86,
    cell: (c) => (
      <span className={`truncate block ${c.row.original.is_not_first ? "text-[var(--accent-red)]" : ""}`}>
        {String(c.getValue() ?? "—")}
      </span>
    ),
  },
];

export const liveOrderCols: ColumnDef<LiveOrderRow, unknown>[] = [
  { id: "rank", header: "#", accessorKey: "rank", size: 34, meta: { align: "center", numeric: true } },
  {
    id: "price",
    header: "价格",
    accessorKey: "price",
    size: 108,
    meta: { align: "right", numeric: true },
    cell: (c) => <span className="tabular-nums">{fmtExact(c.getValue() as number)}</span>,
  },
  {
    id: "volume_remain",
    header: "数量",
    accessorKey: "volume_remain",
    size: 74,
    meta: { align: "right", numeric: true },
    cell: (c) => <span className="tabular-nums">{fmtInt(c.getValue() as number)}</span>,
  },
  {
    id: "location_name",
    header: "空间站",
    accessorKey: "location_name",
    size: 120,
    meta: { stretch: true, tooltip: (r) => r.location_name },
  },
];

export function createRefineCols(refineData: RefineResp | null): ColumnDef<RefineOutputRow, unknown>[] {
  return [
    { id: "name", header: "产出材料", accessorKey: "name", size: 110, meta: { stretch: true } },
    {
      id: "qty",
      header: "数量",
      accessorKey: "qty",
      size: 70,
      meta: { align: "right", numeric: true },
      cell: (c) => <span className="tabular-nums">{fmtExact(c.getValue() as number, 2)}</span>,
    },
    {
      id: "yield_pct",
      header: "产率",
      size: 62,
      meta: { align: "right" },
      cell: () => (
        <span className="tabular-nums text-[var(--text-secondary)]">
          {refineData ? `${refineData.yield_pct.toFixed(1)}%` : "—"}
        </span>
      ),
    },
    {
      id: "total",
      header: "价值 (ISK)",
      accessorKey: "total",
      size: 102,
      meta: { align: "right", numeric: true },
      cell: (c) => <span className="tabular-nums">{fmtExact(c.getValue() as number)}</span>,
    },
  ];
}

export const matCols: ColumnDef<FlatMaterialRow, unknown>[] = [
  { id: "name", header: "材料", accessorKey: "name", size: 140, meta: { stretch: true } },
  {
    id: "total_qty",
    header: "数量",
    accessorKey: "total_qty",
    size: 78,
    meta: { align: "right", numeric: true },
    cell: (c) => <span className="tabular-nums">{fmtInt(c.getValue() as number)}</span>,
  },
  {
    id: "buy_price",
    header: "买单价",
    accessorKey: "buy_price",
    size: 98,
    meta: { align: "right", numeric: true },
    cell: (c) => <span className="tabular-nums text-[var(--accent-green)]">{fmtExact(c.getValue() as number)}</span>,
  },
  {
    id: "sell_price",
    header: "卖单价",
    accessorKey: "sell_price",
    size: 98,
    meta: { align: "right", numeric: true },
    cell: (c) => <span className="tabular-nums text-[var(--accent-red)]">{fmtExact(c.getValue() as number)}</span>,
  },
  {
    id: "sell_total",
    header: "合计 (卖价)",
    accessorKey: "sell_total",
    size: 112,
    meta: { align: "right", numeric: true },
    cell: (c) => <span className="tabular-nums">{fmtExact(c.getValue() as number)}</span>,
  },
];
