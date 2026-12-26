/**
 * ProcurementWindow 的物品展示名与数值格式化辅助函数。
 */

import type { ProcurementRow } from "../types";

export function procDisplayName(row: ProcurementRow): string {
  return row.zh_name || row.name || row.type_name || row.en_name || String(row.type_id ?? "—");
}

export function fmtExact(val: number | null | undefined, digits = 2): string {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
  return Number(val).toLocaleString("zh-CN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}
