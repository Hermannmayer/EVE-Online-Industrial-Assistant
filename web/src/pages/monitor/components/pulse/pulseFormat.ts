/** 市场脉搏子面板共用的纯格式化与取值函数。 */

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

export function verdictMeta(verdict?: string): { label: string; tone: string } {
  switch (verdict) {
    case "two_sided":
      return { label: "双边挂单（1-Tick 套利）", tone: "text-[var(--accent-green)]" };
    case "take_orders":
      return { label: "直接吃单成交更划算", tone: "text-[var(--accent-cyan)]" };
    case "thin_market":
      return { label: "流动性偏薄，谨慎挂单", tone: "text-[var(--accent-yellow)]" };
    case "no_data":
      return { label: "行情数据不足", tone: "text-[var(--text-secondary)]" };
    default:
      return { label: verdict || "市场挂单参考", tone: "text-[var(--text-bright)]" };
  }
}

export const CHAIN_COLORS = ["#ff6b2b", "#22d3ee", "#34d399", "#f5b82e", "#a78bfa", "#ff4d5a"];
