/**
 * 合同物品明细 13 列定义（对齐 contract_models.py::ITEM_COLUMNS）。
 */

import type { Dispatch, SetStateAction } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import type { TFunction } from "i18next";
import { fmtNum } from "../../../lib/api";
import { DASH, fmtIskInt, fmtIskSigned, isValued } from "../types";

/**
 * 生成合同物品明细列。
 *
 * @param checkedDetailIds 已勾选的物品 type_id 集合，决定复选框状态。
 * @param selectedContract 当前选中的合同，用于明细缺价时回退合同字段。
 * @param setCheckedDetailIds 复选框切换时更新勾选集合。
 * @param t i18next 翻译函数，用于列名与是否文案。
 */
export function buildDetailColumns(
  checkedDetailIds: Set<number>,
  selectedContract: Record<string, unknown> | null,
  setCheckedDetailIds: Dispatch<SetStateAction<Set<number>>>,
  t: TFunction
): ColumnDef<Record<string, unknown>, unknown>[] {
  return [
    {
      header: t("contract.columns.zhName"),
      id: "zh_name",
      accessorFn: (r) => String(r.zh_name || r.name || DASH),
      size: 185,
      meta: { align: "left", stretch: true },
      cell: (c) => {
        const r = c.row.original;
        const tid = Number(r.type_id ?? 0);
        const checked = checkedDetailIds.has(tid);
        const icon = String(r.icon_url || (tid ? `/api/icons/${tid}.png` : ""));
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
            <span className="truncate">{String(c.getValue() || DASH)}</span>
          </div>
        );
      },
    },
    { header: t("contract.columns.enName"), accessorKey: "en_name", size: 150, cell: (c) => String(c.getValue() || DASH) },
    { header: t("contract.columns.quantity"), accessorKey: "quantity", size: 70, meta: { numeric: true }, cell: (c) => String(Number(c.getValue() ?? 0)) },
    { header: t("contract.columns.blueprintCopy"), accessorKey: "is_blueprint_copy", size: 80, meta: { align: "center" }, cell: (c) => (c.getValue() ? t("contract.common.yes") : t("contract.common.no")) },
    { header: t("contract.columns.included"), accessorKey: "is_included", size: 60, meta: { align: "center" }, cell: (c) => (c.getValue() === 0 || c.getValue() === false ? t("contract.common.no") : t("contract.common.yes")) },
    {
      header: "ME",
      accessorKey: "material_efficiency",
      size: 50,
      meta: { align: "center" },
      cell: (c) => (c.getValue() ? String(c.getValue()) : DASH),
    },
    {
      header: "PE",
      accessorKey: "time_efficiency",
      size: 50,
      meta: { align: "center" },
      cell: (c) => (c.getValue() ? String(c.getValue()) : DASH),
    },
    {
      header: t("contract.columns.remainingRuns"),
      accessorKey: "runs",
      size: 88,
      meta: { numeric: true },
      cell: (c) => (c.row.original.is_blueprint_copy && c.getValue() ? fmtNum(Number(c.getValue()), 0) : DASH),
    },
    { header: t("contract.columns.unitPrice"), accessorKey: "unit_price", size: 110, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
    {
      header: t("contract.columns.subtotal"),
      id: "subtotal",
      accessorFn: (r) => r.subtotal ?? r.total_value ?? null,
      size: 118,
      meta: { numeric: true },
      cell: (c) => fmtIskInt(c.getValue()),
    },
    {
      header: t("contract.columns.contractPrice"),
      accessorKey: "entry_cost",
      size: 122,
      meta: { numeric: true },
      cell: (c) => fmtIskInt(c.getValue() ?? selectedContract?.entry_cost),
    },
    {
      header: t("contract.columns.marketValue"),
      accessorKey: "market_value",
      size: 126,
      meta: { numeric: true },
      cell: (c) => {
        const r = c.row.original;
        return isValued(r) ? fmtIskInt(c.getValue() ?? selectedContract?.market_value) : DASH;
      },
    },
    {
      header: t("contract.columns.priceDiff"),
      accessorKey: "price_diff",
      size: 122,
      meta: { numeric: true },
      cell: (c) => {
        const r = c.row.original;
        const v = c.getValue() ?? selectedContract?.price_diff;
        if (!isValued(r) || v === null || v === undefined) {
          return <span className="text-[var(--text-secondary)]">{DASH}</span>;
        }
        const num = Number(v);
        return <span className={num > 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>{fmtIskSigned(num)}</span>;
      },
    },
  ];
}
