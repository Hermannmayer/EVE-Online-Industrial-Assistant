/** 多物品横向对比弹窗的响应模型、展示常量与单元格格式化。 */
import type { TFunction } from "i18next";
import { fmtIsk } from "../../../lib/api";

export type CompareMode = "manufacturing" | "trade" | "reaction";

export interface CompareInputItem {
  type_id: number;
  name?: string;
}

export interface CompareColumn {
  title: string;
  width: number;
  key: string;
}

export interface CompareResultRow {
  type_id: number;
  name: string;
  icon_url?: string;
  status?: string;
  [key: string]: unknown;
}

export interface CompareResponse {
  mode: CompareMode;
  hub: string;
  columns: CompareColumn[];
  rows: CompareResultRow[];
  valid_count: number;
  best: CompareResultRow | null;
  csv_headers?: string[];
  csv_rows?: string[][];
  csv_text?: string;
}

export const COMPARE_MODE_LABELS: { key: CompareMode; labelKey: string }[] = [
  { key: "manufacturing", labelKey: "dialogs.advanced.compareModel.modeManufacturing" },
  { key: "trade", labelKey: "dialogs.advanced.compareModel.modeTrade" },
  { key: "reaction", labelKey: "dialogs.advanced.compareModel.modeReaction" },
];

const COMPARE_STATUS_KEYS: Record<string, string> = {
  no_blueprint: "dialogs.advanced.compareModel.statusNoBlueprint",
  no_price: "dialogs.advanced.compareModel.statusNoPrice",
  no_materials: "dialogs.advanced.compareModel.statusNoMaterials",
  no_depth: "dialogs.advanced.compareModel.statusNoDepth",
};

export function formatCompareCell(key: string, value: unknown, t: TFunction): string {
  if (value === null || value === undefined || value === "") {
    return key === "status" ? t("dialogs.advanced.compareModel.statusOk") : "—";
  }
  if (key === "status") {
    const statusKey = COMPARE_STATUS_KEYS[String(value)];
    return statusKey ? t(statusKey) : String(value);
  }
  if (key === "name") return String(value);
  if (typeof value === "number") {
    if (key === "margin") return `${value.toFixed(2)}%`;
    if (key === "score" || key === "runs_per_day") return value.toFixed(2);
    return fmtIsk(value, 2);
  }
  return String(value);
}
