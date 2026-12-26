/** PLEX 与 SP 面板的数值格式化与色调辅助函数。 */

import { fmtIsk } from "../../../../lib/api";

export function fmtSignedIsk(val: number | null | undefined, digits = 0): string {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) return "—";
  const n = Number(val);
  const prefix = n > 0 ? "+" : "";
  return `${prefix}${fmtIsk(n, digits)}`;
}

export function fmtSignedPct(val: number | null | undefined, digits = 1): string {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) return "—";
  const n = Number(val);
  return `${n > 0 ? "+" : ""}${n.toFixed(digits)}%`;
}

export function valueToneClass(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) return "text-[var(--text-secondary)]";
  if (val > 0) return "text-[var(--accent-green)]";
  if (val < 0) return "text-[var(--accent-red)]";
  return "text-[var(--text-primary)]";
}

export function pctToneBadge(pct: number | null | undefined): "green" | "yellow" | "red" | "neutral" {
  if (pct === null || pct === undefined || !Number.isFinite(Number(pct))) return "neutral";
  if (pct <= 30) return "green";
  if (pct >= 70) return "red";
  return "yellow";
}
