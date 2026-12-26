/** AI 投资简报面板的作用域与画像选项、快捷追问及格式化工具。 */

import type { BriefCard, BriefHistoryRow, BriefScope } from "../../types/aiInvestment";

export const SCOPE_OPTIONS: Array<{ key: BriefScope; labelKey: string }> = [
  { key: "market", labelKey: "monitor.ai.scopeMarket" },
  { key: "watchlist", labelKey: "monitor.ai.scopeWatchlist" },
  { key: "inventory", labelKey: "monitor.ai.scopeInventory" },
];

export const CAPITAL_OPTIONS = [
  { key: "lt10b", labelKey: "monitor.ai.capitalLt10b" },
  { key: "10-50b", labelKey: "monitor.ai.capital10to50b" },
  { key: "50-200b", labelKey: "monitor.ai.capital50to200b" },
  { key: "gt200b", labelKey: "monitor.ai.capitalGt200b" },
] as const;

export const FOCUS_OPTIONS = [
  { key: "manufacturing", labelKey: "monitor.ai.focusManufacturing" },
  { key: "faction_lp", labelKey: "monitor.ai.focusFactionLp" },
  { key: "materials", labelKey: "monitor.ai.focusMaterials" },
  { key: "hauling", labelKey: "monitor.ai.focusHauling" },
] as const;

export const RISK_OPTIONS = [
  { key: "conservative", labelKey: "monitor.ai.riskConservative" },
  { key: "balanced", labelKey: "monitor.ai.riskBalanced" },
  { key: "aggressive", labelKey: "monitor.ai.riskAggressive" },
] as const;

export const QUICK_PROMPT_KEYS: Record<BriefScope, string[]> = {
  market: [
    "monitor.ai.promptMarketStock",
    "monitor.ai.promptMarketMargin",
    "monitor.ai.promptMarketSkillFarm",
    "monitor.ai.promptMarketLp",
  ],
  watchlist: [
    "monitor.ai.promptWatchBuyPoint",
    "monitor.ai.promptWatchRisk",
    "monitor.ai.promptWatchLiquidity",
    "monitor.ai.promptWatchPlan",
  ],
  inventory: [
    "monitor.ai.promptInvClear",
    "monitor.ai.promptInvMaterialCost",
    "monitor.ai.promptInvRestock",
    "monitor.ai.promptInvConvert",
  ],
};

export function cleanItemName(name: string): string {
  return name.replace(/\*+$/g, "").trim();
}

export function cardTypeId(card: BriefCard): number {
  return Number(card.typeId ?? card.type_id ?? 0) || 0;
}

export function cardItemName(card: BriefCard): string {
  return String(card.itemName || card.item_name || card.title || cardTypeId(card) || "").trim();
}

export function numOpt(v: unknown): number | null {
  const n = Number(v);
  return v !== null && v !== undefined && Number.isFinite(n) && n > 0 ? n : null;
}

export function directionBadge(dir: string | undefined): { labelKey: string; tone: "green" | "red" | "purple" | "neutral" } | null {
  const d = String(dir || "").toLowerCase();
  if (d === "long") return { labelKey: "monitor.ai.directionLong", tone: "green" };
  if (d === "short") return { labelKey: "monitor.ai.directionShort", tone: "red" };
  if (d === "arb") return { labelKey: "monitor.ai.directionArbitrage", tone: "purple" };
  if (d === "neutral") return { labelKey: "monitor.ai.directionNeutral", tone: "neutral" };
  return null;
}

type CategoryTone = "cyan" | "yellow" | "green" | "purple" | "red" | "primary";

const CATEGORY_TOKEN_TONES: Record<string, CategoryTone> = {
  ACCENT_CYAN: "cyan",
  ACCENT_ORANGE: "yellow",
  ACCENT_YELLOW: "yellow",
  ACCENT_GREEN: "green",
  ACCENT_PURPLE: "purple",
  ACCENT_RED: "red",
};

export function categoryTone(cat: string | undefined): CategoryTone {
  const s = String(cat || "");
  if (s.includes("产线") || s.includes("制造")) return "cyan";
  if (s.includes("止盈") || s.includes("清仓") || s.includes("库存")) return "yellow";
  if (s.includes("建仓") || s.includes("囤货") || s.includes("进料") || s.includes("机会")) return "green";
  if (s.includes("套利") || s.includes("周期") || s.includes("LP")) return "purple";
  if (s.includes("风险")) return "red";
  return "primary";
}

export function cardCategoryTone(card: BriefCard): CategoryTone {
  const token = String((card as BriefCard & { categoryToken?: string }).categoryToken || "").trim().toUpperCase();
  return CATEGORY_TOKEN_TONES[token] ?? categoryTone(card.category);
}

export function riskTone(risk: string | undefined): "red" | "yellow" | "green" | "neutral" {
  const s = String(risk || "").toLowerCase();
  if (s.includes("高") || s === "high") return "red";
  if (s.includes("中") || s === "med" || s === "medium") return "yellow";
  if (s.includes("低") || s === "low") return "green";
  return "neutral";
}

export function historyRowTid(row: BriefHistoryRow): number {
  return Number(row.typeId ?? row.type_id ?? 0) || 0;
}
