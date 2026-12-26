/** AI 投资简报历史复盘表的列定义与行右键菜单构建函数。 */

import type { ColumnDef } from "@tanstack/react-table";
import type { TableContextItem } from "../../../../components/table/RhineDataTable";
import { RhineBadge } from "../../../../components/ui/RhineControls";
import type { BriefHistoryRow } from "../../types/aiInvestment";
import { categoryTone, historyRowTid } from "./aiInvestmentUtils";

export function buildHistoryColumns(
  onSelectItem?: (typeId: number, name: string) => void
): ColumnDef<BriefHistoryRow, unknown>[] {
  return [
    {
      header: "时间",
      accessorKey: "createdAtText",
      size: 135,
      cell: (c) => (
        <span className="text-[var(--text-secondary)]">
          {String(c.row.original.createdAtText || c.row.original.date || "—")}
        </span>
      ),
    },
    {
      header: "方向 / 分类",
      id: "directionText",
      size: 110,
      cell: (c) => {
        const label = String(c.row.original.directionText || c.row.original.category || "—");
        return <RhineBadge tone={categoryTone(label)}>{label}</RhineBadge>;
      },
    },
    {
      header: "物品",
      accessorKey: "itemName",
      size: 200,
      meta: { stretch: true },
      cell: (c) => {
        const r = c.row.original;
        const tid = historyRowTid(r);
        const nm = String(r.itemName || r.name || "—");
        return (
          <button
            type="button"
            disabled={tid <= 0}
            onClick={(e) => {
              e.stopPropagation();
              if (tid > 0) onSelectItem?.(tid, nm);
            }}
            className={`text-left truncate max-w-full ${
              tid > 0 ? "text-[var(--text-bright)] hover:text-[var(--primary)] cursor-pointer" : "text-[var(--text-primary)]"
            }`}
          >
            {nm}
          </button>
        );
      },
    },
    {
      header: "推荐价 → 现价",
      id: "price_compare",
      size: 170,
      meta: { align: "right" },
      cell: (c) => (
        <span className="tabular-nums text-[var(--text-primary)]">
          {c.row.original.recPriceText || "—"} → {c.row.original.curPriceText || "—"}
        </span>
      ),
    },
    {
      header: "实际涨跌",
      accessorKey: "actualChangeText",
      size: 95,
      meta: { align: "right" },
      cell: (c) => {
        const str = String(c.row.original.actualChangeText || "—");
        const tok = String(c.row.original.chgToken || "");
        const cls =
          tok === "ACCENT_GREEN" || str.startsWith("+")
            ? "text-[var(--accent-green)]"
            : tok === "ACCENT_RED" || str.startsWith("-")
            ? "text-[var(--accent-red)]"
            : "text-[var(--text-secondary)]";
        return <span className={`font-semibold tabular-nums ${cls}`}>{str}</span>;
      },
    },
    {
      header: "复盘结果",
      accessorKey: "outcomeText",
      size: 92,
      meta: { align: "right" },
      cell: (c) => {
        const txt = String(c.row.original.outcomeText || "—");
        const tok = String(c.row.original.outcomeToken || "");
        const tone = tok === "ACCENT_GREEN" ? "green" : tok === "ACCENT_RED" ? "red" : "neutral";
        return <RhineBadge tone={tone}>{txt}</RhineBadge>;
      },
    },
  ];
}

export function buildHistoryContextMenu(
  row: BriefHistoryRow,
  onSelectItem: ((typeId: number, name: string) => void) | undefined,
  onCopyMultibuy: (name: string) => void
): TableContextItem<BriefHistoryRow>[] {
  const tid = historyRowTid(row);
  const nm = String(row.itemName || row.name || "");
  return [
    { label: "看 K 线 / 详情", disabled: tid <= 0, onClick: () => onSelectItem?.(tid, nm) },
    { label: "复制 Multibuy", disabled: !nm, onClick: () => onCopyMultibuy(nm) },
  ];
}
