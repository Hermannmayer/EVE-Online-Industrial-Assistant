/** 多物品横向对比弹窗的响应模型、展示常量与单元格格式化。 */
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

export const COMPARE_MODE_LABELS: { key: CompareMode; label: string }[] = [
  { key: "manufacturing", label: "制造" },
  { key: "trade", label: "贸易" },
  { key: "reaction", label: "反应" },
];

const COMPARE_STATUS_TEXT: Record<string, string> = {
  no_blueprint: "无蓝图",
  no_price: "无价格",
  no_materials: "无材料",
  no_depth: "市场无买单",
};

export function formatCompareCell(key: string, value: unknown): string {
  if (value === null || value === undefined || value === "") return key === "status" ? "正常" : "—";
  if (key === "status") return COMPARE_STATUS_TEXT[String(value)] ?? String(value);
  if (key === "name") return String(value);
  if (typeof value === "number") {
    if (key === "margin") return `${value.toFixed(2)}%`;
    if (key === "score" || key === "runs_per_day") return value.toFixed(2);
    return fmtIsk(value, 2);
  }
  return String(value);
}
