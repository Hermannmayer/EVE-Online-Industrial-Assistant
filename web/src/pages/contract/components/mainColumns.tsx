/**
 * 合同主表列定义：拍卖 10 列 / 物品交换 12 列 / 运输 10 列（对齐 contract_models.py）。
 */

import type { ColumnDef } from "@tanstack/react-table";
import type { TFunction } from "i18next";
import { fmtNum } from "../../../lib/api";
import { ContractItemCell } from "./ContractItemCell";
import {
  DASH,
  JUMP_STATUS_KEYS,
  contentCellText,
  fmtIskInt,
  fmtIskSigned,
  fmtPctSigned,
  fmtPlace,
  fmtRemaining,
  isValued,
  type ContractTabKey,
} from "../types";

const buildAuctionColumns = (t: TFunction): ColumnDef<Record<string, unknown>, unknown>[] => [
  {
    header: t("contract.columns.item"),
    id: "content",
    accessorFn: (r) => contentCellText(r),
    size: 230,
    meta: { align: "left", stretch: true },
    cell: (c) => <ContractItemCell row={c.row.original} />,
  },
  { header: t("contract.columns.title"), accessorKey: "title", size: 150, cell: (c) => String(c.getValue() || DASH) },
  { header: t("contract.columns.issuer"), accessorKey: "issuer_name", size: 140, cell: (c) => String(c.getValue() || DASH) },
  { header: t("contract.columns.buyout"), accessorKey: "buyout", size: 125, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
  { header: t("contract.columns.currentBid"), accessorKey: "current_bid", size: 125, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
  {
    header: t("contract.columns.marketValue"),
    accessorKey: "market_value",
    size: 130,
    meta: { numeric: true },
    cell: (c) => (isValued(c.row.original) ? fmtIskInt(c.getValue()) : DASH),
  },
  {
    header: t("contract.columns.priceDiff"),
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
    header: t("contract.columns.priceDiffPct"),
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
  { header: t("contract.columns.remaining"), accessorKey: "remaining_seconds", size: 92, cell: (c) => fmtRemaining(c.getValue(), t) },
  {
    header: t("contract.columns.location"),
    id: "place",
    accessorFn: (r) => fmtPlace(r.start_station, r.start_system, r.start_security, t),
    size: 230,
    cell: (c) => String(c.getValue() || t("contract.place.unknown")),
  },
];

const buildItemExchangeColumns = (t: TFunction): ColumnDef<Record<string, unknown>, unknown>[] => [
  {
    header: t("contract.columns.item"),
    id: "content",
    accessorFn: (r) => contentCellText(r),
    size: 230,
    meta: { align: "left", stretch: true },
    cell: (c) => <ContractItemCell row={c.row.original} />,
  },
  { header: t("contract.columns.title"), accessorKey: "title", size: 150, cell: (c) => String(c.getValue() || DASH) },
  { header: t("contract.columns.issuer"), accessorKey: "issuer_name", size: 140, cell: (c) => String(c.getValue() || DASH) },
  { header: t("contract.columns.contractPrice"), accessorKey: "entry_cost", size: 125, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
  {
    header: t("contract.columns.marketValue"),
    accessorKey: "market_value",
    size: 130,
    meta: { numeric: true },
    cell: (c) => (isValued(c.row.original) ? fmtIskInt(c.getValue()) : DASH),
  },
  {
    header: t("contract.columns.priceDiff"),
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
    header: t("contract.columns.priceDiffPct"),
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
    header: t("contract.columns.blueprint"),
    accessorKey: "has_blueprint",
    size: 52,
    meta: { align: "center" },
    cell: (c) => (c.getValue() ? t("contract.common.yes") : ""),
  },
  {
    header: t("contract.columns.blueprintValue"),
    accessorKey: "blueprint_value",
    size: 120,
    meta: { numeric: true },
    cell: (c) => (c.row.original.has_blueprint && isValued(c.row.original) ? fmtIskInt(c.getValue()) : DASH),
  },
  {
    header: t("contract.columns.manufacturingProfit"),
    accessorKey: "manufacturing_profit",
    size: 120,
    meta: { numeric: true },
    cell: (c) => (c.row.original.has_blueprint && isValued(c.row.original) ? fmtIskInt(c.getValue()) : DASH),
  },
  { header: t("contract.columns.remaining"), accessorKey: "remaining_seconds", size: 92, cell: (c) => fmtRemaining(c.getValue(), t) },
  {
    header: t("contract.columns.location"),
    id: "place",
    accessorFn: (r) => fmtPlace(r.start_station, r.start_system, r.start_security, t),
    size: 230,
    cell: (c) => String(c.getValue() || t("contract.place.unknown")),
  },
];

const buildCourierColumns = (t: TFunction): ColumnDef<Record<string, unknown>, unknown>[] => [
  { header: t("contract.columns.issuer"), accessorKey: "issuer_name", size: 140, cell: (c) => String(c.getValue() || DASH) },
  {
    header: t("contract.columns.origin"),
    id: "start_place",
    accessorFn: (r) => fmtPlace(r.start_station, r.start_system, r.start_security, t),
    size: 190,
    meta: { stretch: true },
    cell: (c) => String(c.getValue() || t("contract.place.unknown")),
  },
  {
    header: t("contract.columns.destination"),
    id: "end_place",
    accessorFn: (r) => fmtPlace(r.end_station, r.end_system, r.end_security, t),
    size: 190,
    meta: { stretch: true },
    cell: (c) => String(c.getValue() || t("contract.place.unknown")),
  },
  {
    header: t("contract.columns.jumps"),
    accessorKey: "jumps",
    size: 86,
    meta: { numeric: true },
    cell: (c) => {
      const j = c.getValue();
      if (j !== null && j !== undefined) return String(j);
      const status = String(c.row.original.jumps_status ?? "");
      const key = JUMP_STATUS_KEYS[status];
      return (
        <span className="text-[var(--text-secondary)]">
          {key === undefined ? DASH : key ? t(key) : ""}
        </span>
      );
    },
  },
  {
    header: t("contract.columns.volume"),
    accessorKey: "volume_m3",
    size: 92,
    meta: { numeric: true },
    cell: (c) => {
      const v = Number(c.getValue() ?? c.row.original.volume ?? 0);
      return v ? fmtNum(v, 1) : DASH;
    },
  },
  { header: t("contract.columns.reward"), accessorKey: "reward", size: 125, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
  { header: t("contract.columns.collateral"), accessorKey: "collateral", size: 125, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
  { header: t("contract.columns.iskPerJump"), accessorKey: "isk_per_jump", size: 112, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
  { header: t("contract.columns.iskPerJumpM3"), accessorKey: "isk_per_jump_m3", size: 120, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
  { header: t("contract.columns.remaining"), accessorKey: "remaining_seconds", size: 92, cell: (c) => fmtRemaining(c.getValue(), t) },
];

export function buildMainColumns(t: TFunction): Record<Exclude<ContractTabKey, "public_courier">, ColumnDef<Record<string, unknown>, unknown>[]> {
  return {
    auction: buildAuctionColumns(t),
    item_exchange: buildItemExchangeColumns(t),
    courier: buildCourierColumns(t),
  };
}
