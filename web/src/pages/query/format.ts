/** 查询页的格式化、颜色映射与市场树过滤工具。 */

import type { MarketTreeNode } from "./types";

export const HISTORY_STORAGE_KEY = "eve_query_search_history_v2";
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

export function tokenToCssColor(token: string | undefined): string {
  switch (token) {
    case "ACCENT_RED":
      return "var(--accent-red)";
    case "ACCENT_GREEN":
      return "var(--accent-green)";
    case "ACCENT_YELLOW":
      return "var(--accent-yellow)";
    case "ACCENT_ORANGE":
      return "var(--accent-orange)";
    case "ACCENT_CYAN":
      return "var(--accent-cyan)";
    case "ACCENT_PURPLE":
      return "var(--accent-purple)";
    case "PRIMARY":
      return "var(--primary)";
    case "TEXT_SECONDARY":
      return "var(--text-secondary)";
    default:
      return "var(--text-primary)";
  }
}

export function tokenToHex(token: string | undefined): string {
  switch (token) {
    case "ACCENT_RED":
      return "#ff4d5a";
    case "ACCENT_GREEN":
      return "#34d399";
    case "ACCENT_YELLOW":
      return "#f5b82e";
    case "ACCENT_ORANGE":
      return "#fb923c";
    case "ACCENT_CYAN":
      return "#22d3ee";
    case "ACCENT_PURPLE":
      return "#a78bfa";
    case "PRIMARY":
      return "#ff6b2b";
    default:
      return "#cbd5e1";
  }
}

export function formatAxisMoney(val: number): string {
  const abs = Math.abs(val);
  if (abs >= 1e9) return `${(val / 1e9).toFixed(1)}B`;
  if (abs >= 1e6) return `${(val / 1e6).toFixed(1)}M`;
  if (abs >= 1e3) return `${(val / 1e3).toFixed(0)}K`;
  return String(Math.round(val));
}

export function filterVisibleTreeNodes(
  nodes: MarketTreeNode[],
  expanded: Set<number>
): (MarketTreeNode & { hasChildren: boolean; expanded: boolean })[] {
  const out: (MarketTreeNode & { hasChildren: boolean; expanded: boolean })[] = [];
  let collapsedAt: number | null = null;
  for (const node of nodes) {
    if (collapsedAt !== null && node.depth > collapsedAt) continue;
    collapsedAt = null;
    const hasKids = Boolean(node.hasChildren ?? node.has_children);
    const isExpanded = expanded.has(node.id);
    out.push({ ...node, hasChildren: hasKids, expanded: isExpanded });
    if (hasKids && !isExpanded) collapsedAt = node.depth;
  }
  return out;
}

export function formatWalletDisplay(raw: number | string | null | undefined): string {
  if (raw === null || raw === undefined) return "";
  const cleaned = typeof raw === "string" ? raw.replace(/,/g, "").trim() : String(raw);
  if (!cleaned) return "";
  const n = Number(cleaned);
  if (!Number.isFinite(n)) return typeof raw === "string" ? raw : "";
  return n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
