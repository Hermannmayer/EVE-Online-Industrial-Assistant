/**
 * 合同主表列定义：拍卖 10 列 / 物品交换 12 列 / 运输 10 列（对齐 contract_models.py）。
 */

import type { ColumnDef } from "@tanstack/react-table";
import { fmtNum } from "../../../lib/api";
import { ContractItemCell } from "./ContractItemCell";
import {
  DASH,
  JUMP_STATUS_TEXT,
  contentCellText,
  fmtIskInt,
  fmtIskSigned,
  fmtPctSigned,
  fmtPlace,
  fmtRemaining,
  isValued,
  type ContractTabKey,
} from "../types";

const AUCTION_COLUMNS: ColumnDef<Record<string, unknown>, unknown>[] = [
  {
    header: "物品",
    id: "content",
    accessorFn: (r) => contentCellText(r),
    size: 230,
    meta: { align: "left", stretch: true },
    cell: (c) => <ContractItemCell row={c.row.original} />,
  },
  { header: "标题", accessorKey: "title", size: 150, cell: (c) => String(c.getValue() || DASH) },
  { header: "发布者", accessorKey: "issuer_name", size: 140, cell: (c) => String(c.getValue() || DASH) },
  { header: "一口价", accessorKey: "buyout", size: 125, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
  { header: "当前出价", accessorKey: "current_bid", size: 125, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
  {
    header: "内容物市价",
    accessorKey: "market_value",
    size: 130,
    meta: { numeric: true },
    cell: (c) => (isValued(c.row.original) ? fmtIskInt(c.getValue()) : DASH),
  },
  {
    header: "价差",
    accessorKey: "price_diff",
    size: 125,
    meta: { numeric: true },
    cell: (c) => {
      if (!isValued(c.row.original) || c.getValue() === null || c.getValue() === undefined) {
        return <span className="text-[var(--text-secondary)]">{DASH}</span>;
      }
      const v = Number(c.getValue());
      return <span className={v > 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>{fmtIskSigned(v)}</span>;
    },
  },
  {
    header: "价差%",
    accessorKey: "diff_pct",
    size: 82,
    meta: { numeric: true },
    cell: (c) => {
      if (!isValued(c.row.original) || c.getValue() === null || c.getValue() === undefined) {
        return <span className="text-[var(--text-secondary)]">{DASH}</span>;
      }
      const diff = Number(c.row.original.price_diff ?? 0);
      return <span className={diff > 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>{fmtPctSigned(c.getValue())}</span>;
    },
  },
  { header: "剩余", accessorKey: "remaining_seconds", size: 92, cell: (c) => fmtRemaining(c.getValue()) },
  {
    header: "地点",
    id: "place",
    accessorFn: (r) => fmtPlace(r.start_station, r.start_system, r.start_security),
    size: 230,
    cell: (c) => String(c.getValue() || "未知地点"),
  },
];

const ITEM_EXCHANGE_COLUMNS: ColumnDef<Record<string, unknown>, unknown>[] = [
  {
    header: "物品",
    id: "content",
    accessorFn: (r) => contentCellText(r),
    size: 230,
    meta: { align: "left", stretch: true },
    cell: (c) => <ContractItemCell row={c.row.original} />,
  },
  { header: "标题", accessorKey: "title", size: 150, cell: (c) => String(c.getValue() || DASH) },
  { header: "发布者", accessorKey: "issuer_name", size: 140, cell: (c) => String(c.getValue() || DASH) },
  { header: "合同价", accessorKey: "entry_cost", size: 125, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
  {
    header: "内容物市价",
    accessorKey: "market_value",
    size: 130,
    meta: { numeric: true },
    cell: (c) => (isValued(c.row.original) ? fmtIskInt(c.getValue()) : DASH),
  },
  {
    header: "价差",
    accessorKey: "price_diff",
    size: 125,
    meta: { numeric: true },
    cell: (c) => {
      if (!isValued(c.row.original) || c.getValue() === null || c.getValue() === undefined) {
        return <span className="text-[var(--text-secondary)]">{DASH}</span>;
      }
      const v = Number(c.getValue());
      return <span className={v > 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>{fmtIskSigned(v)}</span>;
    },
  },
  {
    header: "价差%",
    accessorKey: "diff_pct",
    size: 82,
    meta: { numeric: true },
    cell: (c) => {
      if (!isValued(c.row.original) || c.getValue() === null || c.getValue() === undefined) {
        return <span className="text-[var(--text-secondary)]">{DASH}</span>;
      }
      const diff = Number(c.row.original.price_diff ?? 0);
      return <span className={diff > 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>{fmtPctSigned(c.getValue())}</span>;
    },
  },
  {
    header: "蓝图",
    accessorKey: "has_blueprint",
    size: 52,
    meta: { align: "center" },
    cell: (c) => (c.getValue() ? "是" : ""),
  },
  {
    header: "蓝图市价",
    accessorKey: "blueprint_value",
    size: 120,
    meta: { numeric: true },
    cell: (c) => (c.row.original.has_blueprint && isValued(c.row.original) ? fmtIskInt(c.getValue()) : DASH),
  },
  {
    header: "制造利润",
    accessorKey: "manufacturing_profit",
    size: 120,
    meta: { numeric: true },
    cell: (c) => (c.row.original.has_blueprint && isValued(c.row.original) ? fmtIskInt(c.getValue()) : DASH),
  },
  { header: "剩余", accessorKey: "remaining_seconds", size: 92, cell: (c) => fmtRemaining(c.getValue()) },
  {
    header: "地点",
    id: "place",
    accessorFn: (r) => fmtPlace(r.start_station, r.start_system, r.start_security),
    size: 230,
    cell: (c) => String(c.getValue() || "未知地点"),
  },
];

const COURIER_COLUMNS: ColumnDef<Record<string, unknown>, unknown>[] = [
  { header: "发布者", accessorKey: "issuer_name", size: 140, cell: (c) => String(c.getValue() || DASH) },
  {
    header: "起点",
    id: "start_place",
    accessorFn: (r) => fmtPlace(r.start_station, r.start_system, r.start_security),
    size: 190,
    meta: { stretch: true },
    cell: (c) => String(c.getValue() || "未知地点"),
  },
  {
    header: "终点",
    id: "end_place",
    accessorFn: (r) => fmtPlace(r.end_station, r.end_system, r.end_security),
    size: 190,
    meta: { stretch: true },
    cell: (c) => String(c.getValue() || "未知地点"),
  },
  {
    header: "跳数",
    accessorKey: "jumps",
    size: 86,
    meta: { numeric: true },
    cell: (c) => {
      const j = c.getValue();
      if (j !== null && j !== undefined) return String(j);
      const status = String(c.row.original.jumps_status ?? "");
      return <span className="text-[var(--text-secondary)]">{JUMP_STATUS_TEXT[status] ?? DASH}</span>;
    },
  },
  {
    header: "方数",
    accessorKey: "volume_m3",
    size: 92,
    meta: { numeric: true },
    cell: (c) => {
      const v = Number(c.getValue() ?? c.row.original.volume ?? 0);
      return v ? fmtNum(v, 1) : DASH;
    },
  },
  { header: "报酬", accessorKey: "reward", size: 125, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
  { header: "抵押", accessorKey: "collateral", size: 125, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
  { header: "每跳 ISK", accessorKey: "isk_per_jump", size: 112, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
  { header: "每方每跳 ISK", accessorKey: "isk_per_jump_m3", size: 120, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
  { header: "剩余", accessorKey: "remaining_seconds", size: 92, cell: (c) => fmtRemaining(c.getValue()) },
];

export const MAIN_COLUMNS: Record<ContractTabKey, ColumnDef<Record<string, unknown>, unknown>[]> = {
  auction: AUCTION_COLUMNS,
  item_exchange: ITEM_EXCHANGE_COLUMNS,
  courier: COURIER_COLUMNS,
};
