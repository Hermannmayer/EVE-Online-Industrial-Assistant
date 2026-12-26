/** 关注列表面板的常量与展示格式化纯函数。 */

import type { TFunction } from "i18next";
import type { HubOption } from "../../types/watchlist";

export const DEFAULT_HUBS: HubOption[] = [
  { name: "Jita", region_id: 10000002 },
  { name: "Amarr", region_id: 10000043 },
  { name: "Dodixie", region_id: 10000032 },
  { name: "Rens", region_id: 10000030 },
  { name: "Hek", region_id: 10000042 },
];

export const SORT_OPTIONS = [
  { value: "updated", labelKey: "monitor.watchlist.sort.updated" },
  { value: "alert", labelKey: "monitor.watchlist.sort.alert" },
  { value: "chg_desc", labelKey: "monitor.watchlist.sort.chgDesc" },
  { value: "chg_asc", labelKey: "monitor.watchlist.sort.chgAsc" },
  { value: "name", labelKey: "monitor.watchlist.sort.name" },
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

export function fmtDistBadge(
  t: TFunction,
  side: "buy" | "sell",
  distPct: number | null | undefined,
  triggered: boolean
): string {
  if (distPct === null || distPct === undefined || Number.isNaN(Number(distPct))) return "";
  const n = Number(distPct);
  if (triggered && ((side === "buy" && n <= 0) || (side === "sell" && n <= 0))) {
    return side === "buy"
      ? t("monitor.watchlist.badge.buyTriggered")
      : t("monitor.watchlist.badge.sellTriggered");
  }
  const absStr = Math.abs(n) >= 100 ? `${Math.round(n)}%` : `${n.toFixed(1)}%`;
  return side === "buy"
    ? t("monitor.watchlist.badge.distToBuy", { dist: absStr })
    : t("monitor.watchlist.badge.distToSell", { dist: absStr });
}
