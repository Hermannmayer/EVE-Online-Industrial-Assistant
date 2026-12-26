/**
 * 机库管理表 10 列定义（严格对齐 InvTableModel._HEADERS 与 inventory_bridge.itemColumns）。
 */

import type { ColumnDef } from "@tanstack/react-table";
import { fmtNum } from "../../../lib/api";
import { itemDisplayName, PRICE_UNRELIABLE_TIP, type InventoryItemRow } from "../types";
import { EveIconCell } from "./EveIconCell";

export const ITEM_COLUMNS: ColumnDef<InventoryItemRow, unknown>[] = [
  {
    id: "icon",
    header: "图标",
    enableSorting: false,
    size: 40,
    meta: { align: "center" },
    cell: (c) => <EveIconCell typeId={c.row.original.type_id} size={26} />,
  },
  {
    id: "name",
    header: "名称",
    accessorFn: (r) => itemDisplayName(r),
    size: 240,
    meta: { align: "left", stretch: true },
    cell: (c) => <span className="text-[var(--text-bright)]">{String(c.getValue())}</span>,
  },
  {
    id: "quantity",
    header: "库存数量",
    accessorKey: "quantity",
    size: 92,
    meta: { align: "right", numeric: true },
    cell: (c) => <span className="tabular-nums">{fmtNum(Number(c.getValue() ?? 0))}</span>,
  },
  {
    id: "cost_price",
    header: "单个成本记录",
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
    header: "规划占用",
    accessorKey: "plan_usage",
    size: 84,
    meta: { align: "right", numeric: true, tooltip: () => "待启动计划预留" },
    cell: (c) => {
      const v = Number(c.getValue() ?? 0);
      return <span className="tabular-nums">{v > 0 ? fmtNum(v) : "0"}</span>;
    },
  },
  {
    id: "plan_remain",
    header: "规划剩余",
    accessorFn: (r) => r.plan_remain ?? r.quantity,
    size: 84,
    meta: { align: "right", numeric: true },
    cell: (c) => <span className="tabular-nums">{fmtNum(Number(c.getValue() ?? 0))}</span>,
  },
  {
    id: "gap",
    header: "缺口",
    accessorFn: (r) => Math.max(0, Number(r.plan_usage || 0) - Number(r.quantity || 0)),
    size: 84,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const gap = Number(c.getValue() ?? 0);
      return gap > 0 ? (
        <span className="tabular-nums font-medium text-[var(--accent-red)]">缺 {fmtNum(gap)}</span>
      ) : (
        <span className="text-[var(--text-secondary)]">-</span>
      );
    },
  },
  {
    id: "locked_isk",
    header: "占用资金",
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
    header: "按卖单总价值",
    accessorFn: (r) => (r.sell_price !== null ? Number(r.quantity || 0) * Number(r.sell_price || 0) : 0),
    size: 122,
    meta: {
      align: "right",
      numeric: true,
      tooltip: (r) => (r.price_credible === false ? r.price_tip || PRICE_UNRELIABLE_TIP : ""),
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
          title={unreliable ? row.price_tip || PRICE_UNRELIABLE_TIP : undefined}
        >
          {fmtNum(total, 0)}
        </span>
      );
    },
  },
  {
    id: "price_credible",
    header: "估值可信",
    accessorFn: (r) => (r.price_credible === true ? 2 : r.price_credible === false ? 0 : 1),
    size: 102,
    meta: {
      align: "left",
      tooltip: (r) => (r.price_credible === false ? r.price_tip || PRICE_UNRELIABLE_TIP : ""),
    },
    cell: (c) => {
      const credible = c.row.original.price_credible;
      if (credible === null || credible === undefined) {
        return <span className="text-[var(--text-secondary)]">-</span>;
      }
      if (credible) return <span className="text-[var(--text-primary)]">可</span>;
      return (
        <span
          className="text-[var(--accent-orange)] font-medium"
          title={c.row.original.price_tip || PRICE_UNRELIABLE_TIP}
        >
          ⚠ 市价不可信
        </span>
      );
    },
  },
];
