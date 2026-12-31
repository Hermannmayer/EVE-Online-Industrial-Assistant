/**
 * 合同物品明细列定义：区分普通物品/BPO/BPC，展示成品信息、制造成本、纯制造利润与市场估值。
 */

import type { Dispatch, SetStateAction } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import type { TFunction } from "i18next";
import { fmtNum } from "../../../lib/api";
import { RhineBadge } from "../../../components/ui/RhineControls";
import { DASH, fmtCompactIsk, fmtCompactIskUnsigned, fmtIskInt } from "../types";

export function buildDetailColumns(
  checkedDetailIds: Set<number>,
  _selectedContract: Record<string, unknown> | null,
  setCheckedDetailIds: Dispatch<SetStateAction<Set<number>>>,
  t: TFunction
): ColumnDef<Record<string, unknown>, unknown>[] {
  return [
    {
      header: t("contract.columns.zhName"),
      id: "zh_name",
      accessorFn: (r) => String(r.zh_name || r.name || DASH),
      size: 220,
      meta: { align: "left", stretch: true },
      cell: (c) => {
        const r = c.row.original;
        const tid = Number(r.type_id ?? 0);
        const checked = checkedDetailIds.has(tid);
        const icon = String(r.icon_url || (tid ? `/api/icons/${tid}.png` : ""));
        const isBuyerAsk = Boolean(r.is_buyer_ask || r.is_included === 0 || r.is_included === false);
        const isInflated = Boolean(r.is_inflated);
        const isAbyssal = Boolean(r.is_abyssal);
        return (
          <div className="flex items-center gap-1.5 min-w-0">
            {tid > 0 && (
              <input
                type="checkbox"
                checked={checked}
                onClick={(e) => e.stopPropagation()}
                onChange={() => {
                  setCheckedDetailIds((prev) => {
                    const next = new Set(prev);
                    if (next.has(tid)) next.delete(tid);
                    else next.add(tid);
                    return next;
                  });
                }}
                className="accent-[var(--primary)] shrink-0 cursor-pointer"
              />
            )}
            {icon && (
              <img
                src={icon}
                alt=""
                width={18}
                height={18}
                loading="lazy"
                className="w-[18px] h-[18px] object-contain shrink-0"
                onError={(e) => {
                  (e.currentTarget as HTMLImageElement).style.display = "none";
                }}
              />
            )}
            <span className={`truncate ${isBuyerAsk ? "text-[var(--accent-red)] font-semibold" : ""}`}>
              {String(c.getValue() || DASH)}
            </span>
            {isBuyerAsk && <RhineBadge tone="red">{t("contract.detailCols.buyerAsk")}</RhineBadge>}
            {isInflated && <RhineBadge tone="red">{t("contract.detailCols.inflated")}</RhineBadge>}
            {isAbyssal && <RhineBadge tone="yellow">{t("contract.detailCols.abyssal")}</RhineBadge>}
          </div>
        );
      },
    },
    {
      header: t("contract.columns.quantity"),
      accessorKey: "quantity",
      size: 62,
      meta: { numeric: true },
      cell: (c) => String(Number(c.getValue() ?? 0)),
    },
    {
      header: t("contract.detailCols.type"),
      id: "bp_kind",
      accessorFn: (r) => {
        if (Number(r.is_blueprint_copy ?? 0) === 1 || r.is_blueprint_copy === true) return "BPC";
        if (Number(r.is_blueprint ?? 0) === 1 || r.is_blueprint === true) return "BPO";
        return "ITEM";
      },
      size: 74,
      meta: { align: "center" },
      cell: (c) => {
        const kind = String(c.getValue() ?? "ITEM");
        if (kind === "BPC") return <RhineBadge tone="cyan">BPC</RhineBadge>;
        if (kind === "BPO") return <RhineBadge tone="yellow">BPO</RhineBadge>;
        return <span className="text-[var(--text-secondary)] text-[11px]">{t("contract.detailCols.normalItem")}</span>;
      },
    },
    {
      header: "ME/TE/Runs",
      id: "bp_stats",
      accessorFn: (r) => Number(r.runs ?? 0),
      size: 94,
      meta: { align: "center" },
      cell: (c) => {
        const r = c.row.original;
        const me = r.material_efficiency == null ? null : Number(r.material_efficiency);
        const te = r.time_efficiency == null ? null : Number(r.time_efficiency);
        const isBpc = Number(r.is_blueprint_copy ?? 0) === 1 || r.is_blueprint_copy === true;
        const runs = isBpc && r.runs != null ? Number(r.runs) : null;
        if (me == null && te == null && runs == null) {
          return <span className="text-[var(--text-secondary)]">{DASH}</span>;
        }
        const runsSuffix = runs != null ? t("contract.detailCols.runsSuffix", { runs: fmtNum(runs, 0) }) : "";
        return (
          <span className="text-[11px] tabular-nums">
            {me ?? 0}/{te ?? 0}{runsSuffix}
          </span>
        );
      },
    },
    {
      header: t("contract.detailCols.productName"),
      id: "product_name",
      accessorFn: (r) => String(r.product_name ?? ""),
      size: 160,
      cell: (c) => {
        const r = c.row.original;
        const isBp =
          Number(r.is_blueprint ?? 0) === 1 ||
          r.is_blueprint === true ||
          Number(r.is_blueprint_copy ?? 0) === 1 ||
          r.is_blueprint_copy === true;
        const pname = String(r.product_name ?? "");
        if (!isBp || !pname) return <span className="text-[var(--text-secondary)]">{DASH}</span>;
        const qty = Number(r.product_total_qty ?? 0);
        return (
          <span className="truncate text-[11px]" title={`${pname}${qty > 0 ? ` ×${qty}` : ""}`}>
            {pname}
            {qty > 0 && <span className="text-[var(--text-secondary)]"> ×{fmtNum(qty, 0)}</span>}
          </span>
        );
      },
    },
    {
      header: t("contract.detailCols.productSellTotal"),
      id: "product_sell_total",
      accessorFn: (r) => r.product_sell_total ?? null,
      size: 98,
      meta: { numeric: true },
      cell: (c) => {
        const v = c.getValue();
        if (v === null || v === undefined || v === "") {
          return <span className="text-[var(--text-secondary)]">{DASH}</span>;
        }
        return <span className="tabular-nums">{fmtCompactIskUnsigned(v)}</span>;
      },
    },
    {
      header: t("contract.detailCols.mfgCost"),
      id: "mfg_material_cost",
      accessorFn: (r) => r.mfg_material_cost ?? null,
      size: 98,
      meta: { numeric: true },
      cell: (c) => {
        const v = c.getValue();
        if (v === null || v === undefined || v === "") {
          return <span className="text-[var(--text-secondary)]">{DASH}</span>;
        }
        return <span className="tabular-nums">{fmtCompactIskUnsigned(v)}</span>;
      },
    },
    {
      header: t("contract.detailCols.pureMfgProfit"),
      id: "mfg_profit_sell",
      accessorFn: (r) => r.mfg_profit_sell ?? r.bpc_mfg_profit ?? null,
      size: 120,
      meta: { numeric: true },
      cell: (c) => {
        const v = c.getValue();
        if (v === null || v === undefined || v === "") {
          return <span className="text-[var(--text-secondary)]">{DASH}</span>;
        }
        const num = Number(v);
        if (Number.isNaN(num)) return <span className="text-[var(--text-secondary)]">{DASH}</span>;
        return (
          <span className={num >= 0 ? "text-[var(--accent-green)] font-semibold" : "text-[var(--accent-red)] font-semibold"}>
            {fmtCompactIsk(num)}
          </span>
        );
      },
    },
    {
      header: t("contract.detailCols.buyUnit"),
      accessorKey: "buy_unit_price",
      size: 96,
      meta: { numeric: true },
      cell: (c) => fmtIskInt(c.getValue()),
    },
    {
      header: t("contract.detailCols.sellUnit"),
      accessorKey: "sell_unit_price",
      size: 96,
      meta: { numeric: true },
      cell: (c) => fmtIskInt(c.getValue()),
    },
    {
      header: t("contract.detailCols.dailyIsk"),
      accessorKey: "daily_isk",
      size: 88,
      meta: { numeric: true },
      cell: (c) => {
        const v = c.getValue();
        if (v === null || v === undefined || Number(v) <= 0) {
          return <span className="text-[var(--accent-red)] text-[11px]">{t("contract.detailCols.illiquid")}</span>;
        }
        return <span className="tabular-nums">{fmtCompactIskUnsigned(v)}</span>;
      },
    },
    {
      header: t("contract.columns.subtotal"),
      id: "subtotal",
      accessorFn: (r) => r.subtotal ?? r.total_value ?? null,
      size: 108,
      meta: { numeric: true },
      cell: (c) => fmtIskInt(c.getValue()),
    },
  ];
}
