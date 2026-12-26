/**
 * 查看器窗口共享的格式化、参数解析、排序比较与 CSV 工具。
 */

import type { SortDir } from "./types";
import i18n from "../../../i18n";

export function fmtDurationSec(sec: number): string {
  const total = Math.max(0, Math.round(sec));
  if (total === 0) return "0s";
  const d = Math.floor(total / 86400);
  const h = Math.floor((total % 86400) / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const parts: string[] = [];
  if (d > 0) parts.push(i18n.t("windows.time.days", { count: d }));
  if (h > 0) parts.push(i18n.t("windows.time.hours", { count: h }));
  if (m > 0) parts.push(i18n.t("windows.time.minutes", { count: m }));
  if (s > 0 && d === 0) parts.push(i18n.t("windows.time.seconds", { count: s }));
  return parts.join(i18n.resolvedLanguage?.startsWith("en") ? " " : "");
}

export function fmtPrice(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  const n = Number(value);
  if (Math.abs(n) >= 1) {
    return n.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  return n.toFixed(6).replace(/0+$/, "").replace(/\.$/, "") || "0";
}

export function fmtPct(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  return `${Number(value).toFixed(2)}%`;
}

export function parseIntParam(raw: string | null, fallback = 0): number {
  const n = Number(raw);
  return Number.isFinite(n) ? Math.trunc(n) : fallback;
}

export const INPUT_CLS =
  "h-7 px-2 text-[12px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]";

export function compareSortValues(
  a: number | string | null | undefined,
  b: number | string | null | undefined,
  dir: SortDir
): number {
  const aNil = a === null || a === undefined || (typeof a === "number" && Number.isNaN(a));
  const bNil = b === null || b === undefined || (typeof b === "number" && Number.isNaN(b));
  if (aNil && bNil) return 0;
  if (aNil) return 1;
  if (bNil) return -1;
  const factor = dir === "asc" ? 1 : -1;
  if (typeof a === "string" || typeof b === "string") {
    return String(a).localeCompare(String(b), "zh-CN") * factor;
  }
  return (a - b) * factor;
}

/** 将表头与二维行数据序列化为 RFC 4180 CSV 文本。 */
export function toCsvText(headers: string[], rows: (string | number | null | undefined)[][]): string {
  const esc = (v: string | number | null | undefined) => {
    const s = v === null || v === undefined ? "" : String(v);
    return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [headers.map(esc).join(","), ...rows.map((r) => r.map(esc).join(","))].join("\n");
}
