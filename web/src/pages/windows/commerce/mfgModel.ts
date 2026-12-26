/**
 * 可制造物品浏览器的常量、本地偏好读取与核算明细文案格式化。
 */

import { fmtNum } from "../../../lib/api";
import type { MfgCategoryOption, MfgFilterOption, MfgRow } from "./types";

export const MFG_SETTINGS_KEY = "eve_mfg_browser_settings_v1";
export const DASH = "—";

export const DEFAULT_CATEGORIES: MfgCategoryOption[] = [
  { key: "all", label: "全部" },
  { key: "t1", label: "T1制造" },
  { key: "t2", label: "T2发明" },
  { key: "faction", label: "势力" },
  { key: "reaction", label: "反应" },
];

export const DEFAULT_STOCK_FILTERS: MfgFilterOption[] = [
  { key: "all", label: "全部" },
  { key: "in_stock", label: "库中有" },
  { key: "has_orders", label: "有挂单" },
  { key: "both", label: "库中有且有挂单" },
  { key: "no_blueprint", label: "无蓝图" },
  { key: "has_bpo", label: "有原图待拷贝" },
  { key: "has_bpc_inventable", label: "有拷贝待发明" },
  { key: "in_plan", label: "正在制造" },
];

export const DEFAULT_SALES_FILTERS: MfgFilterOption[] = [
  { key: "all", label: "全部" },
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
      no_blueprint: "此物品没有制造蓝图",
      no_price: "查不到价格数据",
      no_mats: "蓝图无材料数据",
      no_materials: "蓝图无材料数据",
      no_depth: "市场无买单",
    };
    return `状态: ${tips[row.status] ?? row.status_text ?? row.status}`;
  }
  const lines = [
    `评分: ${Number(row.score ?? 0).toFixed(0)}`,
    `单批利润: ${fmtNum(row.profit_per_run ?? 0, 0)} ISK`,
    `利润率: ${Number(row.margin_pct ?? 0).toFixed(1)}%`,
    `每小时利润: ${fmtNum(row.isk_per_hour ?? 0, 0)} ISK`,
    `材料成本: ${fmtNum(b.material_cost ?? 0, 0)} ISK`,
  ];
  if (b.run_cost) lines.push(`运行成本: ${fmtNum(b.run_cost, 0)} ISK`);
  if (b.install_fee) lines.push(`安装费: ${fmtNum(b.install_fee, 0)} ISK`);
  if (b.broker_fee) lines.push(`经纪人费: ${fmtNum(b.broker_fee, 0)} ISK`);
  if (b.sales_tax) lines.push(`销售税: ${fmtNum(b.sales_tax, 0)} ISK`);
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
