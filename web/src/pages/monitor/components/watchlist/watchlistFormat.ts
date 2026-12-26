/** 关注列表面板的常量与展示格式化纯函数。 */

import type { HubOption } from "../../types/watchlist";

export const DEFAULT_HUBS: HubOption[] = [
  { name: "Jita", region_id: 10000002 },
  { name: "Amarr", region_id: 10000043 },
  { name: "Dodixie", region_id: 10000032 },
  { name: "Rens", region_id: 10000030 },
  { name: "Hek", region_id: 10000042 },
];

export const SORT_OPTIONS = [
  { value: "updated", label: "最近更新" },
  { value: "alert", label: "预警优先" },
  { value: "chg_desc", label: "较加入涨幅 ↓" },
  { value: "chg_asc", label: "较加入涨幅 ↑" },
  { value: "name", label: "名称 A-Z" },
] as const;

export const ALERT_POLL_MS = 60_000;

export function formatMultibuyClean(name: string, qty = 1): string {
  const cleanName = String(name || "").replace(/\*+$/g, "").trim();
  if (!cleanName) return "";
  return `${cleanName} ${Math.max(1, Math.round(qty))}`;
}

export function fmtPct(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
  const n = Number(v);
  return `${n > 0 ? "+" : ""}${n.toFixed(2)}%`;
}

export function pctClass(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(Number(v)) || Number(v) === 0) {
    return "text-[var(--text-secondary)]";
  }
  return Number(v) > 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]";
}

export function fmtDistBadge(side: "buy" | "sell", distPct: number | null | undefined, triggered: boolean): string {
  if (distPct === null || distPct === undefined || Number.isNaN(Number(distPct))) return "";
  const n = Number(distPct);
  if (triggered && ((side === "buy" && n <= 0) || (side === "sell" && n <= 0))) {
    return side === "buy" ? "买触发" : "卖触发";
  }
  const absStr = Math.abs(n) >= 100 ? `${Math.round(n)}%` : `${n.toFixed(1)}%`;
  return side === "buy" ? `距买${absStr}` : `距卖${absStr}`;
}
