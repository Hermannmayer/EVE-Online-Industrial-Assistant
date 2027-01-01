/**
 * 可制造物品浏览器的评分表列定义，买价/卖价列头随中心 hub 变化，含多选复选框、日利润与时薪列。
 */

import type { MutableRefObject } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import type { TFunction } from "i18next";
import { fmtNum } from "../../../lib/api";
import { RhineBadge } from "../../../components/ui/RhineControls";
import { InventoryAwarenessBadge } from "../../../components/commerce/InventoryAwarenessBadge";
import type { InventoryAwarenessEntry } from "../../../hooks/useInventoryAwareness";
import { DASH } from "./mfgModel";
import type { MfgRow } from "./types";

export interface BuildManufacturableColumnsArgs {
  hub: string;
  t: TFunction;
  selectedIdsRef: MutableRefObject<Set<number>>;
  allSelectedRef: MutableRefObject<boolean>;
  someSelectedRef: MutableRefObject<boolean>;
  onToggleSelectAll: () => void;
  onToggleSelectRow: (typeId: number) => void;
  awarenessMap?: Record<string, InventoryAwarenessEntry>;
}

/**
 * 构建评分表列定义。
 * @param args 中心名、翻译函数与多选状态 ref/回调（避免勾选变化重建列定义）。
 * @returns 含勾选列、日利润/天与 ISK/h 的完整列定义。
 */
export function buildManufacturableColumns({
  hub,
  t,
  selectedIdsRef,
  allSelectedRef,
  someSelectedRef,
  onToggleSelectAll,
  onToggleSelectRow,
  awarenessMap,
}: BuildManufacturableColumnsArgs): ColumnDef<MfgRow, unknown>[] {
  return [
    {
      id: "select",
      size: 32,
      enableSorting: false,
      enableHiding: false,
      meta: { align: "center" },
      header: () => (
        <input
          type="checkbox"
          checked={allSelectedRef.current}
          ref={(el) => {
            if (el) el.indeterminate = !allSelectedRef.current && someSelectedRef.current;
          }}
          onChange={() => onToggleSelectAll()}
          onClick={(e) => e.stopPropagation()}
          className="cursor-pointer accent-[var(--primary)]"
        />
      ),
      cell: (c) => {
        const tid = c.row.original.type_id;
        return (
          <input
            type="checkbox"
            checked={selectedIdsRef.current.has(tid)}
            onChange={() => onToggleSelectRow(tid)}
            onClick={(e) => e.stopPropagation()}
            className="cursor-pointer accent-[var(--primary)]"
          />
        );
      },
    },
    {
      header: t("windows.common.column.icon"),
      id: "icon",
      size: 46,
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
      size: 116,
      meta: { numeric: true },
      cell: (c) => (c.getValue() !== null && c.getValue() !== undefined ? fmtNum(Number(c.getValue()), 2) : DASH),
    },
    {
      header: t("windows.commerce.mfg.columns.sellPrice", { hub }),
      accessorKey: "sell_price",
      size: 116,
      meta: { numeric: true },
      cell: (c) => (c.getValue() !== null && c.getValue() !== undefined ? fmtNum(Number(c.getValue()), 2) : DASH),
    },
    {
      header: t("windows.commerce.mfg.columns.cost"),
      accessorKey: "cost_per_unit",
      size: 118,
      meta: { numeric: true },
      cell: (c) => (c.getValue() !== null && c.getValue() !== undefined ? fmtNum(Number(c.getValue()), 2) : DASH),
    },
    {
      header: t("windows.commerce.mfg.columns.profitPerUnit"),
      accessorKey: "profit_per_unit",
      size: 118,
      meta: { numeric: true },
      cell: (c) => {
        const raw = c.getValue();
        if (raw === null || raw === undefined) return <span className="text-[var(--text-secondary)]">{DASH}</span>;
        const v = Number(raw);
        return <span className={v > 0 ? "text-[var(--accent-green)]" : v < 0 ? "text-[var(--accent-red)]" : ""}>{fmtNum(v, 2)}</span>;
      },
    },
    {
      header: t("windows.commerce.mfg.columns.dailyProfit"),
      accessorKey: "daily_profit",
      size: 124,
      meta: { numeric: true },
      cell: (c) => {
        const raw = c.getValue();
        if (raw === null || raw === undefined) return <span className="text-[var(--text-secondary)]">{DASH}</span>;
        const v = Number(raw);
        return <span className={v > 0 ? "text-[var(--accent-green)]" : v < 0 ? "text-[var(--accent-red)]" : ""}>{fmtNum(v, 0)}</span>;
      },
    },
    {
      header: t("windows.commerce.mfg.columns.iskPerHour"),
      accessorKey: "isk_per_hour",
      size: 118,
      meta: { numeric: true },
      cell: (c) => {
        const raw = c.getValue();
        if (raw === null || raw === undefined) return <span className="text-[var(--text-secondary)]">{DASH}</span>;
        const v = Number(raw);
        return <span className={v > 0 ? "text-[var(--accent-green)]" : v < 0 ? "text-[var(--accent-red)]" : ""}>{fmtNum(v, 0)}</span>;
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
    {
      id: "awareness",
      header: t("common.awareness.colHeader"),
      size: 108,
      cell: (c) => <InventoryAwarenessBadge entry={awarenessMap?.[String(c.row.original.type_id)]} />,
    },
  ];
}
