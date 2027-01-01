/** 查询页各数据表的列配置。 */

import type { ColumnDef } from "@tanstack/react-table";
import type { TFunction } from "i18next";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { InventoryAwarenessBadge } from "../../../components/commerce/InventoryAwarenessBadge";
import type { InventoryAwarenessEntry } from "../../../hooks/useInventoryAwareness";
import { fmtExact, fmtInt } from "../format";
import type {
  AllItemRow,
  FlatMaterialRow,
  LiveOrderRow,
  OpenOrderRow,
  RefineOutputRow,
  RefineResp,
} from "../types";

function fmtCompactIsk(val: number): string {
  const abs = Math.abs(val);
  if (abs >= 1_000_000_000) return `${(val / 1_000_000_000).toFixed(2)}B`;
  if (abs >= 1_000_000) return `${(val / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) return `${(val / 1_000).toFixed(0)}K`;
  return val.toFixed(0);
}

export const allItemCols = (
  t: TFunction,
  awarenessMap?: Record<number, InventoryAwarenessEntry>
): ColumnDef<AllItemRow, unknown>[] => [
  {
    id: "icon",
    header: t("query.columns.icon"),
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
    header: t("query.columns.zhName"),
    accessorKey: "zh_name",
    size: 170,
    meta: { stretch: true, tooltip: (r) => r.zh_name || r.en_name },
    cell: (c) => {
      const label = c.row.original.zh_name || c.row.original.en_name;
      return <span className="truncate block" title={label}>{label}</span>;
    },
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
    header: t("query.columns.buyPrice"),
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
    header: t("query.columns.sellPrice"),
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
    header: t("query.columns.avgPrice"),
    accessorKey: "avg_price",
    size: 98,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const v = Number(c.getValue() || 0);
      return <span className="tabular-nums">{v > 0 ? fmtExact(v) : "—"}</span>;
    },
  },
  {
    id: "spread_pct",
    header: t("query.columns.spreadPct"),
    accessorKey: "spread_pct",
    size: 76,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const raw = c.getValue();
      if (raw === null || raw === undefined) return <span className="text-[var(--text-secondary)]">—</span>;
      const v = Number(raw);
      const cls =
        v >= 10 ? "text-[var(--accent-green)]" : v < 0 ? "text-[var(--accent-red)]" : "text-[var(--text-primary)]";
      return <span className={`tabular-nums ${cls}`}>{v.toFixed(1)}%</span>;
    },
  },
  {
    id: "order_vol",
    header: t("query.columns.orderVol"),
    accessorFn: (r) => (r.buy_volume || 0) + (r.sell_volume || 0),
    size: 108,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const r = c.row.original;
      return (
        <span className="tabular-nums text-[var(--text-secondary)]">
          {fmtInt(r.buy_volume || 0)} / {fmtInt(r.sell_volume || 0)}
        </span>
      );
    },
  },
  {
    id: "daily_isk",
    header: t("query.columns.dailyIsk"),
    accessorKey: "daily_isk",
    size: 96,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const v = Number(c.getValue() || 0);
      return <span className="tabular-nums">{v > 0 ? fmtCompactIsk(v) : "—"}</span>;
    },
  },
  {
    id: "awareness",
    header: t("query.columns.awareness"),
    enableSorting: false,
    size: 118,
    meta: { align: "center" },
    cell: (c) => <InventoryAwarenessBadge entry={awarenessMap?.[c.row.original.type_id]} />,
  },
  {
    id: "volume",
    header: t("query.columns.volume"),
    accessorKey: "volume",
    size: 80,
    meta: { align: "right", numeric: true },
    cell: (c) => <span className="tabular-nums">{fmtExact(c.getValue() as number)}</span>,
  },
];

export const openOrderCols = (t: TFunction): ColumnDef<OpenOrderRow, unknown>[] => [
  {
    id: "name",
    header: t("query.columns.item"),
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
          <span className="truncate" title={r.name}>{r.name}</span>
        </div>
      );
    },
  },
  {
    id: "position",
    header: t("query.columns.position"),
    accessorKey: "position_text",
    size: 72,
    meta: {
      align: "center",
      tooltip: (r) =>
        r.market_best_price !== null
          ? t("query.columns.positionTooltip", {
              detail: r.position_detail,
              price: fmtExact(r.market_best_price),
            })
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
          title={r.position_text}
        >
          {r.position_text}
        </span>
      );
    },
  },
  {
    id: "price",
    header: t("query.columns.price"),
    accessorKey: "price",
    size: 96,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const priceLabel = fmtExact(c.getValue() as number);
      return (
        <span
          className={`tabular-nums ${c.row.original.is_not_first ? "text-[var(--accent-red)]" : ""}`}
          title={priceLabel}
        >
          {priceLabel}
        </span>
      );
    },
  },
  {
    id: "vol",
    header: t("query.columns.remainingTotal"),
    size: 80,
    meta: { align: "right" },
    cell: (c) => {
      const r = c.row.original;
      const volLabel = `${fmtInt(r.volume_remain)}/${fmtInt(r.volume_total)}`;
      return (
        <span
          className={`tabular-nums ${r.is_not_first ? "text-[var(--accent-red)]" : ""}`}
          title={volLabel}
        >
          {volLabel}
        </span>
      );
    },
  },
  {
    id: "location_name",
    header: t("query.columns.location"),
    accessorKey: "location_name",
    size: 100,
    meta: { tooltip: (r) => r.location_name },
    cell: (c) => (
      <span
        className={`truncate block ${c.row.original.is_not_first ? "text-[var(--accent-red)]" : ""}`}
        title={String(c.getValue() ?? "—")}
      >
        {String(c.getValue() ?? "—")}
      </span>
    ),
  },
  {
    id: "char_name",
    header: t("query.columns.character"),
    accessorKey: "char_name",
    size: 86,
    cell: (c) => (
      <span
        className={`truncate block ${c.row.original.is_not_first ? "text-[var(--accent-red)]" : ""}`}
        title={String(c.getValue() ?? "—")}
      >
        {String(c.getValue() ?? "—")}
      </span>
    ),
  },
];

export const liveOrderCols = (t: TFunction): ColumnDef<LiveOrderRow, unknown>[] => [
  { id: "rank", header: "#", accessorKey: "rank", size: 34, meta: { align: "center", numeric: true } },
  {
    id: "price",
    header: t("query.columns.price"),
    accessorKey: "price",
    size: 108,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const priceLabel = fmtExact(c.getValue() as number);
      return <span className="tabular-nums" title={priceLabel}>{priceLabel}</span>;
    },
  },
  {
    id: "volume_remain",
    header: t("query.columns.qty"),
    accessorKey: "volume_remain",
    size: 74,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const qtyLabel = fmtInt(c.getValue() as number);
      return <span className="tabular-nums" title={qtyLabel}>{qtyLabel}</span>;
    },
  },
  {
    id: "location_name",
    header: t("query.columns.station"),
    accessorKey: "location_name",
    size: 120,
    meta: { stretch: true, tooltip: (r) => r.location_name },
  },
];

export function createRefineCols(refineData: RefineResp | null, t: TFunction): ColumnDef<RefineOutputRow, unknown>[] {
  return [
    { id: "name", header: t("query.columns.refineOutputs"), accessorKey: "name", size: 110, meta: { stretch: true } },
    {
      id: "qty",
      header: t("query.columns.qty"),
      accessorKey: "qty",
      size: 70,
      meta: { align: "right", numeric: true },
      cell: (c) => <span className="tabular-nums">{fmtExact(c.getValue() as number, 2)}</span>,
    },
    {
      id: "yield_pct",
      header: t("query.columns.yield"),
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
      header: t("query.columns.valueIsk"),
      accessorKey: "total",
      size: 102,
      meta: { align: "right", numeric: true },
      cell: (c) => <span className="tabular-nums">{fmtExact(c.getValue() as number)}</span>,
    },
  ];
}

export const matCols = (t: TFunction): ColumnDef<FlatMaterialRow, unknown>[] => [
  { id: "name", header: t("query.columns.material"), accessorKey: "name", size: 140, meta: { stretch: true } },
  {
    id: "total_qty",
    header: t("query.columns.qty"),
    accessorKey: "total_qty",
    size: 78,
    meta: { align: "right", numeric: true },
    cell: (c) => <span className="tabular-nums">{fmtInt(c.getValue() as number)}</span>,
  },
  {
    id: "buy_price",
    header: t("query.columns.buyUnitPrice"),
    accessorKey: "buy_price",
    size: 98,
    meta: { align: "right", numeric: true },
    cell: (c) => <span className="tabular-nums text-[var(--accent-green)]">{fmtExact(c.getValue() as number)}</span>,
  },
  {
    id: "sell_price",
    header: t("query.columns.sellUnitPrice"),
    accessorKey: "sell_price",
    size: 98,
    meta: { align: "right", numeric: true },
    cell: (c) => <span className="tabular-nums text-[var(--accent-red)]">{fmtExact(c.getValue() as number)}</span>,
  },
  {
    id: "sell_total",
    header: t("query.columns.totalSell"),
    accessorKey: "sell_total",
    size: 112,
    meta: { align: "right", numeric: true },
    cell: (c) => <span className="tabular-nums">{fmtExact(c.getValue() as number)}</span>,
  },
];
