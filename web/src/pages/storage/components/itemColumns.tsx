/**
 * 机库管理表 10 列定义（严格对齐 InvTableModel._HEADERS 与 inventory_bridge.itemColumns）。
 */

import type { ColumnDef } from "@tanstack/react-table";
import type { TFunction } from "i18next";
import { fmtNum } from "../../../lib/api";
import { itemDisplayName, type InventoryItemRow } from "../types";
import { EveIconCell } from "./EveIconCell";

export const buildItemColumns = (t: TFunction): ColumnDef<InventoryItemRow, unknown>[] => [
  {
    id: "icon",
    header: t("storage.columns.icon"),
    enableSorting: false,
    size: 46,
    meta: { align: "center" },
    cell: (c) => <EveIconCell typeId={c.row.original.type_id} size={26} />,
  },
  {
    id: "name",
    header: t("storage.columns.name"),
    accessorFn: (r) => itemDisplayName(r),
    size: 240,
    meta: { align: "left", stretch: true },
    cell: (c) => <span className="text-[var(--text-bright)]">{String(c.getValue())}</span>,
  },
  {
    id: "quantity",
    header: t("storage.itemColumns.quantity"),
    accessorKey: "quantity",
    size: 78,
    meta: { align: "right", numeric: true },
    cell: (c) => <span className="tabular-nums">{fmtNum(Number(c.getValue() ?? 0))}</span>,
  },
  {
    id: "cost_price",
    header: t("storage.itemColumns.unitCost"),
    accessorKey: "cost_price",
    size: 112,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const v = Number(c.getValue() ?? 0);
      return <span className="tabular-nums">{v > 0 ? fmtNum(v, 2) : "-"}</span>;
    },
  },
  {
    id: "plan_usage",
    header: t("storage.itemColumns.planUsage"),
    accessorKey: "plan_usage",
    size: 84,
    meta: { align: "right", numeric: true, tooltip: () => t("storage.itemColumns.planUsageTip") },
    cell: (c) => {
      const v = Number(c.getValue() ?? 0);
      return <span className="tabular-nums">{v > 0 ? fmtNum(v) : "0"}</span>;
    },
  },
  {
    id: "plan_remain",
    header: t("storage.itemColumns.planRemain"),
    accessorFn: (r) => r.plan_remain ?? r.quantity,
    size: 84,
    meta: { align: "right", numeric: true },
    cell: (c) => <span className="tabular-nums">{fmtNum(Number(c.getValue() ?? 0))}</span>,
  },
  {
    id: "gap",
    header: t("storage.itemColumns.shortage"),
    accessorFn: (r) => Math.max(0, Number(r.plan_usage || 0) - Number(r.quantity || 0)),
    size: 84,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const gap = Number(c.getValue() ?? 0);
      return gap > 0 ? (
        <span className="tabular-nums font-medium text-[var(--accent-red)]">
          {t("storage.itemColumns.shortageValue", { qty: fmtNum(gap) })}
        </span>
      ) : (
        <span className="text-[var(--text-secondary)]">-</span>
      );
    },
  },
  {
    id: "locked_isk",
    header: t("storage.itemColumns.tiedCapital"),
    accessorFn: (r) => Number(r.cost_price || 0) * Number(r.quantity || 0),
    size: 112,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const v = Number(c.getValue() ?? 0);
      return <span className="tabular-nums">{v > 0 ? fmtNum(v, 0) : "-"}</span>;
    },
  },
  {
    id: "sell_total",
    header: t("storage.itemColumns.sellTotal"),
    accessorFn: (r) => (r.sell_price !== null ? Number(r.quantity || 0) * Number(r.sell_price || 0) : 0),
    size: 122,
    meta: {
      align: "right",
      numeric: true,
      tooltip: (r) => (r.price_credible === false ? t("storage.price.unreliableTip") : ""),
    },
    cell: (c) => {
      const row = c.row.original;
      if (row.sell_price === null || row.sell_price === undefined) {
        return <span className="text-[var(--text-secondary)]">-</span>;
      }
      const total = Number(row.quantity || 0) * Number(row.sell_price || 0);
      const unreliable = row.price_credible === false;
      return (
        <span
          className={`tabular-nums ${unreliable ? "text-[var(--accent-orange)] font-medium" : ""}`}
          title={unreliable ? t("storage.price.unreliableTip") : undefined}
        >
          {fmtNum(total, 0)}
        </span>
      );
    },
  },
  {
    id: "price_credible",
    header: t("storage.itemColumns.valuation"),
    accessorFn: (r) => (r.price_credible === true ? 2 : r.price_credible === false ? 0 : 1),
    size: 102,
    meta: {
      align: "left",
      tooltip: (r) => (r.price_credible === false ? t("storage.price.unreliableTip") : ""),
    },
    cell: (c) => {
      const credible = c.row.original.price_credible;
      if (credible === null || credible === undefined) {
        return <span className="text-[var(--text-secondary)]">-</span>;
      }
      if (credible) return <span className="text-[var(--text-primary)]">{t("storage.itemColumns.credible")}</span>;
      return (
        <span
          className="text-[var(--accent-orange)] font-medium"
          title={t("storage.price.unreliableTip")}
        >
          {t("storage.itemColumns.unreliable")}
        </span>
      );
    },
  },
];
