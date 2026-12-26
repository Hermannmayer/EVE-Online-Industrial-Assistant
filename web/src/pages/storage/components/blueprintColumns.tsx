/**
 * 蓝图管理表 14 列定义（严格对齐 BlueprintTableModel._HEADERS 与 inventory_bridge.blueprintColumns）。
 */

import type { ColumnDef } from "@tanstack/react-table";
import { fmtNum } from "../../../lib/api";
import { bpDisplayName, formatMfgTime, type BlueprintRow } from "../types";
import { EveIconCell } from "./EveIconCell";

export const BLUEPRINT_COLUMNS: ColumnDef<BlueprintRow, unknown>[] = [
  {
    id: "icon",
    header: "图标",
    accessorFn: (r) => r.product_type_id ?? 0,
    size: 36,
    meta: { align: "center" },
    cell: (c) => <EveIconCell typeId={c.row.original.product_type_id} size={20} />,
  },
  {
    id: "name",
    header: "名称",
    accessorFn: (r) => bpDisplayName(r),
    size: 185,
    meta: { align: "left", stretch: true },
    cell: (c) => <span className="text-[var(--text-bright)]">{String(c.getValue())}</span>,
  },
  {
    id: "bp_type",
    header: "类型",
    accessorFn: (r) => (r.is_bpo ? "蓝图原图" : "蓝图拷贝"),
    size: 112,
    meta: { align: "left" },
    cell: (c) => {
      const r = c.row.original;
      const base = r.is_bpo ? "蓝图原图" : "蓝图拷贝";
      const txt = r.occupied ? `${base}（占用中）` : base;
      return (
        <span className={r.occupied ? "text-[var(--accent-orange)] font-medium" : ""}>{txt}</span>
      );
    },
  },
  {
    id: "me_level",
    header: "材料等级",
    accessorKey: "me_level",
    size: 70,
    meta: { align: "right", numeric: true },
    cell: (c) => <span className="tabular-nums">{String(c.getValue() ?? 0)}</span>,
  },
  {
    id: "te_level",
    header: "时间等级",
    accessorKey: "te_level",
    size: 70,
    meta: { align: "right", numeric: true },
    cell: (c) => <span className="tabular-nums">{String(c.getValue() ?? 0)}</span>,
  },
  {
    id: "product_name",
    header: "产物名称",
    accessorKey: "product_name",
    size: 140,
    meta: { align: "left" },
    cell: (c) => String(c.getValue() || "-"),
  },
  {
    id: "base_time",
    header: "制造时间",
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
    header: "流程数量",
    accessorFn: (r) => (r.is_bpo ? Number.POSITIVE_INFINITY : Number(r.runs || 0)),
    size: 76,
    meta: { align: "right", numeric: true },
    cell: (c) => {
      const r = c.row.original;
      return <span className="tabular-nums">{r.is_bpo ? "无限" : fmtNum(r.runs)}</span>;
    },
  },
  {
    id: "material_cost",
    header: "材料成本",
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
    header: "销售收入",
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
    header: "每流程利润",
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
    header: "利润率",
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
    header: "状态",
    accessorFn: (r) => r.status_text || r.status || "-",
    size: 136,
    meta: { align: "left" },
    cell: (c) => String(c.getValue()),
  },
  {
    id: "cost_per_run",
    header: "蓝图成本",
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
