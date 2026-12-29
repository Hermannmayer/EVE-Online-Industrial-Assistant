/** 市场脉搏子面板共用的纯格式化与取值函数。 */

import type { TFunction } from "i18next";

export function formatMultibuyClean(name: string, qty = 1): string {
  const cleanName = String(name || "").replace(/\*+$/g, "").trim();
  if (!cleanName) return "";
  return `${cleanName} ${Math.max(1, Math.round(qty))}`;
}

export function fmtPct(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
  const n = Number(v);
  return `${n > 0 ? "+" : ""}${n.toFixed(digits)}%`;
}

export function pctTone(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(Number(v)) || Number(v) === 0) {
    return "text-[var(--text-secondary)]";
  }
  return Number(v) > 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]";
}

export function numOrNull(raw: unknown): number | null {
  if (raw === null || raw === undefined || raw === "") return null;
  const n = Number(raw);
  return Number.isFinite(n) ? n : null;
}

export function strOr(raw: unknown, fallback = ""): string {
  if (raw === null || raw === undefined) return fallback;
  return String(raw);
}

export function verdictMeta(
  verdict: string | undefined,
  t: TFunction
): { label: string; tone: string } {
  switch (verdict) {
    case "two_sided":
      return { label: t("monitor.pulse.verdictTwoSided"), tone: "text-[var(--accent-green)]" };
    case "take_orders":
      return { label: t("monitor.pulse.verdictTakeOrders"), tone: "text-[var(--accent-cyan)]" };
    case "avoid_thin":
    case "thin_market":
      return { label: t("monitor.pulse.verdictThinMarket"), tone: "text-[var(--accent-yellow)]" };
    case "no_data":
      return { label: t("monitor.pulse.verdictNoData"), tone: "text-[var(--text-secondary)]" };
    default:
      return {
        label: verdict || t("monitor.pulse.verdictDefault"),
        tone: "text-[var(--text-bright)]",
      };
  }
}

export const CHAIN_COLORS = ["#ff6b2b", "#22d3ee", "#34d399", "#f5b82e", "#a78bfa", "#ff4d5a"];
