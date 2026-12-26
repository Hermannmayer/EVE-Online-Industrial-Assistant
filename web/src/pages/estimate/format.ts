/** 估价页的数值格式化与工具栏常量。 */

import type { EstimateTotals } from "./types";

export const REFINE_MODES = [
  { key: "station", isPlayer: false },
  { key: "player", isPlayer: true },
] as const;

export const EMPTY_TOTALS: EstimateTotals = {
  volume: 0,
  sell: 0,
  buy: 0,
  avg: 0,
  refine: 0,
  row_count: 0,
  matched_count: 0,
  unmatched_count: 0,
  refinable_count: 0,
};

export const PENDING_QUERY_KEY = "eve_pending_query_item";

export function fmtExact(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  return Number(value).toLocaleString("zh-CN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function fmtInt(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  return Math.round(Number(value)).toLocaleString("zh-CN");
}
