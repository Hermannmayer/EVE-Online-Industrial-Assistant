/** 工业制造页的静态选项、图标元数据与计划表列定义。 */

import type { PlanColumnDef } from "./types";

export interface CategoryIconMeta {
  icon: string;
  color: string;
  fallback: string;
  tint?: string;
}

export const DEFAULT_HUBS = ["Jita", "Amarr", "Dodixie", "Rens", "Hek"];
export const DEFAULT_PRICE_TYPES = [
  { value: "sell", label: "卖单" },
  { value: "buy", label: "买单" },
];

export const STATUS_OPTIONS = ["全部", "待排", "运行中", "待下线", "已完成"] as const;
export const CATEGORY_OPTIONS = [
  { value: "", label: "全部类别" },
  { value: "manufacturing", label: "制造" },
  { value: "copying", label: "拷贝" },
  { value: "invention", label: "发明" },
  { value: "reaction", label: "反应" },
  { value: "research", label: "研究" },
] as const;

export const STATUS_LABELS: Record<string, string> = {
  pending: "待生产",
  in_progress: "生产中",
  ready: "待下线",
  completed: "已完成",
  running: "生产中",
  done: "已完成",
};

export const CATEGORY_ICON_META: Record<string, CategoryIconMeta> = {
  manufacturing: { icon: "gear-six-fill", color: "var(--text-secondary)", fallback: "⚙" },
  copying: {
    icon: "clipboard-text-fill",
    color: "var(--accent-cyan)",
    fallback: "📋",
    tint: "color-mix(in srgb, var(--accent-cyan) 18%, transparent)",
  },
  invention: {
    icon: "lightbulb-fill",
    color: "var(--accent-purple)",
    fallback: "💡",
    tint: "color-mix(in srgb, var(--accent-purple) 18%, transparent)",
  },
  reaction: {
    icon: "flask-fill",
    color: "var(--accent-green)",
    fallback: "⚗",
    tint: "color-mix(in srgb, var(--accent-green) 18%, transparent)",
  },
  research: {
    icon: "flask-fill",
    color: "var(--accent-yellow)",
    fallback: "🔬",
    tint: "color-mix(in srgb, var(--accent-yellow) 18%, transparent)",
  },
};

export const GANTT_BAR_COLORS = [
  "var(--primary)",
  "var(--accent-green)",
  "var(--accent-orange)",
  "var(--accent-cyan)",
  "var(--accent-red)",
  "var(--accent-purple)",
];

export const PLAN_COLUMNS: PlanColumnDef[] = [
  { index: 0, title: "☐", defaultWidth: 34, minWidth: 30, align: "center", sortable: true, numeric: true, sortKey: "materials_ready" },
  { index: 1, title: "类别", defaultWidth: 46, minWidth: 40, align: "center", sortable: true, sortKey: "category" },
  { index: 2, title: "图标", defaultWidth: 44, minWidth: 40, align: "center", sortable: false },
  { index: 3, title: "产品", defaultWidth: 230, minWidth: 180, align: "left", sortable: true, sortKey: "product_name" },
  { index: 4, title: "备注", defaultWidth: 110, minWidth: 56, align: "left", sortable: true, sortKey: "notes" },
  { index: 5, title: "组号", defaultWidth: 54, minWidth: 44, align: "center", sortable: true, numeric: true, sortKey: "group_id" },
  { index: 6, title: "子级", defaultWidth: 48, minWidth: 40, align: "center", sortable: true, numeric: true, sortKey: "child_level" },
  { index: 7, title: "状态", defaultWidth: 96, minWidth: 68, align: "center", sortable: true, sortKey: "status" },
  { index: 8, title: "人物", defaultWidth: 96, minWidth: 56, align: "left", sortable: true, sortKey: "char_name" },
  { index: 9, title: "流程", defaultWidth: 70, minWidth: 52, align: "center", sortable: true, numeric: true, sortKey: "runs" },
  { index: 10, title: "蓝图", defaultWidth: 152, minWidth: 96, align: "left", sortable: true, numeric: true, sortKey: "me_level" },
  { index: 11, title: "时长", defaultWidth: 96, minWidth: 64, align: "left", sortable: true, numeric: true, sortKey: "calculated_time" },
  { index: 12, title: "产能", defaultWidth: 88, minWidth: 56, align: "right", sortable: true, numeric: true, sortKey: "daily_output" },
  { index: 13, title: "设施", defaultWidth: 104, minWidth: 56, align: "right", sortable: true, sortKey: "facility" },
  { index: 14, title: "输出", defaultWidth: 92, minWidth: 56, align: "right", sortable: true, sortKey: "output_hangar" },
  { index: 15, title: "成本", defaultWidth: 102, minWidth: 64, align: "right", sortable: true, numeric: true, sortKey: "material_cost" },
  { index: 16, title: "自制成本/件", defaultWidth: 102, minWidth: 76, align: "right", sortable: true, numeric: true, sortKey: "make_cost" },
  { index: 17, title: "利润", defaultWidth: 102, minWidth: 64, align: "right", sortable: true, numeric: true, sortKey: "profit" },
  { index: 18, title: "市场利润率%", defaultWidth: 90, minWidth: 74, align: "right", sortable: true, numeric: true, sortKey: "market_margin" },
  { index: 19, title: "个人利润率%", defaultWidth: 90, minWidth: 74, align: "right", sortable: true, numeric: true, sortKey: "personal_margin" },
];

export const COMPACT_COL_INDICES = new Set<number>([0, 3, 9, 11, 7, 15, 17]);
export const COMPACT_COL_WIDTHS: Record<number, number> = {
  0: 30,
  3: 220,
  9: 84,
  11: 68,
  7: 96,
  15: 76,
  17: 136,
};

export const TABLE_MODE_KEY = "eve_ind_table_mode";
export const TABLE_PREF_KEY = "eve_ind_plan_table_v1";
