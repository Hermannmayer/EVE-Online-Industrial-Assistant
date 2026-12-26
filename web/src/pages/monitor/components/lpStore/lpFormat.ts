/** LP 商店面板的数值格式化与文本清洗纯函数。 */

import { fmtIsk } from "../../../../lib/api";

export function stripMultibuyAsterisk(text: string): string {
  return text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => {
      const m = line.match(/^(.+?)\s+(\d+(?:\.\d+)?)$/);
      if (m) return `${m[1].replace(/\*+$/, "").trim()} ${m[2]}`;
      return line.replace(/\*+$/, "").trim();
    })
    .join("\n");
}

export function valueToneClass(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) return "text-[var(--text-secondary)]";
  if (val > 0) return "text-[var(--accent-green)]";
  if (val < 0) return "text-[var(--accent-red)]";
  return "text-[var(--text-primary)]";
}

export function fmtSignedIsk(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) return "—";
  const n = Number(val);
  return `${n > 0 ? "+" : ""}${fmtIsk(n, 0)}`;
}
