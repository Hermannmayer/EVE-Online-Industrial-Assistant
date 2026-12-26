/**
 * ProcurementWindow 的 6 列采购表列定义。
 */

import type { ColumnDef } from "@tanstack/react-table";
import type { TFunction } from "i18next";
import { fmtNum } from "../../../../lib/api";
import type { ProcurementRow } from "../types";
import { fmtExact, procDisplayName } from "./helpers";

export function buildProcurementColumns(t: TFunction): ColumnDef<ProcurementRow, unknown>[] {
  return [
    {
      header: t("windows.procurement.columns.name"),
      id: "name",
      accessorFn: (r) => procDisplayName(r),
      size: 180,
      meta: {
        stretch: true,
        tooltip: (r) => {
          const base = t("windows.procurement.columns.tooltipBase", {
            name: procDisplayName(r),
            stock: fmtNum(r.owned ?? r.in_stock ?? 0),
            price: fmtExact(r.price, 2),
            volume: fmtNum(r.volume ?? 0, 2),
          });
          const liquidity = r.auto_promoted_sell
            ? t("windows.procurement.columns.tooltipLiquidity", {
                reason: r.liquidity_reason || t("windows.procurement.columns.liquidityDefault"),
              })
            : "";
          const sellShort = r.sell_short
            ? t("windows.procurement.columns.sellShortSuffix", {
                count: fmtNum(r.sell_volume || 0),
              })
            : "";
          return base + liquidity + sellShort;
        },
      },
      cell: (c) => {
        const r = c.row.original;
        return (
          <div className="flex items-center gap-1 min-w-0">
            <span className="truncate">{procDisplayName(r)}</span>
            {r.is_override && (
              <span
                className="px-1 py-px rounded-[2px] text-[9px] bg-[var(--primary)]/15 text-[var(--primary)] border border-[var(--primary)]/40 shrink-0"
                 title={t("windows.procurement.columns.overrideTitle")}
              >
                {t("windows.procurement.columns.overrideBadge")}
              </span>
            )}
            {r.auto_promoted_sell && (
              <span
                className="px-1 py-px rounded-[2px] text-[9px] bg-amber-500/15 text-amber-400 border border-amber-500/40 shrink-0"
                title={t("windows.procurement.columns.promotedTitle", {
                  reason: r.liquidity_reason || t("windows.procurement.columns.liquidityDefault"),
                })}
              >
                {t("windows.procurement.columns.promotedBadge")}
              </span>
            )}
            {r.sell_short && (
              <span
                className="px-1 py-px rounded-[2px] text-[9px] bg-red-500/15 text-red-400 border border-red-500/40 shrink-0"
                title={t("windows.procurement.columns.sellShortTitle", {
                  count: fmtNum(r.sell_volume || 0),
                })}
              >
                {t("windows.procurement.columns.sellShortBadge")}
              </span>
            )}
          </div>
        );
      },
    },
    {
      header: t("windows.procurement.columns.need"),
      id: "need",
      accessorFn: (r) => Number(r.need ?? r.needed ?? 0),
      size: 76,
      meta: { align: "right", numeric: true },
      cell: (c) => fmtNum(c.getValue() as number, 0),
    },
    {
      header: t("windows.procurement.columns.toBuy"),
      accessorKey: "to_buy",
      size: 76,
      meta: { align: "right", numeric: true },
      cell: (c) => {
        const val = Number(c.getValue() ?? 0);
        return (
          <span className={val > 0 ? "font-medium text-[var(--accent-red)]" : "text-[var(--accent-green)]"}>
            {fmtNum(val, 0)}
          </span>
        );
      },
    },
    {
      header: t("windows.procurement.columns.spread"),
      accessorKey: "spread",
      size: 132,
      meta: { align: "right", numeric: true },
      cell: (c) => (c.getValue() == null ? "—" : fmtExact(Number(c.getValue()), 2)),
    },
    {
      header: t("windows.procurement.columns.total"),
      accessorKey: "total",
      size: 132,
      meta: { align: "right", numeric: true },
      cell: (c) => fmtExact(Number(c.getValue() ?? 0), 2),
    },
    {
      header: t("windows.procurement.columns.makeCost"),
      accessorKey: "make_cost",
      size: 132,
      meta: { align: "right", numeric: true },
      cell: (c) => (c.getValue() == null ? "—" : fmtExact(Number(c.getValue()), 2)),
    },
  ];
}
