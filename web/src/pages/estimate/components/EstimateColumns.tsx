/** 生成估价表格的 8 列定义。 */

import type { ColumnDef } from "@tanstack/react-table";
import type { TFunction } from "i18next";
import { fmtExact, fmtInt } from "../format";
import type { EstimateRow } from "../types";
import { EstimateIconCell } from "./EstimateIconCell";

export interface EstimateColumnDeps {
  t: TFunction;
  editingRowIndex: number | null;
  editingQty: string;
  onChangeEditingQty: (value: string) => void;
  onChangeEditingRow: (rowIndex: number | null) => void;
  onCommitQtyEdit: (rowIndex: number) => void;
  onUpdateRow: (rowIndex: number, updater: (row: EstimateRow) => EstimateRow, refreshPrices?: boolean) => void;
}

/**
 * 生成估价表格列定义。
 * @param deps 数量行内编辑状态与行更新回调；onUpdateRow 的 refreshPrices 为 false 时不刷新行情价。
 * @returns 图标、名字、数量、单价、卖价合计、买价合计、体积、精炼价值 8 列。
 */
export function buildEstimateColumns({
  t,
  editingRowIndex,
  editingQty,
  onChangeEditingQty,
  onChangeEditingRow,
  onCommitQtyEdit,
  onUpdateRow,
}: EstimateColumnDeps): ColumnDef<EstimateRow, unknown>[] {
  return [
    {
      id: "icon",
      header: t("estimate.columns.icon"),
      size: 50,
      enableSorting: false,
      meta: { align: "center" },
      cell: (c) => {
        const row = c.row.original;
        return (
          <EstimateIconCell
            typeId={row.type_id}
            matched={row.matched}
            selected={row.selected}
            onToggleSelect={() => onUpdateRow(row.row_index, (r) => ({ ...r, selected: !r.selected }), false)}
          />
        );
      },
    },
    {
      id: "name",
      header: t("estimate.columns.name"),
      accessorKey: "name",
      size: 160,
      meta: {
        stretch: true,
        tooltip: (row) => {
          if (!row.matched) return t("estimate.columns.tooltipUnmatchedRaw", { name: row.raw_name });
          const parts = [row.name];
          if (row.en_name && row.en_name !== row.name) parts.push(row.en_name);
          if (row.type_id) parts.push(`#${row.type_id}`);
          if (row.me || row.te) parts.push(`ME${row.me}/TE${row.te}`);
          if (row.custom_price !== null) {
            parts.push(t("estimate.columns.tooltipCustomPrice", { price: fmtExact(row.custom_price) }));
          }
          return parts.join(" · ");
        },
      },
      cell: (c) => {
        const row = c.row.original;
        return (
          <div className={`flex items-center gap-1.5 min-w-0 ${!row.selected && row.matched ? "opacity-55" : ""}`}>
            <span
              className={`truncate ${
                !row.matched
                  ? "text-[var(--accent-yellow)]"
                  : !row.selected
                  ? "line-through text-[var(--text-secondary)]"
                  : "text-[var(--text-primary)]"
              }`}
            >
              {row.name}
            </span>
            {!row.matched && (
              <span className="shrink-0 px-1 py-0 text-[10px] rounded-[2px] border border-[var(--accent-yellow)]/60 text-[var(--accent-yellow)] bg-[var(--accent-yellow)]/10">
                {t("estimate.columns.labelUnmatched")}
              </span>
            )}
            {(row.me > 0 || row.te > 0) && (
              <span className="shrink-0 px-1 py-0 text-[10px] rounded-[2px] border border-[var(--accent-cyan)]/50 text-[var(--accent-cyan)] bg-[var(--accent-cyan)]/10 tabular-nums">
                {row.me}/{row.te}
              </span>
            )}
            {row.custom_price !== null && (
              <span className="shrink-0 px-1 py-0 text-[10px] rounded-[2px] border border-[var(--primary)]/60 text-[var(--primary)] bg-[var(--primary)]/10">
                {t("estimate.columns.labelCustomPrice")}
              </span>
            )}
          </div>
        );
      },
    },
    {
      id: "qty",
      header: t("estimate.columns.qty"),
      accessorKey: "qty",
      size: 70,
      meta: { align: "right", numeric: true },
      cell: (c) => {
        const row = c.row.original;
        if (editingRowIndex === row.row_index) {
          return (
            <input
              type="number"
              min={1}
              autoFocus
              value={editingQty}
              onChange={(e) => onChangeEditingQty(e.target.value)}
              onBlur={() => onCommitQtyEdit(row.row_index)}
              onKeyDown={(e) => {
                if (e.key === "Enter") onCommitQtyEdit(row.row_index);
                if (e.key === "Escape") onChangeEditingRow(null);
              }}
              onClick={(e) => e.stopPropagation()}
              className="w-full max-w-[66px] bg-[var(--bg-dark)] border border-[var(--primary)] rounded-[2px] px-1 text-[12px] text-right tabular-nums outline-none"
            />
          );
        }
        return (
          <span
            className="inline-block w-full text-right tabular-nums cursor-text hover:text-[var(--primary)]"
            onDoubleClick={(e) => {
              e.stopPropagation();
              onChangeEditingRow(row.row_index);
              onChangeEditingQty(String(row.qty));
            }}
            title={t("estimate.columns.tooltipEditQty")}
          >
            {fmtInt(row.qty)}
          </span>
        );
      },
    },
    {
      id: "unit_price",
      header: t("estimate.columns.unitPrice"),
      accessorKey: "unit_price",
      size: 110,
      meta: {
        align: "right",
        numeric: true,
        tooltip: (row) =>
          !row.matched
            ? t("estimate.columns.tooltipUnmatchedNoQuote")
            : row.custom_price !== null
            ? t("estimate.columns.tooltipCustomUnitPrice", {
                price: fmtExact(row.custom_price),
                sell: fmtExact(row.sell_unit),
              })
            : t("estimate.columns.tooltipMarketUnitPrice", {
                sell: fmtExact(row.sell_unit),
                buy: fmtExact(row.buy_unit),
              }),
      },
      cell: (c) => {
        const row = c.row.original;
        if (!row.matched) return <span className="text-[var(--text-secondary)]">—</span>;
        return (
          <span className={`tabular-nums ${row.custom_price !== null ? "text-[var(--accent-yellow)] font-medium" : "text-[var(--accent-green)]"}`}>
            {fmtExact(row.unit_price)}
          </span>
        );
      },
    },
    {
      id: "sell_total",
      header: t("estimate.totals.sellTotal"),
      accessorKey: "sell_total",
      size: 120,
      meta: { align: "right", numeric: true },
      cell: (c) => {
        const row = c.row.original;
        if (!row.matched) return <span className="text-[var(--text-secondary)]">—</span>;
        return <span className="tabular-nums text-[var(--accent-green)]">{fmtExact(row.sell_total)}</span>;
      },
    },
    {
      id: "buy_total",
      header: t("estimate.totals.buyTotal"),
      accessorKey: "buy_total",
      size: 120,
      meta: { align: "right", numeric: true },
      cell: (c) => {
        const row = c.row.original;
        if (!row.matched) return <span className="text-[var(--text-secondary)]">—</span>;
        return <span className="tabular-nums text-[var(--accent-red)]">{fmtExact(row.buy_total)}</span>;
      },
    },
    {
      id: "volume",
      header: t("estimate.columns.volume"),
      accessorKey: "volume",
      size: 80,
      meta: {
        align: "right",
        numeric: true,
        tooltip: (row) => t("estimate.columns.tooltipUnitVolume", { volume: fmtExact(row.unit_volume) }),
      },
      cell: (c) => <span className="tabular-nums">{fmtExact(c.getValue() as number)}</span>,
    },
    {
      id: "refine_value",
      header: t("estimate.columns.refineValue"),
      accessorKey: "refine_value",
      size: 120,
      meta: {
        align: "right",
        numeric: true,
        tooltip: (row) => {
          if (!row.matched || row.refine_value === null) return t("estimate.columns.tooltipNotReprocessable");
          const bits = [
            t("estimate.columns.tooltipRefineBatches", {
              batches: fmtInt(row.refine_batches),
              portion: fmtInt(row.portion_size),
            }),
          ];
          if (row.refine_yield !== null) {
            bits.push(
              t("estimate.columns.tooltipRefineYield", { yield: (row.refine_yield * 100).toFixed(2) })
            );
          }
          if (row.is_ore && row.ore_skill_name) {
            bits.push(t("estimate.columns.tooltipOreSkill", { skill: row.ore_skill_name }));
          }
          return bits.join(" · ");
        },
      },
      cell: (c) => {
        const row = c.row.original;
        if (!row.matched || row.refine_value === null) {
          return <span className="text-[var(--text-secondary)]">—</span>;
        }
        return <span className="tabular-nums text-[var(--text-primary)]">{fmtExact(row.refine_value)}</span>;
      },
    },
  ];
}
