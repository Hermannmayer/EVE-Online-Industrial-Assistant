/** AI 投资简报面板的作用域与画像选项、快捷追问及格式化工具。 */

import type { BriefCard, BriefHistoryRow, BriefScope } from "../../types/aiInvestment";

export const SCOPE_OPTIONS: Array<{ key: BriefScope; label: string }> = [
  { key: "market", label: "综合大盘" },
  { key: "watchlist", label: "我的关注" },
  { key: "inventory", label: "我的机库与产线" },
];

export const CAPITAL_OPTIONS = [
  { key: "lt10b", label: "<10亿" },
  { key: "10-50b", label: "10–50亿" },
  { key: "50-200b", label: "50–200亿" },
  { key: "gt200b", label: ">200亿" },
] as const;

export const FOCUS_OPTIONS = [
  { key: "manufacturing", label: "T1/T2 制造" },
  { key: "faction_lp", label: "势力与LP" },
  { key: "materials", label: "原料囤货" },
  { key: "hauling", label: "跨区搬砖" },
] as const;

export const RISK_OPTIONS = [
  { key: "conservative", label: "稳健" },
  { key: "balanced", label: "均衡" },
  { key: "aggressive", label: "激进" },
] as const;

export const QUICK_PROMPTS: Record<BriefScope, string[]> = {
  market: [
    "本周适合囤什么原料？",
    "当前大盘哪个产业链毛利扩张最明显？",
    "当前拔脑农场盈亏分析",
    "帮我挑高流动性 LP 变现品",
  ],
  watchlist: [
    "我关注的物品哪些接近买点？",
    "关注清单里哪些风险偏高需警惕？",
    "对比我关注标的的近期流动性与价差",
    "帮我规划关注物品的分批建仓/止盈",
  ],
  inventory: [
    "诊断我机库哪些货该优先清仓",
    "我的活跃制造计划原料成本有何变动？",
    "当前库存有哪些物料急需低位补料？",
    "机库现有材料最适合转产什么成品？",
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

export function directionBadge(dir: string | undefined): { label: string; tone: "green" | "red" | "purple" | "neutral" } | null {
  const d = String(dir || "").toLowerCase();
  if (d === "long") return { label: "做多", tone: "green" };
  if (d === "short") return { label: "看空", tone: "red" };
  if (d === "arb") return { label: "套利", tone: "purple" };
  if (d === "neutral") return { label: "观望", tone: "neutral" };
  return null;
}

export function categoryTone(cat: string | undefined): "cyan" | "yellow" | "green" | "purple" | "red" | "primary" {
  const s = String(cat || "");
  if (s.includes("产线") || s.includes("制造")) return "cyan";
  if (s.includes("止盈") || s.includes("清仓") || s.includes("库存")) return "yellow";
  if (s.includes("建仓") || s.includes("囤货") || s.includes("进料") || s.includes("机会")) return "green";
  if (s.includes("套利") || s.includes("周期") || s.includes("LP")) return "purple";
  if (s.includes("风险")) return "red";
  return "primary";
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
