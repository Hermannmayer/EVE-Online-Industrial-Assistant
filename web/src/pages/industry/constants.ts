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
  { value: "sell", label: "industry.priceType.sell" },
  { value: "buy", label: "industry.priceType.buy" },
];

export const STATUS_OPTIONS = ["全部", "待排", "运行中", "待下线", "已完成"] as const;
export const STATUS_OPTION_KEYS: Record<string, string> = {
  "全部": "industry.statusFilter.all",
  "待排": "industry.statusFilter.pending",
  "运行中": "industry.statusFilter.running",
  "待下线": "industry.statusFilter.ready",
  "已完成": "industry.statusFilter.completed",
};
export const CATEGORY_OPTIONS = [
  { value: "", label: "industry.category.all" },
  { value: "manufacturing", label: "industry.category.manufacturing" },
  { value: "copying", label: "industry.category.copying" },
  { value: "invention", label: "industry.category.invention" },
  { value: "reaction", label: "industry.category.reaction" },
  { value: "research", label: "industry.category.research" },
] as const;

export const STATUS_LABELS: Record<string, string> = {
  pending: "industry.status.pending",
  in_progress: "industry.status.inProgress",
  ready: "industry.status.ready",
  completed: "industry.status.completed",
  running: "industry.status.inProgress",
  done: "industry.status.completed",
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
  { index: 0, group: "core", title: "☐", defaultWidth: 34, minWidth: 30, align: "center", sortable: true, numeric: true, sortKey: "materials_ready" },
  { index: 1, group: "detail", title: "industry.columns.category", defaultWidth: 46, minWidth: 40, align: "center", sortable: true, sortKey: "category" },
  { index: 2, group: "detail", title: "industry.columns.icon", defaultWidth: 44, minWidth: 40, align: "center", sortable: false },
  { index: 3, group: "core", title: "industry.columns.product", defaultWidth: 230, minWidth: 180, align: "left", sortable: true, sortKey: "product_name" },
  { index: 4, group: "detail", title: "industry.columns.notes", defaultWidth: 110, minWidth: 56, align: "left", sortable: true, sortKey: "notes" },
  { index: 5, group: "detail", title: "industry.columns.group", defaultWidth: 54, minWidth: 44, align: "center", sortable: true, numeric: true, sortKey: "group_id" },
  { index: 6, group: "detail", title: "industry.columns.childLevel", defaultWidth: 48, minWidth: 40, align: "center", sortable: true, numeric: true, sortKey: "child_level" },
  { index: 7, group: "core", title: "industry.columns.status", defaultWidth: 96, minWidth: 68, align: "center", sortable: true, sortKey: "status" },
  { index: 8, group: "wide", title: "industry.columns.character", defaultWidth: 96, minWidth: 56, align: "left", sortable: true, sortKey: "char_name" },
  { index: 9, group: "core", title: "industry.columns.runs", defaultWidth: 70, minWidth: 52, align: "center", sortable: true, numeric: true, sortKey: "runs" },
  { index: 10, group: "wide", title: "industry.columns.blueprint", defaultWidth: 152, minWidth: 96, align: "left", sortable: true, numeric: true, sortKey: "me_level" },
  { index: 11, group: "core", title: "industry.columns.duration", defaultWidth: 96, minWidth: 64, align: "left", sortable: true, numeric: true, sortKey: "calculated_time" },
  { index: 12, group: "detail", title: "industry.columns.capacity", defaultWidth: 88, minWidth: 56, align: "right", sortable: true, numeric: true, sortKey: "daily_output" },
  { index: 13, group: "detail", title: "industry.columns.facility", defaultWidth: 104, minWidth: 56, align: "right", sortable: true, sortKey: "facility" },
  { index: 14, group: "wide", title: "industry.columns.output", defaultWidth: 92, minWidth: 56, align: "right", sortable: true, sortKey: "output_hangar" },
  { index: 15, group: "core", title: "industry.columns.cost", defaultWidth: 102, minWidth: 64, align: "right", sortable: true, numeric: true, sortKey: "material_cost" },
  { index: 16, group: "detail", title: "industry.columns.makeCostPerUnit", defaultWidth: 102, minWidth: 76, align: "right", sortable: true, numeric: true, sortKey: "make_cost" },
  { index: 17, group: "core", title: "industry.columns.profit", defaultWidth: 102, minWidth: 64, align: "right", sortable: true, numeric: true, sortKey: "profit" },
  { index: 18, group: "detail", title: "industry.columns.marketMargin", defaultWidth: 90, minWidth: 74, align: "right", sortable: true, numeric: true, sortKey: "market_margin" },
  { index: 19, group: "detail", title: "industry.columns.personalMargin", defaultWidth: 90, minWidth: 74, align: "right", sortable: true, numeric: true, sortKey: "personal_margin" },
];

export const COMPACT_COL_INDICES = new Set<number>([0, 3, 9, 11, 7, 15, 17]);
export const WIDE_COL_ORDER: number[] = [8, 10, 14];
export const WIDE_COL_INDICES = new Set<number>(WIDE_COL_ORDER);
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
