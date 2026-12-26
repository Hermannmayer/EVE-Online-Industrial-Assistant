/**
 * 蓝图管理表 14 列定义（严格对齐 BlueprintTableModel._HEADERS 与 inventory_bridge.blueprintColumns）。
 */

import type { ColumnDef } from "@tanstack/react-table";
import type { TFunction } from "i18next";
import { fmtNum } from "../../../lib/api";
import { bpDisplayName, formatMfgTime, type BlueprintRow } from "../types";
import { EveIconCell } from "./EveIconCell";

export const buildBlueprintColumns = (t: TFunction): ColumnDef<BlueprintRow, unknown>[] => [
  {
    id: "icon",
    header: t("storage.columns.icon"),
    accessorFn: (r) => r.product_type_id ?? 0,
    size: 36,
    meta: { align: "center" },
    cell: (c) => <EveIconCell typeId={c.row.original.product_type_id} size={20} />,
  },
  {
    id: "name",
    header: t("storage.columns.name"),
    accessorFn: (r) => bpDisplayName(r),
    size: 185,
    meta: { align: "left", stretch: true },
    cell: (c) => <span className="text-[var(--text-bright)]">{String(c.getValue())}</span>,
  },
  {
    id: "bp_type",
    header: t("storage.columns.type"),
    accessorFn: (r) =>
      r.is_bpo ? t("storage.blueprintType.bpo") : t("storage.blueprintType.bpc"),
    size: 112,
    meta: { align: "left" },
    cell: (c) => {
      const r = c.row.original;
      const base = r.is_bpo ? t("storage.blueprintType.bpo") : t("storage.blueprintType.bpc");
      const txt = r.occupied ? t("storage.blueprintType.occupied", { type: base }) : base;
      return (
        <span className={r.occupied ? "text-[var(--accent-orange)] font-medium" : ""}>{txt}</span>
      );
    },
  },
  {
    id: "me_level",
    header: t("storage.columns.meLevel"),
    accessorKey: "me_level",
    size: 70,
    meta: { align: "right", numeric: true },
    cell: (c) => <span className="tabular-nums">{String(c.getValue() ?? 0)}</span>,
  },
  {
    id: "te_level",
    header: t("storage.columns.teLevel"),
    accessorKey: "te_level",
    size: 70,
    meta: { align: "right", numeric: true },
    cell: (c) => <span className="tabular-nums">{String(c.getValue() ?? 0)}</span>,
  },
  {
    id: "product_name",
    header: t("storage.columns.productName"),
    accessorKey: "product_name",
    size: 140,
    meta: { align: "left" },
    cell: (c) => String(c.getValue() || "-"),
  },
  {
    id: "base_time",
    header: t("storage.columns.manufacturingTime"),
    accessorKey: "base_time",
    size: 92,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const r = c.row.original;
      return <span className="tabular-nums">{r.mfg_time_text || formatMfgTime(r.base_time)}</span>;
    },
  },
  {
    id: "runs",
    header: t("storage.columns.runs"),
    accessorFn: (r) => (r.is_bpo ? Number.POSITIVE_INFINITY : Number(r.runs || 0)),
    size: 76,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const r = c.row.original;
      return (
        <span className="tabular-nums">
          {r.is_bpo ? t("storage.columns.unlimited") : fmtNum(r.runs)}
        </span>
      );
    },
  },
  {
    id: "material_cost",
    header: t("storage.columns.materialCost"),
    accessorFn: (r) => r.material_cost ?? -1,
    size: 108,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const v = c.row.original.material_cost;
      return (
        <span className="tabular-nums">
          {v !== null && v !== undefined ? `${fmtNum(v, 0)} ISK` : "-"}
        </span>
      );
    },
  },
  {
    id: "revenue",
    header: t("storage.columns.salesRevenue"),
    accessorFn: (r) => r.revenue ?? -1,
    size: 108,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const v = c.row.original.revenue;
      return (
        <span className="tabular-nums">
          {v !== null && v !== undefined ? `${fmtNum(v, 0)} ISK` : "-"}
        </span>
      );
    },
  },
  {
    id: "profit_per_run",
    header: t("storage.columns.profitPerRun"),
    accessorFn: (r) => r.profit_per_run ?? Number.NEGATIVE_INFINITY,
    size: 116,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const v = c.row.original.profit_per_run;
      if (v === null || v === undefined) {
        return <span className="text-[var(--text-secondary)]">-</span>;
      }
      return (
        <span
          className={`tabular-nums font-medium ${
            v >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
          }`}
        >
          {`${fmtNum(v, 0)} ISK`}
        </span>
      );
    },
  },
  {
    id: "margin_pct",
    header: t("storage.columns.margin"),
    accessorFn: (r) => r.margin_pct ?? Number.NEGATIVE_INFINITY,
    size: 84,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const v = c.row.original.margin_pct;
      if (v === null || v === undefined) {
        return <span className="text-[var(--text-secondary)]">-</span>;
      }
      return (
        <span
          className={`tabular-nums font-medium ${
            v >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
          }`}
        >
          {`${v >= 0 ? "+" : ""}${v.toFixed(1)}%`}
        </span>
      );
    },
  },
  {
    id: "status_text",
    header: t("storage.columns.status"),
    accessorFn: (r) => r.status_text || r.status || "-",
    size: 136,
    meta: { align: "left" },
    cell: (c) => String(c.getValue()),
  },
  {
    id: "cost_per_run",
    header: t("storage.columns.blueprintCost"),
    accessorKey: "cost_per_run",
    size: 112,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const r = c.row.original;
      if (r.is_bpo || (r.tech_level_num !== 2 && r.tech_level_num !== 3)) {
        return <span className="text-[var(--text-secondary)]">—</span>;
      }
      return (
        <span className="tabular-nums">
          {r.cost_per_run > 0 ? `${fmtNum(r.cost_per_run, 0)} ISK` : "—"}
        </span>
      );
    },
  },
];
