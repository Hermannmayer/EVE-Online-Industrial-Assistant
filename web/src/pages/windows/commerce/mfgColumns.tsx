/**
 * 可制造物品浏览器的 12 列评分表列定义，买价/卖价列头随中心 hub 变化。
 */

import type { ColumnDef } from "@tanstack/react-table";
import type { TFunction } from "i18next";
import { fmtNum } from "../../../lib/api";
import { RhineBadge } from "../../../components/ui/RhineControls";
import { DASH } from "./mfgModel";
import type { MfgRow } from "./types";

/**
 * 构建评分表列定义。
 * @param hub 中心名，写入买价/卖价列头。
 * @param t 文案翻译函数。
 * @returns 精确 12 列的列定义。
 */
export function buildManufacturableColumns(hub: string, t: TFunction): ColumnDef<MfgRow, unknown>[] {
  return [
    {
      header: t("windows.common.column.icon"),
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
    { header: t("windows.commerce.mfg.columns.zhName"), accessorKey: "zh_name", size: 150, meta: { stretch: true } },
    {
      header: "English",
      accessorKey: "en_name",
      size: 155,
      cell: (c) => <span className="text-[var(--text-secondary)]">{String(c.getValue() || "")}</span>,
    },
    {
      header: t("windows.commerce.mfg.columns.buyPrice", { hub }),
      accessorKey: "buy_price",
      size: 98,
      meta: { numeric: true },
      cell: (c) => (c.getValue() !== null && c.getValue() !== undefined ? fmtNum(Number(c.getValue()), 2) : DASH),
    },
    {
      header: t("windows.commerce.mfg.columns.sellPrice", { hub }),
      accessorKey: "sell_price",
      size: 98,
      meta: { numeric: true },
      cell: (c) => (c.getValue() !== null && c.getValue() !== undefined ? fmtNum(Number(c.getValue()), 2) : DASH),
    },
    {
      header: t("windows.commerce.mfg.columns.cost"),
      accessorKey: "cost_per_unit",
      size: 102,
      meta: { numeric: true },
      cell: (c) => (c.getValue() !== null && c.getValue() !== undefined ? fmtNum(Number(c.getValue()), 2) : DASH),
    },
    {
      header: t("windows.commerce.mfg.columns.profitPerUnit"),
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
      header: t("windows.commerce.mfg.columns.runsPerDay"),
      accessorKey: "runs_per_day",
      size: 72,
      meta: { numeric: true },
      cell: (c) => fmtNum(Number(c.getValue() ?? 0), 2),
    },
    {
      header: t("windows.commerce.mfg.columns.dailyOrders"),
      accessorKey: "daily_order_count",
      size: 100,
      meta: { numeric: true },
      cell: (c) => (c.getValue() !== null && c.getValue() !== undefined ? fmtNum(Number(c.getValue()), 1) : DASH),
    },
    {
      header: t("windows.commerce.mfg.columns.dailyVolume"),
      accessorKey: "daily_volume",
      size: 100,
      meta: { numeric: true },
      cell: (c) => (c.getValue() !== null && c.getValue() !== undefined ? fmtNum(Number(c.getValue()), 1) : DASH),
    },
    {
      header: t("windows.common.column.status"),
      accessorKey: "status_text",
      size: 92,
      cell: (c) => {
        const txt = String(c.getValue() || "");
        if (!txt) return <span className="text-[var(--text-secondary)]">{DASH}</span>;
        return <RhineBadge tone="yellow">{txt}</RhineBadge>;
      },
    },
    {
      header: t("windows.common.column.marginPct"),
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
