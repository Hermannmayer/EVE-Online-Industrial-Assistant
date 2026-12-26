/**
 * ProcurementWindow 的 6 列采购表列定义。
 */

import type { ColumnDef } from "@tanstack/react-table";
import { fmtNum } from "../../../../lib/api";
import type { ProcurementRow } from "../types";
import { fmtExact, procDisplayName } from "./helpers";

export function buildProcurementColumns(): ColumnDef<ProcurementRow, unknown>[] {
  return [
    {
      header: "物品名称",
      id: "name",
      accessorFn: (r) => procDisplayName(r),
      size: 180,
      meta: {
        stretch: true,
        tooltip: (r) =>
          `${procDisplayName(r)} · 库存 ${fmtNum(r.owned ?? r.in_stock ?? 0)} · 单价 ${fmtExact(r.price, 2)} · 单件体积 ${fmtNum(r.volume ?? 0, 2)} m³${
            r.auto_promoted_sell ? ` · ${r.liquidity_reason || "卖单主导"}` : ""
          }${r.sell_short ? ` · 市场卖单仅 ${fmtNum(r.sell_volume || 0)}` : ""}`,
      },
      cell: (c) => {
        const r = c.row.original;
        return (
          <div className="flex items-center gap-1 min-w-0">
            <span className="truncate">{procDisplayName(r)}</span>
            {r.is_override && (
              <span
                className="px-1 py-px rounded-[2px] text-[9px] bg-[var(--primary)]/15 text-[var(--primary)] border border-[var(--primary)]/40 shrink-0"
                title="已手动锁定采购方向，不受智能分级门槛影响，右键可恢复智能分级"
              >
                手动锁定
              </span>
            )}
            {r.auto_promoted_sell && (
              <span
                className="px-1 py-px rounded-[2px] text-[9px] bg-amber-500/15 text-amber-400 border border-amber-500/40 shrink-0"
                title={`${r.liquidity_reason || "卖单主导"}，已自动改按卖单计价`}
              >
                卖单主导
              </span>
            )}
            {r.sell_short && (
              <span
                className="px-1 py-px rounded-[2px] text-[9px] bg-red-500/15 text-red-400 border border-red-500/40 shrink-0"
                title={`当前市场卖单挂量仅 ${fmtNum(r.sell_volume || 0)}`}
              >
                盘口不足
              </span>
            )}
          </div>
        );
      },
    },
    {
      header: "总需求",
      id: "need",
      accessorFn: (r) => Number(r.need ?? r.needed ?? 0),
      size: 76,
      meta: { align: "right", numeric: true },
      cell: (c) => fmtNum(c.getValue() as number, 0),
    },
    {
      header: "需采购",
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
      header: "买卖差价",
      accessorKey: "spread",
      size: 132,
      meta: { align: "right", numeric: true },
      cell: (c) => (c.getValue() == null ? "—" : fmtExact(Number(c.getValue()), 2)),
    },
    {
      header: "总价",
      accessorKey: "total",
      size: 132,
      meta: { align: "right", numeric: true },
      cell: (c) => fmtExact(Number(c.getValue() ?? 0), 2),
    },
    {
      header: "自制成本/件",
      accessorKey: "make_cost",
      size: 132,
      meta: { align: "right", numeric: true },
      cell: (c) => (c.getValue() == null ? "—" : fmtExact(Number(c.getValue()), 2)),
    },
  ];
}
