/** 高阶业务弹窗共享的计划行、搜索命中与时长格式化。 */
export interface SimplePlanRow {
  id: number;
  product_type_id?: number;
  product_name?: string;
  blueprint_name?: string;
  runs?: number;
  parallels?: number;
  category?: string;
  me?: number;
  te?: number;
  executor?: string;
  facility?: string;
  status?: string;
}

export interface SuggestItem {
  type_id: number;
  zh_name?: string;
  en_name?: string;
  name?: string;
  blueprint_type_id?: number;
  bp_zh_name?: string;
  bp_en_name?: string;
}

export function fmtDurShort(sec?: number | null): string {
  const s = Math.max(0, Math.floor(Number(sec || 0)));
  if (s <= 0) return "0m";
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (d > 0) return `${d}d ${h}h ${m}m`;
  if (h > 0) return `${h}h ${m}m`;
  return `${Math.max(1, m)}m`;
}
