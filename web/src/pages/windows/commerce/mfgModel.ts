/**
 * 可制造物品浏览器的常量、本地偏好读取与核算明细文案格式化。
 */

import { fmtNum } from "../../../lib/api";
import i18n from "../../../i18n";
import type { MfgCategoryOption, MfgFilterOption, MfgRow } from "./types";

export const MFG_SETTINGS_KEY = "eve_mfg_browser_settings_v1";
export const DASH = "—";
export const DEFAULT_LIMIT_OPTIONS = [500, 2000, 0] as const;

export const DEFAULT_CATEGORIES: MfgCategoryOption[] = [
  { key: "all", labelKey: "windows.common.all" },
  { key: "t1", labelKey: "windows.commerce.mfg.categories.t1" },
  { key: "t2", labelKey: "windows.commerce.mfg.categories.t2" },
  { key: "faction", labelKey: "windows.commerce.mfg.categories.faction" },
  { key: "reaction", labelKey: "windows.commerce.mfg.categories.reaction" },
];

export const DEFAULT_STOCK_FILTERS: MfgFilterOption[] = [
  { key: "all", labelKey: "windows.common.all" },
  { key: "in_stock", labelKey: "windows.commerce.mfg.stockFilters.inStock" },
  { key: "has_orders", labelKey: "windows.commerce.mfg.stockFilters.hasOrders" },
  { key: "both", labelKey: "windows.commerce.mfg.stockFilters.both" },
  { key: "no_blueprint", labelKey: "windows.commerce.mfg.stockFilters.noBlueprint" },
  { key: "has_bpo", labelKey: "windows.commerce.mfg.stockFilters.hasBpo" },
  { key: "has_bpc_inventable", labelKey: "windows.commerce.mfg.stockFilters.hasBpcInventable" },
  { key: "in_plan", labelKey: "windows.commerce.mfg.stockFilters.inPlan" },
];

export const DEFAULT_SALES_FILTERS: MfgFilterOption[] = [
  { key: "all", labelKey: "windows.common.all" },
  { key: "1", label: "≥1" },
  { key: "10", label: "≥10" },
  { key: "100", label: "≥100" },
  { key: "1000", label: "≥1000" },
];

/** 返回核算明细弹窗的文本：有状态时输出状态说明，否则输出评分、利润与成本明细。 */
export function formatBreakdownText(row: MfgRow): string {
  const b = row.breakdown ?? {};
  if (row.status) {
    const tips: Record<string, string> = {
      no_blueprint: i18n.t("windows.commerce.mfg.breakdown.tips.noBlueprint"),
      no_price: i18n.t("windows.commerce.mfg.breakdown.tips.noPrice"),
      no_mats: i18n.t("windows.commerce.mfg.breakdown.tips.noMats"),
      no_materials: i18n.t("windows.commerce.mfg.breakdown.tips.noMats"),
      no_depth: i18n.t("windows.commerce.mfg.breakdown.tips.noDepth"),
    };
    return i18n.t("windows.commerce.mfg.breakdown.status", {
      status: tips[row.status] ?? row.status_text ?? row.status,
    });
  }
  const lines = [
    i18n.t("windows.commerce.mfg.breakdown.score", { value: Number(row.score ?? 0).toFixed(0) }),
    i18n.t("windows.commerce.mfg.breakdown.profitPerRun", { value: fmtNum(row.profit_per_run ?? 0, 0) }),
    i18n.t("windows.commerce.mfg.breakdown.margin", { value: Number(row.margin_pct ?? 0).toFixed(1) }),
    i18n.t("windows.commerce.mfg.breakdown.profitPerHour", { value: fmtNum(row.isk_per_hour ?? 0, 0) }),
    i18n.t("windows.commerce.mfg.breakdown.materialCost", { value: fmtNum(b.material_cost ?? 0, 0) }),
  ];
  if (b.run_cost) lines.push(i18n.t("windows.commerce.mfg.breakdown.runCost", { value: fmtNum(b.run_cost, 0) }));
  if (b.install_fee) {
    lines.push(i18n.t("windows.commerce.mfg.breakdown.installFee", { value: fmtNum(b.install_fee, 0) }));
  }
  if (b.broker_fee) {
    lines.push(i18n.t("windows.commerce.mfg.breakdown.brokerFee", { value: fmtNum(b.broker_fee, 0) }));
  }
  if (b.sales_tax) {
    lines.push(i18n.t("windows.commerce.mfg.breakdown.salesTax", { value: fmtNum(b.sales_tax, 0) }));
  }
  return lines.join("\n");
}

/** 读取 localStorage 中持久化的浏览器偏好；解析失败时返回空对象。 */
export function loadMfgPrefs(): Record<string, unknown> {
  try {
    const raw = localStorage.getItem(MFG_SETTINGS_KEY);
    if (raw) return JSON.parse(raw) as Record<string, unknown>;
  } catch {
    // ignore
  }
  return {};
}

export interface DurationPlanResult {
  runs: number;
  estHours: number;
  exceedsTarget: boolean;
}

/**
 * 按目标生产时长与 TE 修正自动换算单线流程数。
 * @param runsPerDay 查询阶段返回的日产流程数（对应 queryBpTe）。
 * @param targetHours 目标单线耗时（小时）。
 * @param queryBpTe 查询阶段的蓝图 TE（0-20）。
 * @param dialogTe 弹窗中实际选定的蓝图 TE（0-20）。
 * @param rounding floor=不超时优先，ceil=满载优先。
 * @returns 推荐流程数（最小 1）、预计单线耗时及是否单流程已超目标时长。
 */
export function calcRunsForDuration(
  runsPerDay: number,
  targetHours: number,
  queryBpTe: number,
  dialogTe: number,
  rounding: "floor" | "ceil" = "floor"
): DurationPlanResult {
  if (
    !Number.isFinite(runsPerDay) ||
    runsPerDay <= 0 ||
    !Number.isFinite(targetHours) ||
    targetHours <= 0
  ) {
    return { runs: 1, estHours: 0, exceedsTarget: false };
  }
  const queryFactor = 1 - Math.max(0, Math.min(20, Number(queryBpTe) || 0)) / 100;
  const dialogFactor = 1 - Math.max(0, Math.min(20, Number(dialogTe) || 0)) / 100;
  const effectiveRunsPerDay = runsPerDay * (queryFactor / Math.max(dialogFactor, 0.01));
  if (!Number.isFinite(effectiveRunsPerDay) || effectiveRunsPerDay <= 0) {
    return { runs: 1, estHours: 0, exceedsTarget: false };
  }
  const raw = (effectiveRunsPerDay * targetHours) / 24;
  const runs = Math.max(1, rounding === "ceil" ? Math.ceil(raw) : Math.floor(raw));
  const estHours = (runs / effectiveRunsPerDay) * 24;
  return {
    runs,
    estHours,
    exceedsTarget: estHours > targetHours + 0.01,
  };
}
