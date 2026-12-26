/**
 * 可制造物品浏览器的 12 列评分表列定义，买价/卖价列头随中心 hub 变化。
 */

import type { ColumnDef } from "@tanstack/react-table";
import { fmtNum } from "../../../lib/api";
import { RhineBadge } from "../../../components/ui/RhineControls";
import { DASH } from "./mfgModel";
import type { MfgRow } from "./types";

/**
 * 构建评分表列定义。
 * @param hub 中心名，写入买价/卖价列头。
 * @returns 精确 12 列的列定义。
 */
export function buildManufacturableColumns(hub: string): ColumnDef<MfgRow, unknown>[] {
  return [
    {
      header: "图标",
      id: "icon",
      size: 38,
      enableSorting: false,
      enableHiding: false,
      meta: { align: "center" },
      cell: (c) => {
        const r = c.row.original;
        return r.icon_url ? (
          <img
            src={r.icon_url}
            alt=""
            width={18}
            height={18}
            loading="lazy"
            className="w-[18px] h-[18px] object-contain mx-auto"
            onError={(e) => {
              (e.currentTarget as HTMLImageElement).style.visibility = "hidden";
            }}
          />
        ) : null;
      },
    },
    { header: "中文名", accessorKey: "zh_name", size: 150, meta: { stretch: true } },
    {
      header: "English",
      accessorKey: "en_name",
      size: 155,
      cell: (c) => <span className="text-[var(--text-secondary)]">{String(c.getValue() || "")}</span>,
    },
    {
      header: `买价（${hub}）`,
      accessorKey: "buy_price",
      size: 98,
      meta: { numeric: true },
      cell: (c) => (c.getValue() !== null && c.getValue() !== undefined ? fmtNum(Number(c.getValue()), 2) : DASH),
    },
    {
      header: `卖价（${hub}）`,
      accessorKey: "sell_price",
      size: 98,
      meta: { numeric: true },
      cell: (c) => (c.getValue() !== null && c.getValue() !== undefined ? fmtNum(Number(c.getValue()), 2) : DASH),
    },
    {
      header: "成本",
      accessorKey: "cost_per_unit",
      size: 102,
      meta: { numeric: true },
      cell: (c) => (c.getValue() !== null && c.getValue() !== undefined ? fmtNum(Number(c.getValue()), 2) : DASH),
    },
    {
      header: "利润/件",
      accessorKey: "profit_per_unit",
      size: 102,
      meta: { numeric: true },
      cell: (c) => {
        const raw = c.getValue();
        if (raw === null || raw === undefined) return <span className="text-[var(--text-secondary)]">{DASH}</span>;
        const v = Number(raw);
        return <span className={v > 0 ? "text-[var(--accent-green)]" : v < 0 ? "text-[var(--accent-red)]" : ""}>{fmtNum(v, 2)}</span>;
      },
    },
    {
      header: "产能/天",
      accessorKey: "runs_per_day",
      size: 72,
      meta: { numeric: true },
      cell: (c) => fmtNum(Number(c.getValue() ?? 0), 2),
    },
    {
      header: "日订单量(Jita)",
      accessorKey: "daily_order_count",
      size: 100,
      meta: { numeric: true },
      cell: (c) => (c.getValue() !== null && c.getValue() !== undefined ? fmtNum(Number(c.getValue()), 1) : DASH),
    },
    {
      header: "日成交量(Jita)",
      accessorKey: "daily_volume",
      size: 100,
      meta: { numeric: true },
      cell: (c) => (c.getValue() !== null && c.getValue() !== undefined ? fmtNum(Number(c.getValue()), 1) : DASH),
    },
    {
      header: "状态",
      accessorKey: "status_text",
      size: 92,
      cell: (c) => {
        const txt = String(c.getValue() || "");
        if (!txt) return <span className="text-[var(--text-secondary)]">{DASH}</span>;
        return <RhineBadge tone="yellow">{txt}</RhineBadge>;
      },
    },
    {
      header: "利润率%",
      accessorKey: "margin_pct",
      size: 76,
      meta: { numeric: true },
      cell: (c) => {
        const raw = c.getValue();
        if (raw === null || raw === undefined) return <span className="text-[var(--text-secondary)]">{DASH}</span>;
        const v = Number(raw);
        return <span className={v > 0 ? "text-[var(--accent-green)]" : v < 0 ? "text-[var(--accent-red)]" : ""}>{v.toFixed(1)}%</span>;
      },
    },
  ];
}
