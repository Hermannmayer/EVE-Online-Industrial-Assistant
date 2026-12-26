/** 经典 MER 面板的百分比、色调与行标识格式化工具。 */

export function cleanItemName(name: string): string {
  return name.replace(/\*+$/g, "").trim();
}

export function fmtPct(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return "—";
  const n = Number(v);
  return `${n > 0 ? "+" : ""}${n.toFixed(digits)}%`;
}

export function pctToneClass(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return "text-[var(--text-secondary)]";
  if (v > 0.01) return "text-[var(--accent-green)]";
  if (v < -0.01) return "text-[var(--accent-red)]";
  return "text-[var(--text-secondary)]";
}

export function diagToneClass(tone: string | undefined): string {
  const t = String(tone || "").toLowerCase();
  if (t.includes("green") || t === "positive" || t === "ok") return "text-[var(--accent-green)]";
  if (t.includes("red") || t === "danger" || t === "negative") return "text-[var(--accent-red)]";
  if (t.includes("yellow") || t.includes("orange") || t === "warn") return "text-[var(--accent-yellow)]";
  if (t.includes("cyan") || t === "info") return "text-[var(--accent-cyan)]";
  return "text-[var(--text-primary)]";
}

export function rowTid(row: { typeId?: number; type_id?: number }): number {
  return Number(row.typeId ?? row.type_id ?? 0) || 0;
}
