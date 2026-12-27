/** 估价页的数值格式化与工具栏常量。 */

import type { EstimateHistoryEntry, EstimateRow, EstimateTotals } from "./types";

export const REFINE_MODES = [
  { key: "station", isPlayer: false },
  { key: "player", isPlayer: true },
] as const;

export const DISCOUNT_PRESETS = [
  { label: "90%", value: 0.9 },
  { label: "95%", value: 0.95 },
  { label: "100%", value: 1.0 },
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
export const PENDING_ESTIMATE_TEXT_KEY = "eve_pending_estimate_text";
export const ESTIMATE_HISTORY_KEY = "eve_estimate_history_v1";
export const ESTIMATE_HISTORY_LIMIT = 20;

const SOURCE_FORMAT_LABELS: Record<string, string> = {
  hangar: "机库/货舱",
  cargo: "机库/货舱",
  inventory: "机库/货舱",
  assets: "机库/货舱",
  contract: "合同详情",
  contracts: "合同详情",
  eft: "EFT 装配",
  fit: "EFT 装配",
  fitting: "EFT 装配",
  multibuy: "多买清单",
  wallet: "钱包记录",
  journal: "钱包记录",
  transactions: "钱包记录",
  market: "市场订单",
  plain: "自由文本",
  text: "自由文本",
};

/** 将后端返回的 source_format 转换为可读中文标签。 */
export function formatSourceLabel(raw?: string | null): string {
  const key = String(raw || "").trim();
  if (!key) return "";
  return SOURCE_FORMAT_LABELS[key.toLowerCase()] || key;
}

/** 紧凑格式化 ISK 数值（带 K/M/B 后缀）。 */
export function fmtShortIsk(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  const num = Number(value);
  const abs = Math.abs(num);
  const sign = num < 0 ? "-" : "";
  if (abs >= 1e9) return `${sign}${(abs / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `${sign}${(abs / 1e6).toFixed(2)}M`;
  if (abs >= 1e3) return `${sign}${(abs / 1e3).toFixed(1)}K`;
  return `${sign}${abs.toFixed(0)}`;
}

/** 格式化估价历史时间戳为 MM-DD HH:mm。 */
export function fmtHistoryTime(ts: number): string {
  const d = new Date(ts);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** 从 localStorage 读取估价历史（最多 20 条）。 */
export function loadEstimateHistory(): EstimateHistoryEntry[] {
  try {
    const raw = window.localStorage.getItem(ESTIMATE_HISTORY_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.slice(0, ESTIMATE_HISTORY_LIMIT).filter((item) => item && typeof item.rawText === "string");
  } catch {
    return [];
  }
}

/** 写入估价历史到 localStorage（去重相邻同文本，保留最近 20 条）。 */
export function saveEstimateHistory(entries: EstimateHistoryEntry[]): void {
  try {
    window.localStorage.setItem(ESTIMATE_HISTORY_KEY, JSON.stringify(entries.slice(0, ESTIMATE_HISTORY_LIMIT)));
  } catch {
    // 忽略配额或隐私模式异常
  }
}

/** 将估价行导出为 Multibuy 文本（每行 `名称 x数量`）。 */
export function buildMultibuyText(rows: EstimateRow[]): string {
  return rows
    .filter((r) => r.matched && r.name)
    .map((r) => `${r.name} x${Math.max(1, Math.round(r.qty || 1))}`)
    .join("\n");
}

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
