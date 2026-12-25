/**
 * 工业制造主工作台 IndustryPage：5 区布局 + 20 列树形计划表 + 真 BOM 甘特图 + 库存可开工反查，
 * 对接 api/routes/industry.py 全部核心接口与弹窗契约，逐项对齐 ui_qml/qml/pages/IndustryPage.qml。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard, formatBlueprintGameName, isDesktopEnv, openToolWindow } from "../../lib/desktop";
import { RhineBadge, RhineButton, RhineCard, RhineInput, RhineSearchField, RhineSplitView } from "../../components/ui/RhineControls";
import { RhineDialog } from "../../components/ui/RhineDialog";
import { RhineIcon, ItemIcon } from "../../components/ui/RhineIcon";
import { RhineContextMenu, type RhineMenuItem } from "../../components/ui/RhineContextMenu";
import { RhineDataTable } from "../../components/table/RhineDataTable";
import { BlueprintAuditDialog, type BlueprintAuditResp } from "./BlueprintAuditDialog";
import { PlanWorkbenchDrawer } from "./PlanWorkbenchDrawer";
import {
  AddPlanDialog,
  BlueprintPickerDialog,
  CharUsageDialog,
  ChildParallelDialog,
  CompletePlansDialog,
  CostBreakdownDialog,
  MaterialCoverageDialog,
  PartialStartDialog,
  PlanEditDialog,
  ResearchCostDialog,
  SummaryTableDialog,
  type IndustryPlanRow,
} from "../../components/dialogs/IndustryDialogs";
import {
  MassParallelDialog,
  DecomposeDialog,
  ResearchCopyInventionDialog,
  type SimplePlanRow,
} from "../../components/dialogs/AdvancedDialogs";
import {
  InventionOutcomeDialog,
  PlanMaterialsDialog,
  StartableFillDialog,
  type StartableCandidate,
} from "../../components/dialogs/ExtendedDialogs";
import { useShellStore } from "../../stores/useShellStore";

/** 扩展行业计划行：补齐 /api/industry/plans 返回的 20 列与树形/研究派生字段。 */
interface ExtendedPlanRow extends IndustryPlanRow {
  icon_type_id?: number;
  group_id?: number;
  group_number?: number;
  child_level?: number;
  sub_level?: number;
  indent?: number;
  parent_id?: number | null;
  has_children?: boolean;
  _synthetic?: boolean;
  has_image?: boolean;
  line_levels?: [number, number][];
  bound_blueprint_ids?: number[];
  assigned_blueprint_id?: number | null;
  bound_capacity?: number;
  need_blueprints?: number;
  bp_runs?: number | null;
  make_cost?: number | null;
  market_margin?: number;
  personal_margin?: number;
  daily_output?: number;
  material_waiting?: number;
  material_status?: string | null;
  material_short_tip?: string;
  activity_id?: string;
  activity_label?: string;
  job_kind?: string;
  category_symbol?: string;
  decryptor_type_id?: number | null;
  success_rate?: number | null;
  is_cost_only?: boolean;
  total_cost?: number;
  unit_research_cost?: number;
  expected_runs?: number;
  runs_per_bpc?: number;
  time_per_job?: number;
  downstream_available?: boolean;
  downstream_product_type_id?: number;
  downstream_product_name?: string;
  downstream_margin?: number;
  output_me?: number;
  output_te?: number;
  sub_savings?: number | null;
  sub_outsource_total?: number | null;
  sub_sell_short?: boolean;
  sub_reason?: string;
  children_bp_short_count?: number;
  children_bp_missing_runs?: number;
  children_bp_short_details?: string[];
  bp_total_runs_needed?: number;
  bp_bound_runs?: number;
  bp_missing_runs?: number;
  max_production_limit?: number;
}

interface PlanStats {
  total: number;
  running: number;
  pending: number;
  ready: number;
  prepared_lines: number;
  prep_buy_isk: number;
  prep_buy_vol: number;
}

interface PlansResponse {
  items?: ExtendedPlanRow[];
  total?: number;
  shown?: number;
  stats?: PlanStats;
}

interface PriceSettings {
  mat_hub: string;
  mat_price_type: "sell" | "buy" | "tiered";
  mat_mult: number;
  prod_hub: string;
  prod_price_type: "sell" | "buy";
  prod_mult: number;
  hubs?: string[];
  price_types?: { value: string; label: string }[];
}

interface GanttRow {
  planId: number;
  plan_id: number;
  name: string;
  product_name: string;
  indent: number;
  group_id: number;
  activity: string;
  activity_label: string;
  category: string;
  status: string;
  start: number;
  duration: number;
  start_hours: number;
  duration_hours: number;
  end_hours: number;
  endText: string;
  end_text: string;
}

interface GanttResponse {
  rows: GanttRow[];
  axis_start_ms: number;
  total_hours: number;
  max_hours: number;
}

interface StartableItem extends StartableCandidate {
  product_type_id: number;
  product_name: string;
  name: string;
  blueprint_type_id: number;
  me_level: number;
  te_level: number;
  runs: number;
  missing: [number, number][];
  missing_count: number;
  material_count: number;
  selected?: boolean;
}

interface StartableResponse {
  hangar_id: number | null;
  solar_system_id: number | null;
  items: StartableItem[];
  count: number;
}

interface HangarOption {
  id: number;
  name: string;
}

interface SuggestHit {
  type_id: number;
  zh_name: string;
  en_name: string;
}

const DEFAULT_HUBS = ["Jita", "Amarr", "Dodixie", "Rens", "Hek"];
const DEFAULT_PRICE_TYPES = [
  { value: "sell", label: "卖单" },
  { value: "buy", label: "买单" },
];

const STATUS_OPTIONS = ["全部", "待排", "运行中", "待下线", "已完成"] as const;
const CATEGORY_OPTIONS = [
  { value: "", label: "全部类别" },
  { value: "manufacturing", label: "制造" },
  { value: "copying", label: "拷贝" },
  { value: "invention", label: "发明" },
  { value: "reaction", label: "反应" },
  { value: "research", label: "研究" },
] as const;

const STATUS_LABELS: Record<string, string> = {
  pending: "待生产",
  in_progress: "生产中",
  ready: "待下线",
  completed: "已完成",
  running: "生产中",
  done: "已完成",
};

const CATEGORY_ICON_META: Record<string, { icon: string; color: string; fallback: string; tint?: string }> = {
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

const GANTT_BAR_COLORS = [
  "var(--primary)",
  "var(--accent-green)",
  "var(--accent-orange)",
  "var(--accent-cyan)",
  "var(--accent-red)",
  "var(--accent-purple)",
];

const isRunningStatus = (st?: string) => st === "in_progress" || st === "running";
const isReadyStatus = (st?: string) => st === "ready" || st === "completing";
const isDoneStatus = (st?: string) => st === "completed" || st === "done";

/** 20 列元数据：严格对齐 ui_qml/models/industry_models.py::_HEADERS 顺序。 */
interface PlanColumnDef {
  index: number;
  title: string;
  defaultWidth: number;
  minWidth: number;
  align: "left" | "center" | "right";
  stretch?: boolean;
  sortable: boolean;
  numeric?: boolean;
  sortKey?: string;
}

const PLAN_COLUMNS: PlanColumnDef[] = [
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

const COMPACT_COL_INDICES = new Set<number>([0, 3, 9, 11, 7, 15, 17]);
const COMPACT_COL_WIDTHS: Record<number, number> = {
  0: 30,
  3: 220,
  9: 84,
  11: 68,
  7: 96,
  15: 76,
  17: 136,
};

function getMarginTierMeta(mv: number): { cls: string; prefix: string } {
  if (mv >= 45) {
    return { cls: "bg-fuchsia-500/20 text-fuchsia-500 border-fuchsia-500/60 font-bold", prefix: "★ " };
  }
  if (mv >= 25) {
    return { cls: "bg-sky-500/20 text-sky-500 border-sky-500/60 font-bold", prefix: "" };
  }
  if (mv >= 10) {
    return { cls: "bg-emerald-500/20 text-emerald-500 border-emerald-500/60 font-semibold", prefix: "" };
  }
  if (mv >= 0) {
    return { cls: "bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-[var(--border)]", prefix: "" };
  }
  return { cls: "bg-red-500/20 text-red-500 border-red-500/60 font-semibold", prefix: "" };
}
const TABLE_MODE_KEY = "eve_ind_table_mode";
const TABLE_PREF_KEY = "eve_ind_plan_table_v1";

function fmtDhms(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds || 0));
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (d > 0) return `${d}d${h}h${m}m`;
  if (h > 0) return `${h}h${m}m`;
  return `${m}m`;
}

const RunningCountdownCell: React.FC<{ initialSec: number }> = ({ initialSec }) => {
  const [rem, setRem] = useState(initialSec);
  useEffect(() => {
    setRem(initialSec);
    if (initialSec <= 0) return;
    const t = window.setInterval(() => {
      if (document.hidden) return;
      setRem((prev) => prev - 1);
    }, 1000);
    return () => window.clearInterval(t);
  }, [initialSec]);
  if (rem <= 0) return <span className="text-[var(--accent-red)] font-medium">已超时</span>;
  return <span className="text-[var(--accent-cyan)] tabular-nums">剩余 {fmtDhms(rem)}</span>;
};

function fmtMmDd(ms: number): string {
  const d = new Date(ms);
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const dd = String(d.getDate()).padStart(2, "0");
  return `${mm}-${dd}`;
}

function boundLineCapacity(p: ExtendedPlanRow): number {
  if (p.bound_capacity !== undefined && p.bound_capacity !== null) return Number(p.bound_capacity);
  const bound = p.bound_blueprint_ids || [];
  if (bound.length > 0) return bound.length;
  return p.assigned_blueprint_id ? 1 : 0;
}

function getLineLevels(p: ExtendedPlanRow): [number, number][] {
  const me = Number(p.me_level ?? p.me ?? 0);
  const te = Number(p.te_level ?? p.te ?? 0);
  const levels = (p.line_levels || []).map(([a, b]): [number, number] => [Number(a), Number(b)]);
  return levels.some(([a, b]) => a !== me || b !== te) ? levels : [];
}

function getBlueprintCellInfo(p: ExtendedPlanRow): { text: string; tip: string } {
  const levels = getLineLevels(p);
  let me = Number(p.me_level ?? p.me ?? 0);
  let te = Number(p.te_level ?? p.te ?? 0);
  const uniqueLevels = new Set(levels.map(([a, b]) => `${a}-${b}`));
  const mixed = uniqueLevels.size > 1 ? "≠" : "";
  if (levels.length > 0) {
    me = Math.min(...levels.map(([a]) => a));
    te = Math.min(...levels.map(([, b]) => b));
  }
  const hasImg = p.has_image ? "有图" : "没图";
  const need = Number(p.need_blueprints ?? 1);
  const cap = boundLineCapacity(p);
  const bpMark = cap >= need ? ` ✔${cap}/${need}` : need > 0 ? ` 差${need - cap}张` : "";
  const tip =
    levels.length > 0
      ? `各并行线按各自绑定蓝图等级结算：\n${levels.map(([a, b], idx) => `第 ${idx + 1} 条线：ME ${a} / TE ${b}`).join("\n")}\n（列中显示最低值）`
      : p.bp_runs === null && cap > 0
      ? "已绑定原图 (BPO)，可覆盖全部产线。点击管理蓝图绑定。"
      : p.bp_runs !== undefined && p.bp_runs !== null
      ? `已绑定蓝图可用流程：${p.bp_runs}。点击管理蓝图绑定。`
      : "点击绑定库存蓝图";
  return { text: `${me}-${te}${mixed}[${hasImg}]${bpMark}`, tip };
}

function getStatusDisplay(p: ExtendedPlanRow): { text: string; tip: string; isShort: boolean; isWaiting: boolean } {
  const st = (p.status || "pending").toLowerCase();
  if (st === "pending") {
    const waiting = Number(p.material_waiting || 0);
    if (waiting > 0) {
      return { text: `等待 ${waiting} 条子项`, tip: "前置子项尚未完成或排产", isShort: false, isWaiting: true };
    }
    if (p.material_status === "short") {
      return { text: "材料不足", tip: p.material_short_tip || "库存材料不足以启动此计划", isShort: true, isWaiting: false };
    }
  }
  return {
    text: STATUS_LABELS[st] || st,
    tip: "",
    isShort: false,
    isWaiting: false,
  };
}

function toSimplePlan(p: ExtendedPlanRow): SimplePlanRow {
  return {
    id: p.id,
    product_type_id: p.product_type_id,
    product_name: p.product_name,
    blueprint_name: p.bp_name,
    runs: p.runs,
    parallels: p.parallels,
    category: p.category,
    me: p.me_level ?? p.me ?? 0,
    te: p.te_level ?? p.te ?? 0,
    executor: p.char_name ?? p.character,
    facility: p.facility,
    status: p.status,
  };
}

function readTablePrefs(): { widths: Record<number, number>; hidden: number[] } {
  try {
    const raw = window.localStorage.getItem(TABLE_PREF_KEY);
    if (!raw) return { widths: {}, hidden: [] };
    const parsed = JSON.parse(raw) as { widths?: Record<string, number>; hidden?: number[] };
    const widths: Record<number, number> = {};
    if (parsed.widths) {
      for (const [k, v] of Object.entries(parsed.widths)) {
        const idx = Number(k);
        if (Number.isInteger(idx) && Number.isFinite(v) && v >= 24) widths[idx] = v;
      }
    }
    return { widths, hidden: Array.isArray(parsed.hidden) ? parsed.hidden : [] };
  } catch {
    return { widths: {}, hidden: [] };
  }
}

export const IndustryPage: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);
  const askAi = useShellStore((s) => s.askAi);
  const industryEventTick = useShellStore(
    (s) =>
      (s.eventVersion.plans_changed || 0) +
      (s.eventVersion.inventory_changed || 0) +
      (s.eventVersion.prices_updated || 0) +
      (s.eventVersion.hangar_config_changed || 0) +
      (s.eventVersion.char_config_changed || 0)
  );
  const prevIndustryTick = useRef(industryEventTick);

  const [view, setView] = useState<"data" | "gantt" | "startable">("data");
  const [statusFilter, setStatusFilter] = useState<string>("全部");
  const [categoryFilter, setCategoryFilter] = useState<string>("");
  const [plans, setPlans] = useState<ExtendedPlanRow[]>([]);
  const [totalPlans, setTotalPlans] = useState(0);
  const [stats, setStats] = useState<PlanStats>({
    total: 0,
    running: 0,
    pending: 0,
    ready: 0,
    prepared_lines: 0,
    prep_buy_isk: 0,
    prep_buy_vol: 0,
  });

  // 价格源设置
  const [priceSettings, setPriceSettings] = useState<PriceSettings>({
    mat_hub: "Jita",
    mat_price_type: "sell",
    mat_mult: 1.0,
    prod_hub: "Jita",
    prod_price_type: "sell",
    prod_mult: 1.0,
    hubs: DEFAULT_HUBS,
    price_types: DEFAULT_PRICE_TYPES,
  });
  const [matMultDraft, setMatMultDraft] = useState("1.00");
  const [prodMultDraft, setProdMultDraft] = useState("1.00");
  const [refreshing, setRefreshing] = useState(false);
  const [optimizingAll, setOptimizingAll] = useState(false);
  const [bpAuditOpen, setBpAuditOpen] = useState(false);
  const [bpAuditMother, setBpAuditMother] = useState<{ id: number; name: string } | null>(null);
  const [bpAuditSummary, setBpAuditSummary] = useState<{ short_count: number; auto_fixable_count: number }>({
    short_count: 0,
    auto_fixable_count: 0,
  });
  const [slotSummary, setSlotSummary] = useState<{ total: number; running: number; planned: number; overloaded: number }>({
    total: 11,
    running: 0,
    planned: 0,
    overloaded: 0,
  });
  const [bpReuseStrategy, setBpReuseStrategy] = useState<"slot_saver" | "speed" | "clear_scraps">("slot_saver");
  const [targetChildHours, setTargetChildHours] = useState<number>(24);
  const [buyBrokerPct, setBuyBrokerPct] = useState<number>(2.0);
  const [buyBrokerSource, setBuyBrokerSource] = useState<string>("");
  const [buyBrokerIsManual, setBuyBrokerIsManual] = useState<boolean>(false);
  const [minBuyNetPct, setMinBuyNetPct] = useState<number>(2.0);
  const [minBuyNetIsk, setMinBuyNetIsk] = useState<number>(5_000_000);
  const [minMakeSavePct, setMinMakeSavePct] = useState<number>(5.0);
  const [minMakeSaveIsk, setMinMakeSaveIsk] = useState<number>(5_000_000);
  const [strategyDialogOpen, setStrategyDialogOpen] = useState(false);
  const [strategySaving, setStrategySaving] = useState(false);
  const [strategyDraft, setStrategyDraft] = useState({
    mat_hub: "Jita",
    mat_price_type: "tiered" as "sell" | "buy" | "tiered",
    mat_mult: "1.00",
    prod_hub: "Jita",
    prod_price_type: "sell" as "sell" | "buy",
    prod_mult: "1.00",
    buy_order_broker_pct: "2.0",
    min_buy_net_save_pct: "2.0",
    min_buy_net_save_m: "5",
    min_make_save_pct: "5.0",
    min_make_save_m: "5",
    target_child_hours: "72",
    bp_reuse_strategy: "slot_saver" as "slot_saver" | "speed" | "clear_scraps",
  });

  // 蓝图快速添加
  const [quickQuery, setQuickQuery] = useState("");
  const [quickHits, setQuickHits] = useState<SuggestHit[]>([]);

  // 甘特图状态
  const [ganttData, setGanttData] = useState<GanttResponse>({
    rows: [],
    axis_start_ms: Date.now(),
    total_hours: 48,
    max_hours: 48,
  });
  const [ganttPxPerHour, setGanttPxPerHour] = useState(12);
  const ganttScrollRef = useRef<HTMLDivElement>(null);

  // 可开工反查状态
  const [hangars, setHangars] = useState<HangarOption[]>([]);
  const [startableHangarId, setStartableHangarId] = useState<number>(0);
  const [startableActivity, setStartableActivity] = useState<"manufacturing" | "reaction">("manufacturing");
  const [onlyStartable, setOnlyStartable] = useState(true);
  const [startableItems, setStartableItems] = useState<StartableItem[]>([]);
  const [startableLoading, setStartableLoading] = useState(false);

  // 20 列树形表交互状态（默认折叠所有附属子项与共享分组，仅展示最终成品与独立 T1）
  const [expandedGroups, setExpandedGroups] = useState<Set<number>>(new Set());
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const [anchorRowId, setAnchorRowId] = useState<number | null>(null);
  const [sortCol, setSortCol] = useState<number>(-1);
  const [sortAsc, setSortAsc] = useState<boolean>(true);
  const [colWidths, setColWidths] = useState<Record<number, number>>(() => readTablePrefs().widths);
  const [hiddenCols, setHiddenCols] = useState<Set<number>>(() => new Set(readTablePrefs().hidden));
  const [editingCell, setEditingCell] = useState<{ planId: number; col: number; value: string } | null>(null);
  const [rowMenu, setRowMenu] = useState<{ x: number; y: number; row: ExtendedPlanRow; targets: ExtendedPlanRow[] } | null>(null);
  const [headerMenu, setHeaderMenu] = useState<{ x: number; y: number } | null>(null);
  const resizeStateRef = useRef<{ col: number; startX: number; startW: number } | null>(null);

  // 弹窗状态
  const [addOpen, setAddOpen] = useState(false);
  const [editingPlan, setEditingPlan] = useState<IndustryPlanRow | null>(null);
  const [batchEditingPlans, setBatchEditingPlans] = useState<IndustryPlanRow[]>([]);
  const [noteTarget, setNoteTarget] = useState<ExtendedPlanRow | null>(null);
  const [noteTargets, setNoteTargets] = useState<ExtendedPlanRow[]>([]);
  const [noteDraft, setNoteDraft] = useState("");
  const [costPlanId, setCostPlanId] = useState<number | null>(null);
  const [completeTargets, setCompleteTargets] = useState<IndustryPlanRow[]>([]);
  const [partialTarget, setPartialTarget] = useState<IndustryPlanRow | null>(null);
  const [summaryKind, setSummaryKind] = useState<"blueprints" | "materials" | "outputs" | null>(null);
  const [charUsageOpen, setCharUsageOpen] = useState(false);
  const [researchOpen, setResearchOpen] = useState(false);
  const [researchPrefill, setResearchPrefill] = useState<{
    mode?: "research_material" | "research_time" | "copying" | "invention";
    typeId?: number | null;
    name?: string;
    runs?: number;
    parallels?: number;
  } | null>(null);
  const [parallelTargets, setParallelTargets] = useState<SimplePlanRow[]>([]);
  const [decomposeTargets, setDecomposeTargets] = useState<SimplePlanRow[]>([]);
  const [inventionOutcomeTarget, setInventionOutcomeTarget] = useState<SimplePlanRow | null>(null);
  const [materialsTarget, setMaterialsTarget] = useState<SimplePlanRow | null>(null);
  const [startableFillOpen, setStartableFillOpen] = useState(false);
  const [blueprintTarget, setBlueprintTarget] = useState<ExtendedPlanRow | null>(null);
  const [childParallelTarget, setChildParallelTarget] = useState<ExtendedPlanRow | null>(null);
  const [childParallelIds, setChildParallelIds] = useState<number[]>([]);
  const [coverageOpen, setCoverageOpen] = useState(false);
  const [researchCostTarget, setResearchCostTarget] = useState<ExtendedPlanRow | null>(null);
  const [workbenchPlanId, setWorkbenchPlanId] = useState<number | null>(null);
  const [workbenchOpen, setWorkbenchOpen] = useState<boolean>(true);
  const [autoExpandBpSeq, setAutoExpandBpSeq] = useState(0);
  const openPlanBlueprintInline = (planId: number) => {
    setWorkbenchPlanId(planId);
    setWorkbenchOpen(true);
    setAutoExpandBpSeq((n) => n + 1);
  };
  const [tableMode, setTableMode] = useState<"compact" | "full">(() => {
    try {
      return window.localStorage.getItem(TABLE_MODE_KEY) === "full" ? "full" : "compact";
    } catch {
      return "compact";
    }
  });
  const [moreAddOpen, setMoreAddOpen] = useState(false);
  const [batchMenuOpen, setBatchMenuOpen] = useState(false);

  const loadPlans = useCallback(
    (silent = false) => {
      const qs = new URLSearchParams();
      if (statusFilter !== "全部") qs.set("status", statusFilter);
      if (categoryFilter) qs.set("category", categoryFilter);
      const suffix = qs.toString() ? `?${qs.toString()}` : "";
      void apiGet<PlansResponse>(`/api/industry/plans${suffix}`)
        .then((res) => {
          const items = Array.isArray(res.items) ? res.items : Array.isArray(res) ? (res as unknown as ExtendedPlanRow[]) : [];
          setPlans(items);
          setTotalPlans(Number(res.total ?? items.length));
          if (res.stats) setStats(res.stats);
        })
        .catch((err) => {
          if (!silent) pushToast("读取计划失败", String(err), "error");
        });
    },
    [statusFilter, categoryFilter, pushToast]
  );

  const loadBlueprintAuditSummary = useCallback(() => {
    void apiGet<BlueprintAuditResp>("/api/industry/plans/blueprint-audit")
      .then((res) => {
        setBpAuditSummary({
          short_count: Number(res.short_count ?? 0),
          auto_fixable_count: Number(res.auto_fixable_count ?? 0),
        });
      })
      .catch(() => {});
    void apiGet<{ lines?: { manufacturing?: { total: number; running: number; planned: number; overloaded: number } } }>(
      "/api/industry/plans/slot-summary"
    )
      .then((res) => {
        const m = res.lines?.manufacturing;
        if (m) {
          setSlotSummary({
            total: Number(m.total ?? 11),
            running: Number(m.running ?? 0),
            planned: Number(m.planned ?? 0),
            overloaded: Number(m.overloaded ?? 0),
          });
        }
      })
      .catch(() => {});
  }, []);

  const loadPriceSettings = useCallback(() => {
    void apiGet<
      PriceSettings & {
        target_child_hours?: number;
        bp_reuse_strategy?: "slot_saver" | "speed" | "clear_scraps";
        buy_order_broker_pct?: number;
        buy_order_broker_source?: string;
        buy_order_broker_is_manual?: boolean;
        min_buy_net_save_pct?: number;
        min_buy_net_save_isk?: number;
        min_make_save_pct?: number;
        min_make_save_isk?: number;
      }
    >("/api/industry/price-settings")
      .then((res) => {
        const matType =
          res.mat_price_type === "tiered" ? "tiered" : res.mat_price_type === "buy" ? "buy" : "sell";
        setPriceSettings({
          mat_hub: res.mat_hub || "Jita",
          mat_price_type: matType,
          mat_mult: Number(res.mat_mult ?? 1.0),
          prod_hub: res.prod_hub || "Jita",
          prod_price_type: res.prod_price_type === "buy" ? "buy" : "sell",
          prod_mult: Number(res.prod_mult ?? 1.0),
          hubs: res.hubs?.length ? res.hubs : DEFAULT_HUBS,
          price_types: res.price_types?.length ? res.price_types : DEFAULT_PRICE_TYPES,
        });
        if (typeof res.target_child_hours === "number") {
          setTargetChildHours(res.target_child_hours);
        }
        if (res.bp_reuse_strategy === "slot_saver" || res.bp_reuse_strategy === "speed" || res.bp_reuse_strategy === "clear_scraps") {
          setBpReuseStrategy(res.bp_reuse_strategy);
        }
        if (typeof res.buy_order_broker_pct === "number") setBuyBrokerPct(res.buy_order_broker_pct);
        if (typeof res.buy_order_broker_source === "string") setBuyBrokerSource(res.buy_order_broker_source);
        if (typeof res.buy_order_broker_is_manual === "boolean") setBuyBrokerIsManual(res.buy_order_broker_is_manual);
        if (typeof res.min_buy_net_save_pct === "number") setMinBuyNetPct(res.min_buy_net_save_pct);
        if (typeof res.min_buy_net_save_isk === "number") setMinBuyNetIsk(res.min_buy_net_save_isk);
        if (typeof res.min_make_save_pct === "number") setMinMakeSavePct(res.min_make_save_pct);
        if (typeof res.min_make_save_isk === "number") setMinMakeSaveIsk(res.min_make_save_isk);
        setMatMultDraft(Number(res.mat_mult ?? 1.0).toFixed(2));
        setProdMultDraft(Number(res.prod_mult ?? 1.0).toFixed(2));
      })
      .catch(() => {});
  }, []);

  const loadGantt = useCallback(() => {
    void apiGet<GanttResponse>("/api/industry/gantt")
      .then((res) => {
        setGanttData({
          rows: Array.isArray(res.rows) ? res.rows : [],
          axis_start_ms: Number(res.axis_start_ms || Date.now()),
          total_hours: Number(res.total_hours || res.max_hours || 48),
          max_hours: Number(res.max_hours || res.total_hours || 48),
        });
      })
      .catch((err) => pushToast("读取甘特图失败", String(err), "error"));
  }, [pushToast]);

  const loadStartable = useCallback(
    (hidOverride?: number) => {
      const hid = hidOverride !== undefined ? hidOverride : startableHangarId;
      const qs = new URLSearchParams();
      if (hid > 0) qs.set("hangar_id", String(hid));
      qs.set("activity", startableActivity);
      qs.set("limit", "120");
      qs.set("only_startable", String(onlyStartable));
      setStartableLoading(true);
      void apiGet<StartableResponse>(`/api/industry/startable?${qs.toString()}`)
        .then((res) => {
          setStartableItems(Array.isArray(res.items) ? res.items : []);
          if (!hid && res.hangar_id) setStartableHangarId(res.hangar_id);
        })
        .catch((err) => pushToast("库存反查失败", String(err), "error"))
        .finally(() => setStartableLoading(false));
    },
    [startableHangarId, startableActivity, onlyStartable, pushToast]
  );

  useEffect(() => {
    loadPriceSettings();
    loadBlueprintAuditSummary();
    void apiGet<{ items?: HangarOption[] }>("/api/inventory/hangars")
      .then((res) => {
        const list = res.items || [];
        setHangars(list);
        if (list.length > 0) setStartableHangarId((cur) => cur || list[0].id);
      })
      .catch(() => {});
  }, [loadPriceSettings]);

  useEffect(() => {
    loadPlans();
  }, [loadPlans]);

  useEffect(() => {
    if (view === "gantt") loadGantt();
    if (view === "startable") loadStartable();
  }, [view, loadGantt, loadStartable]);

  useEffect(() => {
    if (prevIndustryTick.current === industryEventTick) return;
    prevIndustryTick.current = industryEventTick;
    loadPlans(true);
    if (view === "gantt") loadGantt();
    if (view === "startable") loadStartable();
  }, [industryEventTick, view, loadPlans, loadGantt, loadStartable]);

  // 仅在页面可见时每 30 秒静默同步服务端到期状态（倒计时已下沉到独立子组件，不再每秒重绘整表）
  useEffect(() => {
    const syncTimer = window.setInterval(() => {
      if (!document.hidden) loadPlans(true);
    }, 30000);
    return () => window.clearInterval(syncTimer);
  }, [loadPlans]);

  // 持久化列宽与显隐
  useEffect(() => {
    try {
      window.localStorage.setItem(
        TABLE_PREF_KEY,
        JSON.stringify({ widths: colWidths, hidden: Array.from(hiddenCols) })
      );
    } catch {
      // 忽略存储配额限制
    }
  }, [colWidths, hiddenCols]);

  // 全局关闭右键菜单
  useEffect(() => {
    if (!rowMenu && !headerMenu) return;
    const closeAll = () => {
      setRowMenu(null);
      setHeaderMenu(null);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") closeAll();
    };
    window.addEventListener("mousedown", closeAll);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", closeAll);
      window.removeEventListener("keydown", onKey);
    };
  }, [rowMenu, headerMenu]);

  // 列宽拖拽监听
  useEffect(() => {
    const onMove = (e: MouseEvent) => {
      const st = resizeStateRef.current;
      if (!st) return;
      const meta = PLAN_COLUMNS[st.col];
      const next = Math.max(meta.minWidth, st.startW + (e.clientX - st.startX));
      setColWidths((prev) => ({ ...prev, [st.col]: Math.round(next) }));
    };
    const onUp = () => {
      resizeStateRef.current = null;
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    return () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
  }, []);

  const updatePriceSetting = async (patch: Partial<PriceSettings>) => {
    try {
      const res = await apiSend<{ ok: boolean; settings?: PriceSettings; recalculated?: number }>(
        "PATCH",
        "/api/industry/price-settings",
        { ...patch, recalculate: true }
      );
      if (res.settings) {
        setPriceSettings((prev) => ({ ...prev, ...res.settings }));
        setMatMultDraft(Number(res.settings.mat_mult ?? 1).toFixed(2));
        setProdMultDraft(Number(res.settings.prod_mult ?? 1).toFixed(2));
      }
      pushToast("价格源已更新", `已重算 ${res.recalculated ?? 0} 条活跃计划`, "success");
      loadPlans(true);
    } catch (err) {
      pushToast("更新价格源失败", String(err), "error");
    }
  };

  const handleRefreshPrices = async () => {
    setRefreshing(true);
    try {
      const res = await apiSend<{ updated?: number; type_count?: number }>("POST", "/api/industry/refresh-prices", {
        fetch_remote: false,
      });
      pushToast("价格与利润已刷新", `覆盖 ${res.type_count ?? 0} 种物品，重算 ${res.updated ?? 0} 条计划`, "success");
      loadPlans();
      if (view === "gantt") loadGantt();
    } catch (err) {
      pushToast("刷新失败", String(err), "error");
    } finally {
      setRefreshing(false);
    }
  };

  const handleSavePrices = async () => {
    try {
      const res = await apiSend<{ count?: number }>("POST", "/api/industry/save-prices");
      pushToast("价格快照已保存", `已记录 ${res.count ?? 0} 条物品价格快照`, "success");
    } catch (err) {
      pushToast("保存价格失败", String(err), "error");
    }
  };

  const handleQuickAdd = async (nameOrHit: string | SuggestHit) => {
    setQuickHits([]);
    setQuickQuery("");
    try {
      let tid = 0;
      let label = "";
      if (typeof nameOrHit === "string") {
        const clean = nameOrHit.split(" (")[0].split("（")[0].trim();
        if (!clean) return;
        const hits = await apiGet<SuggestHit[]>(`/api/query/suggest?q=${encodeURIComponent(clean)}&limit=5`);
        if (!hits || hits.length === 0) {
          pushToast("未找到物品", `未能匹配「${clean}」`, "warning");
          return;
        }
        tid = hits[0].type_id;
        label = hits[0].zh_name || hits[0].en_name;
      } else {
        tid = nameOrHit.type_id;
        label = nameOrHit.zh_name || nameOrHit.en_name;
      }
      await apiSend("POST", "/api/industry/plans", {
        product_type_id: tid,
        product_name: label,
        runs: 1,
        parallels: 1,
      });
      pushToast("快速添加成功", label, "success");
      loadPlans();
    } catch (err) {
      pushToast("添加失败", String(err), "error");
    }
  };

  const handlePatchPlan = async (planId: number, patch: Record<string, unknown>, toastTitle?: string) => {
    try {
      await apiSend("PATCH", `/api/industry/plans/${planId}`, patch);
      if (toastTitle) pushToast(toastTitle, `#${planId}`, "success");
      loadPlans(true);
    } catch (err) {
      pushToast("更新计划失败", String(err), "error");
    }
  };

  const handleBatchMaterialsReady = async (rows: ExtendedPlanRow[], ready: 0 | 1) => {
    const valid = rows.filter((r) => !r._synthetic && r.id > 0);
    if (valid.length === 0) return;
    try {
      await Promise.all(
        valid.map((r) => apiSend("PATCH", `/api/industry/plans/${r.id}`, { materials_ready: ready }))
      );
      pushToast(ready ? "已勾选备料" : "已取消备料", `共更新 ${valid.length} 条计划`, "success");
      loadPlans(true);
    } catch (err) {
      pushToast("更新备料状态失败", String(err), "error");
    }
  };

  const handleStatusAction = async (
    rows: ExtendedPlanRow[],
    action: "start" | "revert" | "reset_for_reuse",
    extra?: Record<string, unknown>
  ) => {
    const valid = rows.filter((r) => !r._synthetic && r.id > 0);
    if (valid.length === 0) return;
    let okCount = 0;
    let failMsg = "";
    for (const r of valid) {
      try {
        const res = await apiSend<{ ok?: boolean; message?: string; reason?: string }>(
          "POST",
          `/api/industry/plans/${r.id}/status`,
          { action, ...(extra ?? {}) }
        );
        if (res.ok) okCount += 1;
        else failMsg = res.message || res.reason || "操作被拒绝";
      } catch (err) {
        failMsg = String(err);
      }
    }
    const label = action === "start" ? "启动产线" : action === "revert" ? "撤销启动" : "重置复用";
    if (okCount > 0) {
      pushToast(label, `成功 ${okCount}/${valid.length} 条`, okCount === valid.length ? "success" : "warning");
      loadPlans();
    } else {
      pushToast(`${label}未生效`, failMsg || "状态流转失败", "warning");
    }
  };

  const handleDelete = async (rows: ExtendedPlanRow[]) => {
    const valid = rows.filter((r) => !r._synthetic && r.id > 0);
    if (valid.length === 0) return;
    const desc =
      valid.length === 1
        ? `#${valid[0].id} (${valid[0].product_name ?? valid[0].bp_name ?? ""})`
        : `${valid.length} 条选中的生产计划`;
    const ok = await useShellStore.getState().openConfirm({
      title: "删除生产计划",
      message: `确定删除 ${desc} 及其连带子项吗？（不会返还已扣库存材料）`,
      confirmText: "确认删除",
      danger: true,
    });
    if (!ok) return;
    let removed = 0;
    for (const r of valid) {
      try {
        const res = await apiSend<{ deleted_ids?: number[] }>("DELETE", `/api/industry/plans/${r.id}`);
        removed += res.deleted_ids?.length ?? 1;
      } catch (err) {
        pushToast("删除失败", String(err), "error");
      }
    }
    setSelectedIds(new Set());
    pushToast("已删除产线", `共移除 ${removed} 条记录`, "success");
    loadPlans();
  };

  const toggleGroupCollapse = (gid: number) => {
    setExpandedGroups((prev) => {
      const next = new Set(prev);
      if (next.has(gid)) next.delete(gid);
      else next.add(gid);
      return next;
    });
  };

  const childCounts = useMemo(() => {
    const byGroup: Record<number, number> = {};
    let shared = 0;
    for (const p of plans) {
      if (p._synthetic) continue;
      const gid = Number(p.group_id ?? p.group_number ?? 0);
      const lvl = Number(p.indent ?? p.child_level ?? p.sub_level ?? 0);
      if (gid === -1) {
        shared += 1;
      } else if (gid > 0 && lvl > 0) {
        byGroup[gid] = (byGroup[gid] || 0) + 1;
      }
    }
    return { byGroup, shared };
  }, [plans]);

  const allExpandableGroupIds = useMemo(() => {
    const ids = Object.keys(childCounts.byGroup).map(Number);
    if (childCounts.shared > 0) ids.push(-1);
    return ids;
  }, [childCounts]);

  const hasExpandedAny = allExpandableGroupIds.some((gid) => expandedGroups.has(gid));

  const toggleExpandAllGroups = () => {
    if (hasExpandedAny) {
      setExpandedGroups(new Set());
    } else {
      setExpandedGroups(new Set(allExpandableGroupIds));
    }
  };

  // 折叠过滤 + 树形 DFS + 排序后的可见行
  const visibleRows = useMemo(() => {
    const filtered = plans.filter((p) => {
      if (p._synthetic) return true;
      const gid = Number(p.group_id ?? p.group_number ?? 0);
      if (gid === -1) return expandedGroups.has(-1);
      const lvl = Number(p.indent ?? p.child_level ?? p.sub_level ?? 0);
      if (lvl === 0) return true;
      return expandedGroups.has(gid);
    });

    const sortDfsChildren = (
      mothers: ExtendedPlanRow[],
      children: ExtendedPlanRow[],
      cmp?: (a: ExtendedPlanRow, b: ExtendedPlanRow) => number
    ): ExtendedPlanRow[] => {
      if (children.length === 0) return mothers;
      const motherIds = new Set(mothers.map((m) => m.id));
      const childIds = new Set(children.map((c) => c.id));
      const byParent = new Map<number, ExtendedPlanRow[]>();
      const roots: ExtendedPlanRow[] = [];
      for (const ch of children) {
        const pid = Number(ch.parent_id ?? 0);
        if (pid && childIds.has(pid) && pid !== ch.id) {
          const list = byParent.get(pid) ?? [];
          list.push(ch);
          byParent.set(pid, list);
        } else if (pid && motherIds.has(pid)) {
          const list = byParent.get(pid) ?? [];
          list.push(ch);
          byParent.set(pid, list);
        } else {
          roots.push(ch);
        }
      }
      if (cmp) {
        roots.sort(cmp);
        for (const list of byParent.values()) list.sort(cmp);
      }
      const out: ExtendedPlanRow[] = [];
      const visited = new Set<number>();
      const emit = (node: ExtendedPlanRow) => {
        if (visited.has(node.id)) return;
        visited.add(node.id);
        out.push(node);
        for (const sub of byParent.get(node.id) ?? []) emit(sub);
      };
      for (const m of mothers) emit(m);
      for (const r of roots) emit(r);
      for (const ch of children) {
        if (!visited.has(ch.id)) out.push(ch);
      }
      return out;
    };

    const sharedHeader: ExtendedPlanRow[] = [];
    const sharedChildren: ExtendedPlanRow[] = [];
    const groupMap = new Map<number, { mothers: ExtendedPlanRow[]; children: ExtendedPlanRow[] }>();
    const groupOrder: number[] = [];
    const standalone: { idx: number; row: ExtendedPlanRow }[] = [];

    for (let i = 0; i < filtered.length; i += 1) {
      const row = filtered[i];
      const gid = Number(row.group_id ?? row.group_number ?? 0);
      const lvl = Number(row.child_level ?? row.sub_level ?? row.indent ?? 0);
      if (row._synthetic) {
        sharedHeader.push(row);
      } else if (gid === -1) {
        sharedChildren.push(row);
      } else if (gid > 0) {
        let bucket = groupMap.get(gid);
        if (!bucket) {
          bucket = { mothers: [], children: [] };
          groupMap.set(gid, bucket);
          groupOrder.push(gid);
        }
        if (lvl === 0) bucket.mothers.push(row);
        else bucket.children.push(row);
      } else {
        standalone.push({ idx: i, row });
      }
    }

    if (sortCol < 0) {
      const groupFirstIdx = new Map<number, number>();
      for (let i = 0; i < filtered.length; i += 1) {
        const row = filtered[i];
        const gid = Number(row.group_id ?? row.group_number ?? 0);
        if (!row._synthetic && gid > 0 && !groupFirstIdx.has(gid)) {
          groupFirstIdx.set(gid, i);
        }
      }
      const blocks: { idx: number; rows: ExtendedPlanRow[] }[] = [];
      for (const gid of groupOrder) {
        const bucket = groupMap.get(gid)!;
        blocks.push({
          idx: groupFirstIdx.get(gid) ?? 0,
          rows: sortDfsChildren(bucket.mothers, bucket.children),
        });
      }
      for (const s of standalone) {
        blocks.push({ idx: s.idx, rows: [s.row] });
      }
      blocks.sort((a, b) => a.idx - b.idx);
      return [...blocks.flatMap((b) => b.rows), ...sharedHeader, ...sharedChildren];
    }

    const colDef = PLAN_COLUMNS[sortCol];
    if (!colDef || !colDef.sortKey) return filtered;
    const key = colDef.sortKey;
    const dir = sortAsc ? 1 : -1;
    const compareRows = (a: ExtendedPlanRow, b: ExtendedPlanRow) => {
      const va = (a as unknown as Record<string, unknown>)[key];
      const vb = (b as unknown as Record<string, unknown>)[key];
      if (colDef.numeric) {
        const na = Number(va ?? (key === "make_cost" ? -Infinity : 0)) || 0;
        const nb = Number(vb ?? (key === "make_cost" ? -Infinity : 0)) || 0;
        return (na - nb) * dir;
      }
      return String(va ?? "").localeCompare(String(vb ?? ""), "zh-CN") * dir;
    };

    const blocks: { rep: ExtendedPlanRow; rows: ExtendedPlanRow[] }[] = [];
    for (const gid of groupOrder) {
      const bucket = groupMap.get(gid)!;
      bucket.mothers.sort(compareRows);
      const rep = bucket.mothers[0] ?? bucket.children[0];
      if (rep) {
        blocks.push({ rep, rows: sortDfsChildren(bucket.mothers, bucket.children, compareRows) });
      }
    }
    for (const s of standalone) {
      blocks.push({ rep: s.row, rows: [s.row] });
    }

    blocks.sort((a, b) => compareRows(a.rep, b.rep));
    sharedChildren.sort((a, b) => {
      const la = Number(a.child_level ?? a.sub_level ?? 1);
      const lb = Number(b.child_level ?? b.sub_level ?? 1);
      return la !== lb ? la - lb : compareRows(a, b);
    });

    return [...blocks.flatMap((b) => b.rows), ...sharedHeader, ...sharedChildren];
  }, [plans, expandedGroups, sortCol, sortAsc]);

  const readyPlans = useMemo(() => plans.filter((p) => !p._synthetic && isReadyStatus(p.status)), [plans]);

  const openContextMenu = (e: React.MouseEvent, row: ExtendedPlanRow) => {
    e.preventDefault();
    const rowId = row._synthetic ? -999999 : row.id;
    let targets: ExtendedPlanRow[];
    if (row._synthetic) {
      targets = [row];
    } else if (selectedIds.has(rowId)) {
      targets = visibleRows.filter((r) => !r._synthetic && selectedIds.has(r.id));
    } else {
      setSelectedIds(new Set([rowId]));
      setAnchorRowId(rowId);
      targets = [row];
    }
    setHeaderMenu(null);
    setRowMenu({ x: e.clientX, y: e.clientY, row, targets });
  };

  const handleRowSelect = (e: React.MouseEvent, row: ExtendedPlanRow) => {
    if (row._synthetic) return;
    const id = row.id;
    setWorkbenchPlanId(id);
    if (e.shiftKey && anchorRowId !== null) {
      const idxA = visibleRows.findIndex((r) => !r._synthetic && r.id === anchorRowId);
      const idxB = visibleRows.findIndex((r) => !r._synthetic && r.id === id);
      if (idxA >= 0 && idxB >= 0) {
        const [lo, hi] = idxA < idxB ? [idxA, idxB] : [idxB, idxA];
        const rangeIds = new Set(visibleRows.slice(lo, hi + 1).filter((r) => !r._synthetic).map((r) => r.id));
        setSelectedIds(rangeIds);
        return;
      }
    }
    if (e.ctrlKey || e.metaKey) {
      setSelectedIds((prev) => {
        const next = new Set(prev);
        if (next.has(id)) next.delete(id);
        else next.add(id);
        return next;
      });
      setAnchorRowId(id);
      return;
    }
    setSelectedIds(new Set([id]));
    setAnchorRowId(id);
  };

  const commitInlineEdit = async () => {
    if (!editingCell) return;
    const { planId, col, value } = editingCell;
    setEditingCell(null);
    const field = col === 4 ? "notes" : col === 8 ? "char_name" : col === 13 ? "facility" : null;
    if (!field) return;
    await handlePatchPlan(planId, { [field]: value });
  };

  const buildRowMenuItems = (row: ExtendedPlanRow, targets: ExtendedPlanRow[]): RhineMenuItem[] => {
    if (row._synthetic) {
      const gid = Number(row.group_id ?? row.group_number ?? -1);
      return [{ key: "toggle-group", label: "展开/折叠共享组件", onClick: () => toggleGroupCollapse(gid) }];
    }
    const st = (row.status || "pending").toLowerCase();
    const simpleTargets = targets.map(toSimplePlan);
    const motherTargets = targets.filter((t) => !t._synthetic && Number(t.indent ?? t.child_level ?? 0) === 0);
    const items: RhineMenuItem[] = [];

    if (st === "pending") {
      items.push({
        key: "start-plan",
        label: targets.length > 1 ? `项目启动 (${targets.length} 项)` : "项目启动",
        onClick: () => void handleStatusAction(targets, "start"),
      });
      if ((row.parallels ?? 1) > 1) {
        items.push({ key: "partial-start", label: "部分启动...", onClick: () => setPartialTarget(row) });
      }
    } else if (isRunningStatus(st)) {
      items.push({
        key: "complete-now",
        label: targets.length > 1 ? `立即完成 (${targets.length} 项)` : "立即完成（不等倒计时）",
        onClick: () => setCompleteTargets(targets),
      });
      items.push({
        key: "revert-plan",
        label: "撤销启动（返还材料）",
        onClick: () => void handleStatusAction(targets, "revert"),
      });
    } else if (isReadyStatus(st)) {
      items.push({
        key: "complete-ready",
        label: targets.length > 1 ? `批量下线 (${targets.length} 项)` : "下线",
        onClick: () => setCompleteTargets(targets),
      });
    } else if (isDoneStatus(st)) {
      items.push({
        key: "reuse-plan",
        label: "设为待生产（复用）",
        onClick: () => void handleStatusAction(targets, "reset_for_reuse"),
      });
    }

    const isReadyFlag = Boolean(row.materials_ready);
    items.push({
      key: "toggle-ready",
      label: isReadyFlag ? "取消勾选备料" : "勾选备料",
      onClick: () => void handleBatchMaterialsReady(targets, isReadyFlag ? 0 : 1),
    });

    items.push({
      key: "open-workbench",
      label: "打开决策工作台",
      onClick: () => setWorkbenchPlanId(row.id),
    });

    items.push({
      key: "smart-adjust",
      label: "批量拆解 / 并行调整",
      children: [
        {
          key: "decompose",
          label: motherTargets.length > 1 ? `母项拆解（${motherTargets.length} 项）` : "母项拆解（BOM 递归）",
          onClick: () => {
            const list = motherTargets.length > 0 ? motherTargets : [row];
            setDecomposeTargets(list.map(toSimplePlan));
          },
        },
        {
          key: "mass-parallel",
          label: targets.length > 1 ? `大规模产线排程 (${targets.length} 项)` : "大规模产线排程",
          onClick: () => setParallelTargets(simpleTargets),
        },
        ...(row.category === "invention" || row.activity === "invention"
          ? [{ key: "invention-outcome", label: "T2 发明结果结算", onClick: () => setInventionOutcomeTarget(toSimplePlan(row)) }]
          : []),
      ],
    });

    items.push({
      key: "copy-bp",
      label: "复制蓝图名称",
      onClick: () => {
        const name = formatBlueprintGameName(String(row.bp_name ?? row.product_name ?? ""));
        void copyToClipboard(name);
        pushToast("已复制蓝图名", name, "success");
      },
    });

    items.push({ key: "sep-del", divider: true });
    items.push({
      key: "delete-plan",
      label: targets.length > 1 ? `删除产线 (${targets.length} 项，级联)` : "删除产线（级联）",
      danger: true,
      onClick: () => void handleDelete(targets),
    });
    return items;
  };

  const visibleColumns = useMemo(() => {
    if (tableMode === "compact") {
      return PLAN_COLUMNS.filter((c) => COMPACT_COL_INDICES.has(c.index));
    }
    return PLAN_COLUMNS.filter((c) => !hiddenCols.has(c.index));
  }, [tableMode, hiddenCols]);

  const effectiveTableMinWidth = useMemo(
    () =>
      visibleColumns.reduce((sum, col) => {
        const w =
          tableMode === "compact"
            ? (COMPACT_COL_WIDTHS[col.index] ?? col.defaultWidth)
            : (colWidths[col.index] ?? col.defaultWidth);
        return sum + w;
      }, 0),
    [visibleColumns, tableMode, colWidths]
  );

  useEffect(() => {
    try {
      window.localStorage.setItem(TABLE_MODE_KEY, tableMode);
    } catch {
      // ignore storage errors
    }
  }, [tableMode]);

  useEffect(() => {
    if (plans.length === 0) return;
    const valid = workbenchPlanId !== null && plans.some((p) => !p._synthetic && p.id === workbenchPlanId);
    if (!valid) {
      const firstMother =
        plans.find((p) => !p._synthetic && Number(p.indent ?? p.child_level ?? p.sub_level ?? 0) === 0) ||
        plans.find((p) => !p._synthetic);
      if (firstMother) setWorkbenchPlanId(firstMother.id);
    }
  }, [plans, workbenchPlanId]);

  // 可开工反查表列
  const startableCols = useMemo<ColumnDef<StartableItem, unknown>[]>(
    () => [
      {
        header: "图标",
        id: "icon",
        size: 44,
        enableSorting: false,
        cell: (c) => (
          <ItemIcon typeId={c.row.original.product_type_id} size={24} />
        ),
      },
      { header: "产品", accessorKey: "name", size: 240, meta: { stretch: true } },
      {
        header: "ME/TE",
        id: "mete",
        size: 74,
        accessorFn: (r) => r.me_level * 100 + r.te_level,
        cell: (c) => `${c.row.original.me_level}/${c.row.original.te_level}`,
      },
      {
        header: "可跑",
        accessorKey: "runs",
        size: 76,
        meta: { align: "right", numeric: true },
        cell: (c) => (
          <span className={Number(c.getValue()) > 0 ? "text-[var(--accent-green)] font-medium" : "text-[var(--text-secondary)]"}>
            {fmtNum(Number(c.getValue()))}
          </span>
        ),
      },
      {
        header: "缺口",
        accessorKey: "missing_count",
        size: 70,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const v = Number(c.getValue());
          return <span className={v > 0 ? "text-[var(--accent-yellow)]" : "text-[var(--accent-green)]"}>{v}</span>;
        },
      },
      {
        header: "材料数",
        accessorKey: "material_count",
        size: 76,
        meta: { align: "right", numeric: true },
      },
      {
        header: "操作",
        id: "act",
        size: 86,
        enableSorting: false,
        cell: (c) => (
          <RhineButton
            size="compact"
            variant="primary"
            disabled={c.row.original.runs <= 0}
            onClick={() => {
              const it = c.row.original;
              void apiSend("POST", "/api/industry/startable/fill", {
                hangar_id: startableHangarId || undefined,
                items: [
                  {
                    product_type_id: it.product_type_id,
                    name: it.name,
                    blueprint_type_id: it.blueprint_type_id,
                    me_level: it.me_level,
                    te_level: it.te_level,
                    runs: Math.max(1, it.runs),
                    parallels: 1,
                  },
                ],
              })
                .then((res) => {
                  const r = res as { created?: number };
                  pushToast("已加入计划", `${it.name} × ${it.runs}（创建 ${r.created ?? 1} 条）`, "success");
                  loadPlans(true);
                })
                .catch((err) => pushToast("加入计划失败", String(err), "error"));
            }}
          >
            排产
          </RhineButton>
        ),
      },
    ],
    [startableHangarId, pushToast, loadPlans]
  );

  // 甘特图刻度与尺寸
  const ganttLabelW = 200;
  const ganttRowH = 32;
  const ganttHeaderH = 40;
  const ganttEndLabelW = 92;
  const ganttMaxHours = Math.max(24, Number(ganttData.max_hours || ganttData.total_hours || 48));
  const ganttAxisWidth = Math.max(480, ganttMaxHours * ganttPxPerHour);
  const ganttContentW = ganttLabelW + ganttAxisWidth + 10 + ganttEndLabelW;
  const ganttPxH = ganttMaxHours > 0 ? ganttAxisWidth / ganttMaxHours : ganttPxPerHour;
  const ganttTicks = useMemo(() => {
    const out: number[] = [];
    for (let h = 0; h <= ganttMaxHours; h += 24) out.push(h);
    return out;
  }, [ganttMaxHours]);

  const nowOffsetHours = useMemo(() => {
    const diff = (Date.now() - ganttData.axis_start_ms) / 3600000;
    return diff >= 0 && diff <= ganttMaxHours ? diff : null;
  }, [ganttData.axis_start_ms, ganttMaxHours]);

  const scrollToNow = () => {
    if (!ganttScrollRef.current) return;
    const target = nowOffsetHours !== null ? Math.max(0, nowOffsetHours * ganttPxH - 120) : 0;
    ganttScrollRef.current.scrollTo({ left: target, behavior: "smooth" });
  };

  const hubs = priceSettings.hubs?.length ? priceSettings.hubs : DEFAULT_HUBS;
  const priceTypes = priceSettings.price_types?.length ? priceSettings.price_types : DEFAULT_PRICE_TYPES;
  const defaultCoverageHangarId = startableHangarId || (hangars[0]?.id ?? null);
  const defaultCoverageHangarName = hangars.find((h) => h.id === defaultCoverageHangarId)?.name;

  const openStrategyDialog = () => {
    setStrategyDraft({
      mat_hub: priceSettings.mat_hub,
      mat_price_type: priceSettings.mat_price_type,
      mat_mult: priceSettings.mat_mult.toFixed(2),
      prod_hub: priceSettings.prod_hub,
      prod_price_type: priceSettings.prod_price_type,
      prod_mult: priceSettings.prod_mult.toFixed(2),
      buy_order_broker_pct: buyBrokerIsManual ? String(buyBrokerPct) : "",
      min_buy_net_save_pct: String(minBuyNetPct),
      min_buy_net_save_m: String(Math.round((minBuyNetIsk / 1_000_000) * 100) / 100),
      min_make_save_pct: String(minMakeSavePct),
      min_make_save_m: String(Math.round((minMakeSaveIsk / 1_000_000) * 100) / 100),
      target_child_hours: String(targetChildHours),
      bp_reuse_strategy: bpReuseStrategy,
    });
    setStrategyDialogOpen(true);
  };

  const handleSaveStrategyDialog = async () => {
    setStrategySaving(true);
    try {
      const payload = {
        mat_hub: strategyDraft.mat_hub,
        mat_price_type: strategyDraft.mat_price_type,
        mat_mult: Math.max(0.01, Number(strategyDraft.mat_mult) || 1.0),
        prod_hub: strategyDraft.prod_hub,
        prod_price_type: strategyDraft.prod_price_type,
        prod_mult: Math.max(0.01, Number(strategyDraft.prod_mult) || 1.0),
        buy_order_broker_pct:
          strategyDraft.buy_order_broker_pct.trim() === ""
            ? null
            : Math.max(0, Math.min(10, Number(strategyDraft.buy_order_broker_pct) || 0)),
        min_buy_net_save_pct: Math.max(0, Math.min(50, Number(strategyDraft.min_buy_net_save_pct) || 0)),
        min_buy_net_save_isk: Math.max(0, (Number(strategyDraft.min_buy_net_save_m) || 0) * 1_000_000),
        min_make_save_pct: Math.max(0, Math.min(50, Number(strategyDraft.min_make_save_pct) || 0)),
        min_make_save_isk: Math.max(0, (Number(strategyDraft.min_make_save_m) || 0) * 1_000_000),
        target_child_hours: Math.max(0, Math.min(720, Number(strategyDraft.target_child_hours) || 0)),
        bp_reuse_strategy: strategyDraft.bp_reuse_strategy,
        recalculate: true,
      };
      await apiSend("PATCH", "/api/industry/price-settings", payload);
      if (payload.buy_order_broker_pct !== null) setBuyBrokerPct(payload.buy_order_broker_pct);
      setBuyBrokerIsManual(payload.buy_order_broker_pct !== null);
      setMinBuyNetPct(payload.min_buy_net_save_pct);
      setMinBuyNetIsk(payload.min_buy_net_save_isk);
      setMinMakeSavePct(payload.min_make_save_pct);
      setMinMakeSaveIsk(payload.min_make_save_isk);
      setTargetChildHours(payload.target_child_hours);
      setBpReuseStrategy(payload.bp_reuse_strategy);
      loadPriceSettings();
      loadPlans(true);
      setStrategyDialogOpen(false);
      pushToast("策略配置已保存", "已更新定价口径、挂买单与自制最优门槛", "success");
    } catch (err) {
      pushToast("保存策略配置失败", String(err), "error");
    } finally {
      setStrategySaving(false);
    }
  };

  return (
    <div className="flex flex-col w-full h-full bg-[var(--bg-dark)] text-[var(--text-primary)] min-h-0">
      {/* L1 标题与核心动作带（只留 3 个醒目主动作） */}
      <div className="flex items-center justify-between px-3 h-11 shrink-0 gap-3 border-b border-[var(--border)]/60">
        <div className="flex items-center gap-3 min-w-0">
          <h1 className="text-[16px] font-bold text-[var(--text-bright)] shrink-0">工业制造</h1>
          <span className="text-[11px] text-[var(--text-secondary)] shrink-0 tabular-nums">
            {plans.length === totalPlans ? `${totalPlans} 条` : `${plans.length}/${totalPlans}`}
          </span>
          <div className="flex items-center gap-1 ml-1">
            <RhineButton size="compact" variant={view === "data" ? "primary" : "default"} onClick={() => setView("data")}>
              计划工作台
            </RhineButton>
            <RhineButton size="compact" variant={view === "gantt" ? "primary" : "default"} onClick={() => setView("gantt")}>
              甘特排期
            </RhineButton>
            <RhineButton
              size="compact"
              variant={view === "startable" ? "primary" : "default"}
              onClick={() => setView("startable")}
            >
              可开工反查
            </RhineButton>
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <RhineButton onClick={openStrategyDialog} title="配置定价口径、挂买单净差价门槛与一键最优策略">
            ⚙ 策略配置
          </RhineButton>
          <RhineButton
            icon="clipboard-text"
            onClick={() =>
              void openToolWindow("procurement", "/window/procurement", "采购小助手 (置顶)", 720, 820, true)
            }
          >
            采购小助手
          </RhineButton>
          <RhineButton
            variant="primary"
            icon="play"
            onClick={() =>
              void openToolWindow("launcher", "/window/launcher", "产线启动小助手 (置顶)", 680, 760, true)
            }
          >
            产线启动助手
          </RhineButton>
        </div>
      </div>

      {/* L2 盘点核对 & 一键排程带（左盘点 / 右排程） */}
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5 px-3 py-1.5 shrink-0 bg-[var(--bg-surface)] border-b border-[var(--border)]/70">
        <div className="flex items-center gap-1.5 flex-wrap">
          <div className="inline-flex items-center">
            <RhineButton
              size="compact"
              onClick={() => {
                if (isDesktopEnv()) {
                  void openToolWindow("summary-blueprints", "/window/summary/blueprints", "所需蓝图清单", 900, 520, false);
                } else {
                  setSummaryKind("blueprints");
                }
              }}
              title="打开所需蓝图清单"
              className={
                bpAuditSummary.short_count > 0 ? "rounded-r-none border-r-0" : ""
              }
            >
              蓝图清单
            </RhineButton>
            {bpAuditSummary.short_count > 0 && (
              <RhineButton
                size="compact"
                onClick={() => {
                  setBpAuditMother(null);
                  setBpAuditOpen(true);
                }}
                title="点击打开蓝图齐套审计补图"
                className="rounded-l-none border-[var(--accent-red)]/60 text-[var(--accent-red)] bg-[var(--accent-red)]/10 hover:bg-[var(--accent-red)]/20"
              >
                缺 {bpAuditSummary.short_count} 项
              </RhineButton>
            )}
          </div>
          <RhineButton
            size="compact"
            onClick={() => {
              if (isDesktopEnv()) {
                void openToolWindow("summary-materials", "/window/summary/materials", "填料总表", 1100, 600, false);
              } else {
                setSummaryKind("materials");
              }
            }}
          >
            填料总表
          </RhineButton>
          <RhineButton
            size="compact"
            onClick={() => {
              if (isDesktopEnv()) {
                void openToolWindow(
                  `material-coverage:${defaultCoverageHangarId}`,
                  `/window/material-coverage?hangarId=${defaultCoverageHangarId}&hangarName=${encodeURIComponent(defaultCoverageHangarName || "")}`,
                  `材料覆盖 — ${defaultCoverageHangarName || "#" + defaultCoverageHangarId}`,
                  640,
                  500,
                  false
                );
              } else {
                setCoverageOpen(true);
              }
            }}
          >
            物料覆盖
          </RhineButton>
          <RhineButton
            size="compact"
            onClick={() => {
              if (isDesktopEnv()) {
                void openToolWindow("summary-outputs", "/window/summary/outputs", "产出总表", 1000, 560, false);
              } else {
                setSummaryKind("outputs");
              }
            }}
          >
            产出总表
          </RhineButton>
          <RhineButton
            size="compact"
            onClick={() => {
              if (isDesktopEnv()) {
                void openToolWindow("char-usage", "/window/char-usage", "人物占用情况", 820, 480, false);
              } else {
                setCharUsageOpen(true);
              }
            }}
            title="查看多角色制造/反应/科研产线槽位占用情况"
            className={
              slotSummary.overloaded > 0
                ? "border-[var(--accent-red)]/60 text-[var(--accent-red)] bg-[var(--accent-red)]/10"
                : ""
            }
          >
            {slotSummary.overloaded > 0
              ? `人物槽位 · ${slotSummary.planned}/${slotSummary.total} 超+${slotSummary.overloaded}`
              : `人物槽位 · ${slotSummary.planned}/${slotSummary.total}`}
          </RhineButton>
        </div>

        <div className="flex items-center gap-1.5 flex-wrap">
          <button
            type="button"
            onClick={openStrategyDialog}
            title="点击打开策略配置弹窗修改门槛与排线偏好"
            className="h-7 px-2 text-[11px] rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)]/60 text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:border-[var(--primary)] cursor-pointer tabular-nums"
          >
            买单≥{minBuyNetPct}%/{Math.round((minBuyNetIsk / 1_000_000) * 10) / 10}M · 自制≥{minMakeSavePct}%/{Math.round((minMakeSaveIsk / 1_000_000) * 10) / 10}M · {targetChildHours > 0 ? `≤${targetChildHours >= 24 ? `${targetChildHours / 24}天` : `${targetChildHours}h`}` : "不拆"} · {bpReuseStrategy === "slot_saver" ? "省槽位" : bpReuseStrategy === "speed" ? "工期优先" : "清零碎"}
          </button>
          <RhineButton
            size="compact"
            title="按总产线槽位（最短工期最优）或目标天数对旗舰/大批量产线做统一排程"
            onClick={() => {
              const picked = visibleRows.filter((r) => !r._synthetic && selectedIds.has(r.id));
              const fallback = plans.filter((r) => !r._synthetic && (r.status || "pending").toLowerCase() === "pending");
              const targets = picked.length > 0 ? picked : fallback;
              if (targets.length === 0) {
                pushToast("提示", "当前没有可排程的待产计划", "info");
                return;
              }
              setParallelTargets(targets.map(toSimplePlan));
            }}
          >
            大规模排程
          </RhineButton>
          <RhineButton
            size="compact"
            variant="primary"
            disabled={optimizingAll}
            title="将所有未手动配置的待产母项按当前分级口径与省钱门槛一键拆解到最优，并自动跳过已手调计划"
            onClick={() => {
              setOptimizingAll(true);
              void apiSend<{
                ok: boolean;
                applied: number;
                unchanged: number;
                skipped_manual: number;
                split_children?: number;
              }>("POST", "/api/industry/plans/apply-optimal-all")
                .then((res) => {
                  pushToast(
                    "一键全部最优完成",
                    `已优化 ${res.applied} 项 · 已最优 ${res.unchanged} 项 · 跳过手调 ${res.skipped_manual} 项${
                      res.split_children ? ` · 并行拆线 ${res.split_children} 条` : ""
                    }`,
                    "success"
                  );
                  loadPlans(true);
                  loadBlueprintAuditSummary();
                })
                .catch((err) => {
                  pushToast("一键最优失败", String(err), "error");
                })
                .finally(() => setOptimizingAll(false));
            }}
          >
            {optimizingAll ? "优化中..." : "一键全部最优"}
          </RhineButton>
        </div>
      </div>

      {/* L3 计划表操作条（紧贴列表，只管增删改查与视图） */}
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5 px-3 py-1.5 shrink-0 text-[12px]">
        {/* 组 1：新增计划 */}
        <div className="flex items-center gap-1.5 flex-wrap">
          <div
            className="relative"
            onPaste={async (e) => {
              const raw = e.clipboardData?.getData("text") || "";
              if (!raw.includes("\n")) return;
              e.preventDefault();
              const lines = raw
                .split(/\r?\n/)
                .map((l) => l.trim())
                .filter(Boolean);
              if (lines.length === 0) return;
              let added = 0;
              let skipped = 0;
              for (const line of lines) {
                const parts = line.split(/\t|\s{2,}/).map((p) => p.trim()).filter(Boolean);
                const name = parts[0] || "";
                const runsParsed = parts.length > 1 ? Number(parts[1].replace(/,/g, "")) : 1;
                const runs = Number.isFinite(runsParsed) && runsParsed > 0 ? Math.round(runsParsed) : 1;
                if (!name) continue;
                try {
                  const hits = await apiGet<SuggestHit[]>(
                    `/api/industry/blueprints/suggest?q=${encodeURIComponent(name)}&limit=3`
                  );
                  const best =
                    hits.find((h) => h.zh_name === name || h.en_name === name) || hits[0];
                  if (!best) {
                    skipped += 1;
                    continue;
                  }
                  await apiSend("POST", "/api/industry/plans", {
                    product_type_id: best.type_id,
                    product_name: best.zh_name || best.en_name,
                    runs,
                    parallels: 1,
                  });
                  added += 1;
                } catch {
                  skipped += 1;
                }
              }
              setQuickQuery("");
              setQuickHits([]);
              pushToast(
                "剪贴板批量添加完成",
                `成功添加 ${added} 项${skipped > 0 ? `，未匹配/跳过 ${skipped} 行` : ""}`,
                added > 0 ? "success" : "warning"
              );
              if (added > 0) loadPlans();
            }}
          >
            <RhineSearchField
              value={quickQuery}
              onChange={setQuickQuery}
              debounceMs={120}
              onDebouncedChange={async (q) => {
                if (!q.trim()) {
                  setQuickHits((prev) => (prev.length === 0 ? prev : []));
                  return;
                }
                const list = await apiGet<SuggestHit[]>(
                  `/api/industry/blueprints/suggest?q=${encodeURIComponent(q)}&limit=10`
                ).catch(() => []);
                setQuickHits(list || []);
              }}
              onSubmit={(q) => void handleQuickAdd(q)}
              placeholder="搜蓝图名或粘贴剪贴板..."
              className="w-52"
            />
            {quickHits.length > 0 && (
              <div className="absolute left-0 top-full mt-1 z-40 w-80 max-h-64 overflow-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl">
                {quickHits.map((h) => (
                  <button
                    key={h.type_id}
                    type="button"
                    onClick={() => void handleQuickAdd(h)}
                    className="w-full text-left px-2.5 py-1.5 text-[12px] hover:bg-[var(--bg-hover)] flex items-center justify-between cursor-pointer border-b border-[var(--border)]/30 last:border-b-0"
                  >
                    <span className="truncate">
                      {h.zh_name || h.en_name}
                      {h.en_name && h.zh_name ? (
                        <span className="text-[var(--text-secondary)] ml-1">({h.en_name})</span>
                      ) : null}
                    </span>
                    <span className="text-[10px] text-[var(--primary)] ml-2 shrink-0">+ 添加</span>
                  </button>
                ))}
              </div>
            )}
          </div>
          <RhineButton size="compact" variant="primary" onClick={() => void handleQuickAdd(quickQuery)}>
            添加
          </RhineButton>
          <div className="relative">
            <RhineButton size="compact" icon="plus" onClick={() => setMoreAddOpen((v) => !v)}>
              更多新增 ▾
            </RhineButton>
            {moreAddOpen && (
              <div
                className="fixed inset-0 z-30"
                onClick={() => setMoreAddOpen(false)}
              />
            )}
            {moreAddOpen && (
              <div className="absolute left-0 top-full mt-1 z-40 w-40 bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl py-1 text-[12px]">
                <button
                  type="button"
                  onClick={() => {
                    setMoreAddOpen(false);
                    setAddOpen(true);
                  }}
                  className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)]"
                >
                  详细新增计划...
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMoreAddOpen(false);
                    setResearchOpen(true);
                  }}
                  className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)]"
                >
                  研发 / 发明计划...
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMoreAddOpen(false);
                    void openToolWindow("manufacturable", "/window/manufacturable", "可制造物品浏览器", 1040, 680, true);
                  }}
                  className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)]"
                >
                  从全物品添加...
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMoreAddOpen(false);
                    if (startableItems.length === 0) loadStartable();
                    setStartableFillOpen(true);
                  }}
                  className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)]"
                >
                  从库存填充...
                </button>
              </div>
            )}
          </div>
        </div>

        {/* 组 2：筛选与双栏密度 */}
        <div className="flex items-center gap-1.5 flex-wrap">
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="h-7 w-22 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[11px]"
          >
            {STATUS_OPTIONS.map((opt) => (
              <option key={opt} value={opt}>
                {opt === "全部" ? "全部状态" : opt}
              </option>
            ))}
          </select>
          <select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="h-7 w-22 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[11px]"
          >
            {CATEGORY_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          <RhineButton
            size="compact"
            onClick={() => setTableMode((m) => (m === "compact" ? "full" : "compact"))}
            title="切换极简 5 列 / 完整 20 列"
          >
            {tableMode === "compact" ? "标准7列" : "完整20列"}
          </RhineButton>
          {allExpandableGroupIds.length > 0 && (
            <RhineButton
              size="compact"
              onClick={toggleExpandAllGroups}
              title="一键展开或收起所有母项子工序与共享组件"
            >
              {hasExpandedAny ? "收起工序" : "展开工序"}
            </RhineButton>
          )}
          <RhineButton
            size="compact"
            variant={workbenchOpen ? "primary" : "default"}
            onClick={() => setWorkbenchOpen((v) => !v)}
          >
            {workbenchOpen ? "收起工作台" : "显示工作台"}
          </RhineButton>
        </div>

        {/* 组 3：刷新 + 批量工具 */}
        <div className="flex items-center gap-1.5 flex-wrap">
          <RhineButton size="compact" icon="arrows-clockwise" disabled={refreshing} onClick={() => void handleRefreshPrices()}>
            {refreshing ? "刷新中..." : "刷新"}
          </RhineButton>
          <div className="relative">
            <RhineButton size="compact" onClick={() => setBatchMenuOpen((v) => !v)}>
              批量工具 ▾
            </RhineButton>
            {batchMenuOpen && (
              <div className="fixed inset-0 z-30" onClick={() => setBatchMenuOpen(false)} />
            )}
            {batchMenuOpen && (
              <div className="absolute right-0 top-full mt-1 z-40 w-44 bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl py-1 text-[12px]">
                <button
                  type="button"
                  onClick={() => {
                    setBatchMenuOpen(false);
                    void apiSend<{ ok: boolean; bound_plans: number; total_checked: number }>(
                      "POST",
                      "/api/industry/plans/auto-bind-all"
                    )
                      .then((res) => {
                        pushToast(
                          "一键自动绑定完成",
                          `已为 ${res.bound_plans} 条计划绑定最佳库存蓝图（共检查 ${res.total_checked} 条）`,
                          "success"
                        );
                        loadPlans(true);
                      })
                      .catch((err) => pushToast("自动绑图失败", String(err), "error"));
                  }}
                  className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)] text-[var(--primary)] font-medium"
                >
                  一键自动绑定蓝图
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setBatchMenuOpen(false);
                    void apiSend<{ ok: boolean; assigned: number; overflow: number }>(
                      "POST",
                      "/api/industry/plans/auto-assign-chars",
                      { only_unassigned: true }
                    )
                      .then((res) => {
                        pushToast(
                          "自动分配角色完成",
                          `已分配 ${res.assigned} 条待产计划${res.overflow > 0 ? `（${res.overflow} 条超出总槽位待排队）` : ""}`,
                          res.overflow > 0 ? "info" : "success"
                        );
                        loadPlans(true);
                        loadBlueprintAuditSummary();
                      })
                      .catch((err) => pushToast("自动分配角色失败", String(err), "error"));
                  }}
                  className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)]"
                >
                  一键自动分配空闲角色
                </button>
                <div className="my-1 border-t border-[var(--border)]/50" />
                <button
                  type="button"
                  onClick={() => {
                    setBatchMenuOpen(false);
                    const mothers = visibleRows.filter(
                      (r) =>
                        !r._synthetic &&
                        (selectedIds.size === 0 || selectedIds.has(r.id)) &&
                        Number(r.indent ?? r.child_level ?? r.sub_level ?? 0) === 0
                    );
                    if (mothers.length === 0) {
                      pushToast("提示", "请先选择母项计划", "info");
                      return;
                    }
                    setDecomposeTargets(mothers.map(toSimplePlan));
                  }}
                  className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)]"
                >
                  批量母项拆解...
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setBatchMenuOpen(false);
                    const picked = visibleRows.filter((r) => !r._synthetic && selectedIds.has(r.id));
                    setParallelTargets((picked.length > 0 ? picked : plans.filter((r) => !r._synthetic)).map(toSimplePlan));
                  }}
                  className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)]"
                >
                  批量产线并行...
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* 3. 主工作区（原生可拖拽双栏：左侧精简/20列计划表 + 右侧 5 合 1 单计划工作台） */}
      <div className="flex-1 min-h-0 mx-2 mb-1.5 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] flex flex-col overflow-hidden">
        {view === "data" ? (
          (() => {
            const tablePane = (
              <div className="flex-1 w-full h-full min-h-0 overflow-auto relative bg-[var(--bg-surface)]">
                <table className="w-full border-collapse table-fixed text-[12px]" style={{ minWidth: effectiveTableMinWidth }}>
                  <thead className="sticky top-0 z-10 bg-[var(--bg-surface)] shadow-[0_1px_0_var(--border)]">
                    <tr>
                      {visibleColumns.map((col) => {
                        const width =
                          tableMode === "compact"
                            ? (COMPACT_COL_WIDTHS[col.index] ?? col.defaultWidth)
                            : (colWidths[col.index] ?? col.defaultWidth);
                        const isSorted = sortCol === col.index;
                        const headerTitle =
                          tableMode === "compact" && col.index === 17 ? "利润 / 利润率" : col.title;
                        return (
                          <th
                            key={col.index}
                            style={{
                              width,
                              minWidth: col.minWidth,
                            }}
                            onContextMenu={(e) => {
                              e.preventDefault();
                              setRowMenu(null);
                              setHeaderMenu({ x: e.clientX, y: e.clientY });
                            }}
                            onClick={() => {
                              if (!col.sortable) return;
                              if (sortCol === col.index) {
                                setSortAsc((v) => !v);
                              } else {
                                setSortCol(col.index);
                                setSortAsc(!col.numeric);
                              }
                            }}
                            className={`relative h-7 px-1.5 font-normal text-[11px] text-[var(--text-primary)] border-r border-b border-[var(--border)] select-none ${
                              col.sortable ? "cursor-pointer hover:bg-[var(--bg-hover)]" : ""
                            } ${isSorted ? "border-b-2 border-b-[var(--primary)]" : ""}`}
                            title="点击排序，右键切换列显隐，拖动右缘调整列宽"
                          >
                            <div className="flex items-center justify-center gap-1 truncate">
                              <span className="truncate">{headerTitle}</span>
                              {isSorted && (
                                <span className="text-[var(--primary)] text-[9px] shrink-0">{sortAsc ? "▲" : "▼"}</span>
                              )}
                            </div>
                            {tableMode === "full" && (
                              <span
                                onMouseDown={(e) => {
                                  e.stopPropagation();
                                  e.preventDefault();
                                  resizeStateRef.current = { col: col.index, startX: e.clientX, startW: width };
                                }}
                                onClick={(e) => e.stopPropagation()}
                                className="absolute right-0 top-0 bottom-0 w-1.5 cursor-col-resize hover:bg-[var(--primary)]/50"
                              />
                            )}
                          </th>
                        );
                      })}
                    </tr>
                  </thead>
                  <tbody>
                {visibleRows.length === 0 ? (
                  <tr>
                    <td colSpan={visibleColumns.length} className="py-16 text-center text-[var(--text-secondary)]">
                      暂无生产计划记录，可从上方输入蓝图名快速添加或点击「详细新增」。
                    </td>
                  </tr>
                ) : (
                  visibleRows.map((p, rowIdx) => {
                    const isSyn = Boolean(p._synthetic);
                    const isSelected = !isSyn && selectedIds.has(p.id);
                    const st = (p.status || "pending").toLowerCase();
                    const catKey = String(p.category || "manufacturing");
                    const catMeta = CATEGORY_ICON_META[catKey] || CATEGORY_ICON_META.manufacturing;
                    const gid = Number(p.group_id ?? p.group_number ?? 0);
                    const indent = Number(p.indent ?? p.child_level ?? p.sub_level ?? 0);
                    const canFold = Boolean(p.has_children) || isSyn;
                    const isCollapsed = gid !== 0 && !expandedGroups.has(gid);
                    const bpInfo = getBlueprintCellInfo(p);
                    const stInfo = getStatusDisplay(p);
                    const rowBg = isSelected
                      ? "var(--row-selected-bg)"
                      : catMeta.tint
                      ? catMeta.tint
                      : rowIdx % 2 === 1
                      ? "var(--bg-surface)"
                      : "var(--bg-dark)";

                    return (
                      <tr
                        key={isSyn ? `syn_${gid}` : p.id}
                        style={{ backgroundColor: rowBg, height: 32 }}
                        onClick={(e) => handleRowSelect(e, p)}
                        onContextMenu={(e) => openContextMenu(e, p)}
                        onDoubleClick={() => {
                          if (isSyn) {
                            toggleGroupCollapse(gid);
                            return;
                          }
                          setWorkbenchPlanId(p.id);
                          setWorkbenchOpen(true);
                        }}
                        className="hover:brightness-110 transition-[filter] border-b border-[var(--border)]/70"
                      >
                        {visibleColumns.map((col) => {
                          const alignCls =
                            col.align === "right" ? "text-right" : col.align === "center" ? "text-center" : "text-left";
                          const isEditingThis = editingCell?.planId === p.id && editingCell.col === col.index;

                          let content: React.ReactNode = null;
                          let cellTitle: string | undefined;

                          switch (col.index) {
                            case 0: // ☐ 备料勾选
                              content = isSyn ? null : (
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    void handlePatchPlan(p.id, { materials_ready: p.materials_ready ? 0 : 1 });
                                  }}
                                  className={`w-4 h-4 mx-auto rounded-[2px] flex items-center justify-center cursor-pointer transition-colors ${
                                    p.materials_ready
                                      ? "bg-[var(--primary)] text-[var(--text-on-primary)]"
                                      : "border border-[var(--text-secondary)] hover:border-[var(--primary)]"
                                  }`}
                                  title={p.materials_ready ? "已勾选备料（点击取消）" : "点击勾选备料"}
                                >
                                  {p.materials_ready ? <RhineIcon name="check" size={11} /> : null}
                                </button>
                              );
                              break;
                            case 1: // 类别
                              content = (
                                <span
                                  className="inline-flex items-center justify-center"
                                  style={{ color: catMeta.color }}
                                  title={p.activity_label || catKey}
                                >
                                  <RhineIcon name={catMeta.icon} size={15} color={catMeta.color} />
                                </span>
                              );
                              break;
                            case 2: { // 图标
                              const iconTid = p.icon_type_id || p.product_type_id;
                              content =
                                isSyn || !iconTid ? null : (
                                  <ItemIcon typeId={iconTid} size={24} className="mx-auto" />
                                );
                              break;
                            }
                            case 3: { // 产品（含折叠、类别色点、图标、流程、工序徽章与缩进）
                              const displayName = isSyn
                                ? `共享组件 · ${childCounts.shared} 项`
                                : p.product_name || `ID:${p.product_type_id ?? ""}`;
                              const iconTid = p.icon_type_id || p.product_type_id;
                              const childCnt = !isSyn && gid > 0 && indent === 0 ? (childCounts.byGroup[gid] || 0) : 0;
                              cellTitle = p.notes ? `${displayName}\n备注: ${p.notes}` : displayName;
                              content = (
                                <div
                                  className="flex items-center gap-1.5 min-w-0"
                                  style={{ paddingLeft: indent * 14 }}
                                >
                                  {isSelected && (
                                    <span className="w-0.5 h-5 bg-[var(--primary)] -ml-1.5 shrink-0" />
                                  )}
                                  {canFold ? (
                                    <button
                                      type="button"
                                      onClick={(e) => {
                                        e.stopPropagation();
                                        toggleGroupCollapse(gid);
                                      }}
                                      className="p-0.5 text-[var(--text-secondary)] hover:text-[var(--primary)] cursor-pointer shrink-0"
                                    >
                                      <RhineIcon name={isCollapsed ? "caret-right" : "caret-down"} size={13} />
                                    </button>
                                  ) : indent > 0 ? (
                                    <span className="text-[var(--text-secondary)] text-[10px] shrink-0">└</span>
                                  ) : (
                                    <span className="w-[17px] shrink-0" aria-hidden="true" />
                                  )}
                                  {tableMode === "compact" && !isSyn && iconTid ? (
                                    <ItemIcon typeId={iconTid} size={20} className="shrink-0" />
                                  ) : null}
                                  {tableMode === "compact" && !isSyn && (
                                    <span
                                      className="w-1.5 h-1.5 rounded-full shrink-0"
                                      style={{ backgroundColor: catMeta.color }}
                                      title={p.activity_label || catKey}
                                    />
                                  )}
                                  <span className={`truncate ${isSyn ? "font-semibold text-[var(--accent-cyan)]" : indent === 0 ? "font-medium text-[var(--text-primary)]" : ""}`}>
                                    {displayName}
                                  </span>
                                  {tableMode === "compact" && !isSyn && (
                                    <span className="text-[10px] text-[var(--text-secondary)] shrink-0 tabular-nums">
                                      {p.parallels ?? 1}×{p.runs ?? 0}
                                    </span>
                                  )}
                                  {tableMode === "compact" && childCnt > 0 && (
                                    <span className="px-1 py-px rounded-[2px] text-[9px] bg-[var(--bg-surface-light)] border border-[var(--border)] text-[var(--text-secondary)] shrink-0">
                                      {childCnt}工序
                                    </span>
                                  )}
                                  {tableMode === "compact" && p.notes ? (
                                    <span
                                      className="text-[9px] text-[var(--accent-yellow)] shrink-0"
                                      title={`备注：${p.notes}`}
                                    >
                                      ●
                                    </span>
                                  ) : null}
                                </div>
                              );
                              break;
                            }
                            case 4: // 备注（可双击编辑）
                              cellTitle = p.notes || "";
                              content = isEditingThis ? (
                                <input
                                  autoFocus
                                  value={editingCell.value}
                                  onChange={(e) => setEditingCell({ ...editingCell, value: e.target.value })}
                                  onBlur={() => void commitInlineEdit()}
                                  onKeyDown={(e) => {
                                    if (e.key === "Enter") void commitInlineEdit();
                                    if (e.key === "Escape") setEditingCell(null);
                                  }}
                                  onClick={(e) => e.stopPropagation()}
                                  className="w-full px-1 py-0.5 bg-[var(--bg-dark)] border border-[var(--primary)] rounded-[2px] text-[12px] outline-none"
                                />
                              ) : (
                                <span
                                  onDoubleClick={(e) => {
                                    if (isSyn || isDoneStatus(st)) return;
                                    e.stopPropagation();
                                    setEditingCell({ planId: p.id, col: 4, value: p.notes || "" });
                                  }}
                                  className="block truncate cursor-text"
                                >
                                  {p.notes || ""}
                                </span>
                              );
                              break;
                            case 5: // 组号
                              content = isSyn ? "共享" : String(gid);
                              break;
                            case 6: // 子级
                              content = isSyn ? "" : String(indent);
                              break;
                            case 7: // 状态（ready 态显示可点击橙色按钮）
                              cellTitle = stInfo.tip || stInfo.text;
                              if (isSyn) {
                                content = null;
                              } else if (isReadyStatus(st)) {
                                content = (
                                  <button
                                    type="button"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      setCompleteTargets([p]);
                                    }}
                                    className="px-2 py-0.5 w-full max-w-[74px] text-[11px] rounded-[2px] bg-[var(--accent-orange)] text-[var(--text-on-primary)] font-medium hover:brightness-110 cursor-pointer"
                                  >
                                    待下线
                                  </button>
                                );
                              } else if (
                                tableMode === "compact" &&
                                st === "pending" &&
                                (bpInfo.text.includes("差") || Number(p.bp_missing_runs ?? 0) > 0)
                              ) {
                                const missingMatch = bpInfo.text.match(/差\s*\d+\s*张?/);
                                const missRuns = Number(p.bp_missing_runs ?? 0);
                                const chShort = Number(p.children_bp_short_count ?? 0);
                                cellTitle = `${stInfo.text} · ${
                                  missRuns > 0 ? `蓝图总流程缺 ${missRuns}` : bpInfo.tip || bpInfo.text
                                }（点击在工作台绑定蓝图）`;
                                content = (
                                  <div className="flex items-center justify-center gap-1 flex-wrap">
                                    <button
                                      type="button"
                                      onClick={(e) => {
                                        e.stopPropagation();
                                        openPlanBlueprintInline(p.id);
                                      }}
                                      className="truncate text-[var(--accent-red)] font-medium hover:underline cursor-pointer"
                                    >
                                      缺图
                                      {missingMatch && missRuns > 0
                                        ? ` · ${missingMatch[0]}(${missRuns}流)`
                                        : missingMatch
                                        ? ` · ${missingMatch[0]}`
                                        : missRuns > 0
                                        ? ` · 差${missRuns}流`
                                        : ""}
                                    </button>
                                    {chShort > 0 && (
                                      <button
                                        type="button"
                                        title={(p.children_bp_short_details ?? []).join("\n") || "点击查看缺图子项"}
                                        onClick={(e) => {
                                          e.stopPropagation();
                                          setBpAuditMother({ id: p.id, name: String(p.product_name ?? `#${p.id}`) });
                                          setBpAuditOpen(true);
                                        }}
                                        className="px-1 py-px text-[10px] rounded-[2px] bg-[var(--accent-red)]/15 text-[var(--accent-red)] border border-[var(--accent-red)]/40 hover:bg-[var(--accent-red)]/25 cursor-pointer shrink-0"
                                      >
                                        子缺{chShort}
                                      </button>
                                    )}
                                  </div>
                                );
                              } else {
                                const tone = stInfo.isShort
                                  ? "text-[var(--accent-red)] font-medium"
                                  : stInfo.isWaiting
                                  ? "text-[var(--accent-yellow)]"
                                  : isRunningStatus(st)
                                  ? "text-[var(--accent-cyan)]"
                                  : isDoneStatus(st)
                                  ? "text-[var(--text-secondary)]"
                                  : "text-[var(--text-primary)]";
                                const chShort = Number(p.children_bp_short_count ?? 0);
                                content =
                                  chShort > 0 ? (
                                    <div className="flex items-center justify-center gap-1 min-w-0">
                                      <span className={`truncate ${tone}`}>{stInfo.text}</span>
                                      <button
                                        type="button"
                                        title={(p.children_bp_short_details ?? []).join("\n") || "点击查看缺图子项"}
                                        onClick={(e) => {
                                          e.stopPropagation();
                                          setBpAuditMother({ id: p.id, name: String(p.product_name ?? `#${p.id}`) });
                                          setBpAuditOpen(true);
                                        }}
                                        className="px-1 py-px text-[10px] leading-tight rounded-[2px] bg-[var(--accent-red)]/15 text-[var(--accent-red)] border border-[var(--accent-red)]/40 hover:bg-[var(--accent-red)]/25 cursor-pointer shrink-0"
                                      >
                                        子项缺图{chShort}
                                      </button>
                                    </div>
                                  ) : (
                                    <span className={`truncate block ${tone}`}>{stInfo.text}</span>
                                  );
                              }
                              break;
                            case 8: // 人物（可双击编辑）
                              content = isEditingThis ? (
                                <input
                                  autoFocus
                                  value={editingCell.value}
                                  onChange={(e) => setEditingCell({ ...editingCell, value: e.target.value })}
                                  onBlur={() => void commitInlineEdit()}
                                  onKeyDown={(e) => {
                                    if (e.key === "Enter") void commitInlineEdit();
                                    if (e.key === "Escape") setEditingCell(null);
                                  }}
                                  onClick={(e) => e.stopPropagation()}
                                  className="w-full px-1 py-0.5 bg-[var(--bg-dark)] border border-[var(--primary)] rounded-[2px] text-[12px] outline-none"
                                />
                              ) : (
                                <span
                                  onDoubleClick={(e) => {
                                    if (isSyn || isDoneStatus(st)) return;
                                    e.stopPropagation();
                                    setEditingCell({ planId: p.id, col: 8, value: p.char_name || "" });
                                  }}
                                  className="block truncate cursor-text"
                                >
                                  {isSyn ? "" : p.char_name || "-"}
                                </span>
                              );
                              break;
                            case 9: // 流程 / 排布（点击打开工作台调整并行线数与单线流程）
                              content = isSyn ? (
                                ""
                              ) : (
                                <button
                                  type="button"
                                  title="点击在工作台调整并行线数与单线流程"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    setWorkbenchPlanId(p.id);
                                    setWorkbenchOpen(true);
                                  }}
                                  className="tabular-nums whitespace-nowrap hover:text-[var(--primary)] hover:underline cursor-pointer"
                                >
                                  {p.parallels ?? 1}线×{p.runs ?? 0}
                                </button>
                              );
                              break;
                            case 10: // 蓝图（点击展开内联蓝图托盘）
                              if (!isSyn) {
                                const missRuns = Number(p.bp_missing_runs ?? 0);
                                const isShortBp = bpInfo.text.includes("差") || missRuns > 0;
                                const label =
                                  missRuns > 0 && !bpInfo.text.includes("流程")
                                    ? `${bpInfo.text} 缺${missRuns}流程`
                                    : bpInfo.text;
                                cellTitle = missRuns > 0 ? `${bpInfo.tip || ""} · 总流程缺 ${missRuns}` : bpInfo.tip;
                                content = (
                                  <button
                                    type="button"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      openPlanBlueprintInline(p.id);
                                    }}
                                    className={`block w-full text-left truncate hover:underline cursor-pointer ${
                                      isShortBp
                                        ? "text-[var(--accent-red)]"
                                        : bpInfo.text.includes("✔")
                                        ? "text-[var(--accent-green)]"
                                        : "text-[var(--text-primary)]"
                                    }`}
                                  >
                                    {label}
                                  </button>
                                );
                              }
                              break;
                            case 11: { // 时长（运行中动态倒计时）
                              if (isSyn) break;
                              const actKey = String(p.activity ?? "");
                              const isSciRow =
                                actKey === "invention" ||
                                actKey === "copying" ||
                                actKey === "researching_material_efficiency" ||
                                actKey === "researching_time_efficiency";
                              if (isSciRow) {
                                const tipParts: string[] = [];
                                if (p.time_per_job) tipParts.push(`单次 ${fmtDhms(Number(p.time_per_job))}`);
                                tipParts.push(`并行 ${p.parallels ?? 1} 线`);
                                tipParts.push(`预计总工期 ${fmtDhms(Number(p.calculated_time ?? p.duration_sec ?? 0))}`);
                                if (actKey === "invention" && p.success_rate != null) {
                                  tipParts.push(`成功率 ${(Number(p.success_rate) * 100).toFixed(1)}%`);
                                  if (p.expected_runs != null) tipParts.push(`期望产出 ${Number(p.expected_runs).toFixed(1)} 流程`);
                                }
                                cellTitle = tipParts.join(" · ");
                              }
                              if (isRunningStatus(st)) {
                                if (p.remaining_sec !== null && p.remaining_sec !== undefined) {
                                  content = <RunningCountdownCell initialSec={Number(p.remaining_sec)} />;
                                } else {
                                  content = fmtDhms(Number(p.calculated_time ?? p.duration_sec ?? 0));
                                }
                              } else if (isReadyStatus(st)) {
                                content = <span className="text-[var(--accent-orange)]">待下线</span>;
                              } else if (isDoneStatus(st)) {
                                content = <span className="text-[var(--text-secondary)]">已完成</span>;
                              } else {
                                content = <span className="tabular-nums">{fmtDhms(Number(p.calculated_time ?? p.duration_sec ?? 0))}</span>;
                              }
                              break;
                            }
                            case 12: // 产能
                              content = isSyn ? "" : fmtNum(Number(p.daily_output ?? 0), 2);
                              break;
                            case 13: // 设施（可双击编辑）
                              cellTitle = p.facility || "";
                              content = isEditingThis ? (
                                <input
                                  autoFocus
                                  value={editingCell.value}
                                  onChange={(e) => setEditingCell({ ...editingCell, value: e.target.value })}
                                  onBlur={() => void commitInlineEdit()}
                                  onKeyDown={(e) => {
                                    if (e.key === "Enter") void commitInlineEdit();
                                    if (e.key === "Escape") setEditingCell(null);
                                  }}
                                  onClick={(e) => e.stopPropagation()}
                                  className="w-full px-1 py-0.5 bg-[var(--bg-dark)] border border-[var(--primary)] rounded-[2px] text-[12px] outline-none text-right"
                                />
                              ) : (
                                <span
                                  onDoubleClick={(e) => {
                                    if (isSyn || isDoneStatus(st)) return;
                                    e.stopPropagation();
                                    setEditingCell({ planId: p.id, col: 13, value: p.facility || "" });
                                  }}
                                  className="block truncate cursor-text"
                                >
                                  {isSyn ? "" : p.facility || "-"}
                                </span>
                              );
                              break;
                            case 14: // 输出
                              content = isSyn ? "" : p.output_hangar || "-";
                              break;
                            case 15: { // 成本（科研行显示总投入）
                              if (isSyn) break;
                              const actKey = String(p.activity ?? "");
                              const isSciRow =
                                actKey === "invention" ||
                                actKey === "copying" ||
                                actKey === "researching_material_efficiency" ||
                                actKey === "researching_time_efficiency";
                              const costVal = isSciRow
                                ? Number(p.total_cost ?? p.material_cost ?? 0)
                                : Number(p.material_cost ?? 0);
                              cellTitle = isSciRow
                                ? `投入总成本（含材料/解码器与系统安装费）: ${costVal.toLocaleString("zh-CN", { maximumFractionDigits: 0 })} ISK`
                                : `${costVal.toLocaleString("zh-CN", { maximumFractionDigits: 0 })} ISK`;
                              content =
                                tableMode === "compact"
                                  ? fmtIsk(costVal, 1)
                                  : costVal.toLocaleString("zh-CN", { maximumFractionDigits: 0 });
                              break;
                            }
                            case 16: { // 自制成本/件（科研行显示单流程/单级成本）
                              if (isSyn) break;
                              const actKey = String(p.activity ?? "");
                              const isSciRow =
                                actKey === "invention" ||
                                actKey === "copying" ||
                                actKey === "researching_material_efficiency" ||
                                actKey === "researching_time_efficiency";
                              if (isSciRow) {
                                const unitVal = p.unit_research_cost ?? p.make_cost;
                                const suffix =
                                  actKey === "researching_material_efficiency" ||
                                  actKey === "researching_time_efficiency"
                                    ? "/级"
                                    : "/流";
                                if (unitVal === null || unitVal === undefined || Number(unitVal) <= 0) {
                                  content = <span className="text-[var(--text-secondary)]">—</span>;
                                } else {
                                  const tip =
                                    actKey === "invention"
                                      ? `单流程发明费（期望产出 ${Number(p.expected_runs ?? 0).toFixed(1)} 流程，成功率 ${(Number(p.success_rate ?? 0) * 100).toFixed(1)}%）`
                                      : actKey === "copying"
                                      ? "单流程拷贝费"
                                      : "单级研究费";
                                  cellTitle = tip;
                                  content = (
                                    <span className="text-[var(--accent-cyan)]">
                                      {Number(unitVal).toLocaleString("zh-CN", { maximumFractionDigits: 0 })}
                                      <span className="text-[10px] text-[var(--text-secondary)] ml-0.5">{suffix}</span>
                                    </span>
                                  );
                                }
                              } else {
                                content =
                                  p.make_cost === null || p.make_cost === undefined
                                    ? "—"
                                    : Number(p.make_cost).toLocaleString("zh-CN", {
                                        minimumFractionDigits: 2,
                                        maximumFractionDigits: 2,
                                      });
                              }
                              break;
                            }
                            case 17: { // 利润
                              if (isSyn) break;
                              const actKey = String(p.activity ?? "");
                              const isCostOnly =
                                Boolean(p.is_cost_only) ||
                                actKey === "copying" ||
                                actKey === "researching_material_efficiency" ||
                                actKey === "researching_time_efficiency";
                              if (isCostOnly) {
                                cellTitle = "前置/升值成本作业，不直接产生市场销售收入";
                                content = <span className="text-[var(--text-secondary)]">—</span>;
                                break;
                              }
                              if (actKey === "invention" && !p.downstream_available) {
                                cellTitle = "未能获取下游 T2 成品市价";
                                content = <span className="text-[var(--text-secondary)]">—</span>;
                                break;
                              }
                              if (actKey === "invention") {
                                cellTitle = `含本次发明分摊费的 T2 下游预期总毛利（${p.downstream_product_name || "T2 产物"}，ME${p.output_me ?? 2}/TE${p.output_te ?? 4}）`;
                              }
                              if (indent > 0 && (p.sub_sell_short || (p.sub_savings !== undefined && p.sub_savings !== null))) {
                                if (p.sub_sell_short) {
                                  cellTitle =
                                    p.sub_savings !== null && p.sub_savings !== undefined
                                      ? `市场卖单挂量不足以全额购买，需自制（与卖单差价: ${Math.round(Number(p.sub_savings)).toLocaleString("zh-CN")} ISK）`
                                      : "市场卖单挂量不足或无挂单，需自制保证供应";
                                  content = (
                                    <span className="inline-flex items-center px-1.5 py-0.5 rounded-[2px] border text-[10px] leading-none bg-[var(--accent-yellow)]/15 text-[var(--accent-yellow)] border-[var(--accent-yellow)]/50">
                                      盘口缺货·自制
                                    </span>
                                  );
                                  break;
                                }
                                const sv = Number(p.sub_savings);
                                const outStr =
                                  p.sub_outsource_total != null
                                    ? `不扣税外购价 ${fmtIsk(Number(p.sub_outsource_total), 1)} vs 自制成本 ${fmtIsk(Number(p.material_cost ?? 0), 1)}`
                                    : "自制省钱口径（不扣销售税）";
                                cellTitle = `${p.sub_reason || (sv >= 0 ? "比外购省" : "比外购贵")}：${outStr}`;
                                content = (
                                  <span className={sv >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>
                                    {tableMode === "compact"
                                      ? sv >= 0
                                        ? `省 ${fmtIsk(sv, 1)}`
                                        : `贵 ${fmtIsk(Math.abs(sv), 1)}`
                                      : sv >= 0
                                      ? `省 ${Math.round(sv).toLocaleString("zh-CN")}`
                                      : `贵 ${Math.round(sv).toLocaleString("zh-CN")}`}
                                  </span>
                                );
                                break;
                              }
                              const pv = Number(p.profit ?? 0);
                              const rawMkt = Number(p.market_margin ?? 0);
                              const rawMar = Number(p.margin ?? 0);
                              const mv = rawMkt !== 0 ? rawMkt : rawMar;
                              const tier = getMarginTierMeta(mv);
                              cellTitle = `${pv.toLocaleString("zh-CN", { maximumFractionDigits: 0 })} ISK (${mv.toFixed(1)}%)`;
                              content =
                                tableMode === "compact" ? (
                                  <span className="inline-flex items-center gap-1.5 justify-end tabular-nums">
                                    <span className={pv > 0 ? "text-[var(--accent-green)]" : pv < 0 ? "text-[var(--accent-red)]" : ""}>
                                      {pv > 0 ? `+${fmtIsk(pv, 1)}` : pv < 0 ? `-${fmtIsk(Math.abs(pv), 1)}` : "0"}
                                    </span>
                                    <span className={`px-1.5 py-0.5 rounded-[2px] border text-[11px] leading-none min-w-[54px] text-center ${tier.cls}`}>
                                      {tier.prefix}{mv.toFixed(1)}%
                                    </span>
                                  </span>
                                ) : (
                                  <span className={pv > 0 ? "text-[var(--accent-green)]" : pv < 0 ? "text-[var(--accent-red)]" : ""}>
                                    {pv.toLocaleString("zh-CN", { maximumFractionDigits: 0 })}
                                  </span>
                                );
                              break;
                            }
                            case 18: { // 市场利润率%
                              if (isSyn) break;
                              const actKey = String(p.activity ?? "");
                              const isCostOnly =
                                Boolean(p.is_cost_only) ||
                                actKey === "copying" ||
                                actKey === "researching_material_efficiency" ||
                                actKey === "researching_time_efficiency";
                              if (isCostOnly || (actKey === "invention" && !p.downstream_available)) {
                                cellTitle = isCostOnly
                                  ? "前置/升值成本作业，不直接产生市场销售收入"
                                  : "未能获取下游 T2 成品市价";
                                content = <span className="text-[var(--text-secondary)]">—</span>;
                                break;
                              }
                              if (actKey === "invention") {
                                cellTitle = "含本次发明分摊费的下游 T2 预期每流程利润率%";
                              }
                              const rawMkt = Number(p.market_margin ?? 0);
                              const rawMar = Number(p.margin ?? 0);
                              const mv = rawMkt !== 0 ? rawMkt : rawMar;
                              const tier = getMarginTierMeta(mv);
                              content = (
                                <span className={`inline-block px-1.5 py-0.5 rounded-[2px] border text-[11px] leading-none min-w-[54px] text-center ${tier.cls}`}>
                                  {tier.prefix}{mv.toFixed(1)}%
                                </span>
                              );
                              break;
                            }
                            case 19: { // 个人利润率%
                              if (isSyn) break;
                              const actKey = String(p.activity ?? "");
                              const isCostOnly =
                                Boolean(p.is_cost_only) ||
                                actKey === "copying" ||
                                actKey === "researching_material_efficiency" ||
                                actKey === "researching_time_efficiency";
                              if (isCostOnly || (actKey === "invention" && !p.downstream_available)) {
                                cellTitle = isCostOnly
                                  ? "前置/升值成本作业，不直接产生市场销售收入"
                                  : "未能获取下游 T2 成品市价";
                                content = <span className="text-[var(--text-secondary)]">—</span>;
                                break;
                              }
                              if (actKey === "invention") {
                                cellTitle = `下游预期利润率%（成功率 ${(Number(p.success_rate ?? 0) * 100).toFixed(1)}%，期望 ${Number(p.expected_runs ?? 0).toFixed(1)} 流程）`;
                              }
                              const pv = Number(p.personal_margin ?? p.market_margin ?? p.margin ?? 0);
                              content = (
                                <span className={pv > 0 ? "text-[var(--accent-green)]" : pv < 0 ? "text-[var(--accent-red)]" : ""}>
                                  {pv.toFixed(1)}%
                                </span>
                              );
                              break;
                            }
                            default:
                              break;
                          }

                          return (
                            <td
                              key={col.index}
                              title={cellTitle}
                              className={`px-1.5 border-r border-[var(--border)]/40 truncate tabular-nums ${alignCls}`}
                            >
                              {content}
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
            );
            if (!workbenchOpen) return tablePane;
            return (
              <RhineSplitView
                direction="horizontal"
                initialRatio={0.60}
                minRatio={0.38}
                maxRatio={0.78}
                persistKey="industry_workbench_split_v1"
                className="flex-1 min-h-0"
                first={tablePane}
                second={
                  <PlanWorkbenchDrawer
                    plan={plans.find((x) => !x._synthetic && x.id === workbenchPlanId) ?? null}
                    matPriceType={priceSettings.mat_price_type}
                    onChangeMatPriceType={(mode) => void updatePriceSetting({ mat_price_type: mode })}
                    onClose={() => setWorkbenchOpen(false)}
                    onRefreshPlans={() => loadPlans(true)}
                    onPatchPlan={handlePatchPlan}
                    onStartPlan={async (pid) => {
                      const target = plans.find((x) => !x._synthetic && x.id === pid);
                      if (target) {
                        await handleStatusAction([target], "start");
                      } else {
                        await apiSend("POST", `/api/industry/plans/${pid}/status`, { action: "start" });
                        loadPlans(true);
                      }
                    }}
                    onRevertPlan={async (pid) => {
                      const target = plans.find((x) => !x._synthetic && x.id === pid);
                      if (target) {
                        await handleStatusAction([target], "revert");
                      } else {
                        await apiSend("POST", `/api/industry/plans/${pid}/status`, { action: "revert" });
                        loadPlans(true);
                      }
                    }}
                    onCompletePlan={(pid) => {
                      const target = plans.find((x) => !x._synthetic && x.id === pid);
                      if (target) setCompleteTargets([target]);
                    }}
                    autoExpandBpSeq={autoExpandBpSeq}
                    onCreatePrereq={(req) => {
                      setResearchPrefill(req);
                      setResearchOpen(true);
                    }}
                    onOpenCostWindow={(pid, name) => {
                      if (isDesktopEnv()) {
                        void openToolWindow(
                          `cost-breakdown:${pid}`,
                          `/window/cost-breakdown?planId=${pid}&name=${encodeURIComponent(name)}`,
                          `核算 — ${name}`,
                          1120,
                          720,
                          false
                        );
                      } else {
                        setCostPlanId(pid);
                      }
                    }}
                    onOpenResearchWindow={(bpId, bpName) => {
                      if (isDesktopEnv()) {
                        void openToolWindow(
                          `research-cost:${bpId}`,
                          `/window/research-cost?blueprintTypeId=${bpId}&blueprintName=${encodeURIComponent(bpName)}`,
                          `研究分析 — ${bpName}`,
                          680,
                          560,
                          false
                        );
                      } else {
                        const target = plans.find((x) => !x._synthetic && x.id === workbenchPlanId);
                        if (target) setResearchCostTarget(target);
                      }
                    }}
                  />
                }
              />
            );
          })()
        ) : view === "gantt" ? (
          /* 真 BOM 依赖甘特图（对齐 FGanttChart.qml） */
          <div className="flex flex-col flex-1 min-h-0">
            <div ref={ganttScrollRef} className="flex-1 min-h-0 overflow-auto relative bg-[var(--bg-surface)]">
              {ganttData.rows.length === 0 ? (
                <div className="flex items-center justify-center h-full text-[12px] text-[var(--text-secondary)]">
                  暂无排期数据
                </div>
              ) : (
                <div
                  className="relative"
                  style={{
                    width: ganttContentW,
                    height: ganttHeaderH + ganttData.rows.length * ganttRowH + 16,
                  }}
                >
                  {/* 表头日期刻度 (MM-dd) */}
                  <div
                    className="sticky top-0 z-10 flex items-end border-b border-[var(--border)] bg-[var(--bg-surface)]"
                    style={{ height: ganttHeaderH }}
                  >
                    <div
                      className="sticky left-0 z-20 h-full px-2 flex items-center text-[11px] font-medium text-[var(--text-secondary)] bg-[var(--bg-surface)] border-r border-[var(--border)]"
                      style={{ width: ganttLabelW }}
                    >
                      产品 / 依赖层级
                    </div>
                    <div className="relative flex-1 h-full">
                      {ganttTicks.map((h) => (
                        <span
                          key={h}
                          style={{ left: h * ganttPxH }}
                          className="absolute bottom-1.5 -translate-x-1/2 text-[10px] font-mono text-[var(--text-secondary)] whitespace-nowrap"
                        >
                          {fmtMmDd(ganttData.axis_start_ms + h * 3600000)}
                        </span>
                      ))}
                    </div>
                  </div>

                  {/* 垂直日期辅助线 */}
                  {ganttTicks.map((h) => (
                    <div
                      key={`line-${h}`}
                      style={{
                        left: ganttLabelW + h * ganttPxH,
                        top: ganttHeaderH,
                        height: ganttData.rows.length * ganttRowH + 8,
                      }}
                      className="absolute w-px bg-[var(--border)]/60 pointer-events-none"
                    />
                  ))}

                  {/* 当前时间线 */}
                  {nowOffsetHours !== null && (
                    <div
                      style={{
                        left: ganttLabelW + nowOffsetHours * ganttPxH,
                        top: ganttHeaderH,
                        height: ganttData.rows.length * ganttRowH + 8,
                      }}
                      className="absolute w-0.5 bg-[var(--accent-red)]/80 pointer-events-none z-10"
                      title="当前时刻"
                    />
                  )}

                  {/* 甘特条形行 */}
                  {ganttData.rows.map((r, idx) => {
                    const startH = Number(r.start_hours ?? r.start ?? 0);
                    const durH = Number(r.duration_hours ?? r.duration ?? 0);
                    const startX = startH * ganttPxH;
                    const barW = Math.max(durH * ganttPxH, 4);
                    const barColor = GANTT_BAR_COLORS[idx % GANTT_BAR_COLORS.length];
                    const endLabel = r.end_text || r.endText || "";
                    const indentPx = Number(r.indent || 0) * 12;
                    return (
                      <div
                        key={`${r.plan_id ?? r.planId}-${idx}`}
                        style={{ height: ganttRowH }}
                        className="flex items-center border-b border-[var(--border)]/50 hover:bg-[var(--row-hover-bg)]"
                      >
                        <div
                          className="sticky left-0 z-[5] h-full flex items-center px-2 bg-[var(--bg-surface)] border-r border-[var(--border)]/60 truncate text-[12px]"
                          style={{ width: ganttLabelW, paddingLeft: 8 + indentPx }}
                          title={`${r.name} (${r.activity_label})`}
                        >
                          {r.indent > 0 && <span className="text-[var(--text-secondary)] mr-1 text-[10px]">└</span>}
                          <span className="truncate">{r.product_name || r.name}</span>
                        </div>
                        <div className="relative flex-1 h-full">
                          <div
                            style={{
                              left: startX,
                              width: barW,
                              backgroundColor: barColor,
                              top: 4,
                              height: ganttRowH - 8,
                            }}
                            className="absolute rounded-[1px] flex items-center justify-center text-[11px] text-[var(--text-on-primary)] font-medium overflow-hidden whitespace-nowrap"
                            title={`${r.name} · ${r.activity_label || r.category} · 状态: ${STATUS_LABELS[r.status] || r.status} · 起点 +${startH.toFixed(1)}h · 工期 ${durH.toFixed(1)}h · 预计完成 ${endLabel}`}
                          >
                            {barW > 40 ? `${Math.round(durH)}h` : ""}
                          </div>
                          <span
                            style={{ left: startX + barW + 6, top: 4, height: ganttRowH - 8 }}
                            className="absolute flex items-center text-[10px] font-mono text-[var(--text-primary)] whitespace-nowrap"
                          >
                            {endLabel}
                          </span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
            {/* 底部时间粒度滑块 */}
            <div className="flex items-center gap-3 px-3 h-8 border-t border-[var(--border)] bg-[var(--bg-dark)] shrink-0 text-[11px] text-[var(--text-secondary)]">
              <span>时间粒度</span>
              <input
                type="range"
                min={4}
                max={60}
                step={1}
                value={ganttPxPerHour}
                onChange={(e) => setGanttPxPerHour(Number(e.target.value))}
                className="flex-1 accent-[var(--primary)]"
              />
              <span className="w-20 text-right tabular-nums">每小时 {ganttPxPerHour} px</span>
              <RhineButton size="compact" onClick={scrollToNow}>
                定位当前
              </RhineButton>
              <RhineButton size="compact" icon="arrows-clockwise" onClick={loadGantt}>
                刷新排期
              </RhineButton>
            </div>
          </div>
        ) : (
          /* 可开工反查视图（消费 GET /api/industry/startable） */
          <div className="flex flex-col flex-1 min-h-0">
            <div className="flex items-center gap-2 px-3 py-2 border-b border-[var(--border)] bg-[var(--bg-dark)] shrink-0 flex-wrap text-[12px]">
              <span className="text-[var(--text-secondary)]">材料机库</span>
              <select
                value={startableHangarId}
                onChange={(e) => {
                  const id = Number(e.target.value);
                  setStartableHangarId(id);
                  loadStartable(id);
                }}
                className="h-7 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 text-[11px]"
              >
                {hangars.length === 0 ? (
                  <option value={0}>默认机库</option>
                ) : (
                  hangars.map((h) => (
                    <option key={h.id} value={h.id}>
                      {h.name}
                    </option>
                  ))
                )}
              </select>
              <select
                value={startableActivity}
                onChange={(e) => setStartableActivity(e.target.value as "manufacturing" | "reaction")}
                className="h-7 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 text-[11px]"
              >
                <option value="manufacturing">制造</option>
                <option value="reaction">反应</option>
              </select>
              <label className="inline-flex items-center gap-1.5 text-[11px] text-[var(--text-secondary)] cursor-pointer">
                <input
                  type="checkbox"
                  checked={onlyStartable}
                  onChange={(e) => setOnlyStartable(e.target.checked)}
                  className="accent-[var(--primary)]"
                />
                仅看立即可开工
              </label>
              <RhineButton size="compact" icon="arrows-clockwise" onClick={() => loadStartable()} disabled={startableLoading}>
                {startableLoading ? "反查中..." : "刷新反查"}
              </RhineButton>
              <RhineButton size="compact" variant="primary" onClick={() => setStartableFillOpen(true)}>
                批量从库存填充 ({startableItems.filter((i) => i.runs > 0).length})
              </RhineButton>
              <RhineButton
                size="compact"
                icon="star"
                className="ml-auto"
                onClick={() => askAi("请结合我的机库库存与蓝图，列出当前立即可开工且利润率最高的生产方案")}
              >
                AI 推荐组合
              </RhineButton>
            </div>
            <RhineCard className="flex-1 min-h-0 border-0 rounded-none">
              <RhineDataTable
                data={startableItems}
                columns={startableCols}
                persistKey="industry_startable_v2"
                getRowId={(r) => `${r.product_type_id}_${r.blueprint_type_id}`}
                showSearchBar
                searchPlaceholder="筛选可开工产品..."
                emptyText={startableLoading ? "正在反查库存可开工蓝图..." : "当前机库库存无可开工候选"}
              />
            </RhineCard>
          </div>
        )}
      </div>

      {/* 4. 纯信息底部状态栏（所有按钮已统一收拢至顶部 2 行指挥条） */}
      {view !== "gantt" && (
        <div className="flex items-center justify-between px-3 h-8 shrink-0 text-[11px] text-[var(--text-secondary)] gap-3 border-t border-[var(--border)]/60 bg-[var(--bg-dark)] tabular-nums">
          <div className="flex items-center gap-2 min-w-0 truncate">
            <RhineBadge tone="yellow">运行中 {stats.running}</RhineBadge>
            <RhineBadge tone="neutral">待排 {stats.pending}</RhineBadge>
            <RhineBadge tone={stats.ready > 0 ? "green" : "neutral"}>待下线 {stats.ready}</RhineBadge>
            <span className="truncate">备料产线 {stats.prepared_lines}</span>
            {readyPlans.length > 0 && (
              <RhineButton size="compact" variant="primary" onClick={() => setCompleteTargets(readyPlans)}>
                全部下线 ({readyPlans.length})
              </RhineButton>
            )}
          </div>
          <div className="flex items-center gap-3 shrink-0">
            <span>
              待购 <b className="text-[var(--text-primary)]">{fmtIsk(stats.prep_buy_isk, 0)}</b> ISK · {fmtNum(stats.prep_buy_vol, 0)} m³
            </span>
          </div>
        </div>
      )}

      {/* 行右键菜单（5 组，含「智能调整」二级子菜单） */}
      <RhineContextMenu
        open={Boolean(rowMenu)}
        x={rowMenu?.x ?? 0}
        y={rowMenu?.y ?? 0}
        items={rowMenu ? buildRowMenuItems(rowMenu.row, rowMenu.targets) : []}
        onClose={() => setRowMenu(null)}
      />

      {/* 表头右键菜单（列显隐切换） */}
      {headerMenu && (
        <div
          className="fixed z-50 min-w-[160px] max-h-[75vh] overflow-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl py-1 text-[12px]"
          style={{
            left: Math.min(headerMenu.x, window.innerWidth - 176),
            top: Math.min(headerMenu.y, Math.max(8, window.innerHeight - 360)),
          }}
          onMouseDown={(e) => e.stopPropagation()}
        >
          <div className="px-3 py-1 text-[10px] text-[var(--text-secondary)] border-b border-[var(--border)]/50">
            显示/隐藏列
          </div>
          {PLAN_COLUMNS.map((col) => {
            const checked = !hiddenCols.has(col.index);
            return (
              <label
                key={col.index}
                className="flex items-center gap-2 px-3 py-1 hover:bg-[var(--bg-hover)] cursor-pointer"
              >
                <input
                  type="checkbox"
                  checked={checked}
                  disabled={col.index === 3}
                  onChange={() => {
                    setHiddenCols((prev) => {
                      const next = new Set(prev);
                      if (next.has(col.index)) next.delete(col.index);
                      else next.add(col.index);
                      return next;
                    });
                  }}
                  className="accent-[var(--primary)]"
                />
                <span>{col.title}</span>
              </label>
            );
          })}
        </div>
      )}

      {/* 备注编辑弹窗 */}
      <RhineDialog
        open={Boolean(noteTarget)}
        onOpenChange={(o) => {
          if (!o) {
            setNoteTarget(null);
            setNoteTargets([]);
          }
        }}
        title={
          noteTargets.length > 1
            ? `批量编辑备注（共 ${noteTargets.length} 项）`
            : noteTarget
            ? `编辑备注 · #${noteTarget.id}`
            : "编辑备注"
        }
        width={420}
      >
        <div className="space-y-3">
          <div className="text-[12px] text-[var(--text-secondary)]">
            {noteTargets.length > 1
              ? `将为选中的 ${noteTargets.length} 条计划统一写入备注`
              : noteTarget?.product_name ?? noteTarget?.bp_name ?? ""}
          </div>
          <RhineInput
            label="备注内容"
            value={noteDraft}
            onChange={(e) => setNoteDraft(e.target.value)}
            placeholder="输入计划备注..."
            onKeyDown={(e) => {
              if (e.key === "Enter" && noteTarget) {
                const list = noteTargets.length > 1 ? noteTargets : [noteTarget];
                void Promise.all(list.map((it) => handlePatchPlan(it.id, { notes: noteDraft }))).then(() => {
                  pushToast("备注已保存", `已更新 ${list.length} 项`, "success");
                  setNoteTarget(null);
                  setNoteTargets([]);
                });
              }
            }}
          />
          <div className="flex justify-end gap-2">
            <RhineButton
              size="compact"
              onClick={() => {
                setNoteTarget(null);
                setNoteTargets([]);
              }}
            >
              取消
            </RhineButton>
            <RhineButton
              size="compact"
              variant="primary"
              onClick={() => {
                if (noteTarget) {
                  const list = noteTargets.length > 1 ? noteTargets : [noteTarget];
                  void Promise.all(list.map((it) => handlePatchPlan(it.id, { notes: noteDraft }))).then(() => {
                    pushToast("备注已保存", `已更新 ${list.length} 项`, "success");
                    setNoteTarget(null);
                    setNoteTargets([]);
                  });
                }
              }}
            >
              保存
            </RhineButton>
          </div>
        </div>
      </RhineDialog>

      {/* 统一策略配置弹窗（定价口径 + 挂买单净差价门槛 + 一键最优与排线） */}
      <RhineDialog
        open={strategyDialogOpen}
        onOpenChange={setStrategyDialogOpen}
        title="工业策略配置"
        subtitle="持久化到 settings.json，采购小助手、BOM 决策与「一键全部最优」共用"
        width={520}
        footer={
          <div className="flex items-center justify-between w-full">
            <RhineButton size="compact" onClick={() => void handleSavePrices()}>
              保存价格快照
            </RhineButton>
            <div className="flex items-center gap-2">
              <RhineButton onClick={() => setStrategyDialogOpen(false)}>取消</RhineButton>
              <RhineButton
                variant="primary"
                disabled={strategySaving}
                onClick={() => void handleSaveStrategyDialog()}
              >
                {strategySaving ? "保存中..." : "保存并应用"}
              </RhineButton>
            </div>
          </div>
        }
      >
        <div className="space-y-4 text-[12px]">
          <div className="space-y-2">
            <div className="text-[11px] font-semibold text-[var(--text-secondary)]">定价口径</div>
            <div className="flex items-center gap-2">
              <span className="w-10 text-[var(--text-secondary)]">材料</span>
              <select
                value={strategyDraft.mat_hub}
                onChange={(e) => setStrategyDraft((d) => ({ ...d, mat_hub: e.target.value }))}
                className="h-7 flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2"
              >
                {hubs.map((h) => (
                  <option key={h} value={h}>{h}</option>
                ))}
              </select>
              <select
                value={strategyDraft.mat_price_type}
                onChange={(e) => setStrategyDraft((d) => ({ ...d, mat_price_type: e.target.value as "sell" | "buy" | "tiered" }))}
                className="h-7 w-28 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2"
              >
                <option value="tiered">智能分级</option>
                {priceTypes.map((pt) => (
                  <option key={pt.value} value={pt.value}>{pt.label}</option>
                ))}
              </select>
              <input
                type="number"
                step="0.01"
                min="0.01"
                max="100"
                value={strategyDraft.mat_mult}
                onChange={(e) => setStrategyDraft((d) => ({ ...d, mat_mult: e.target.value }))}
                className="w-16 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] tabular-nums"
                title="材料价格系数"
              />
            </div>
            <div className="flex items-center gap-2">
              <span className="w-10 text-[var(--text-secondary)]">成品</span>
              <select
                value={strategyDraft.prod_hub}
                onChange={(e) => setStrategyDraft((d) => ({ ...d, prod_hub: e.target.value }))}
                className="h-7 flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2"
              >
                {hubs.map((h) => (
                  <option key={h} value={h}>{h}</option>
                ))}
              </select>
              <select
                value={strategyDraft.prod_price_type}
                onChange={(e) => setStrategyDraft((d) => ({ ...d, prod_price_type: e.target.value as "sell" | "buy" }))}
                className="h-7 w-28 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2"
              >
                {priceTypes.map((pt) => (
                  <option key={pt.value} value={pt.value}>{pt.label}</option>
                ))}
              </select>
              <input
                type="number"
                step="0.01"
                min="0.01"
                max="100"
                value={strategyDraft.prod_mult}
                onChange={(e) => setStrategyDraft((d) => ({ ...d, prod_mult: e.target.value }))}
                className="w-16 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] tabular-nums"
                title="成品价格系数"
              />
            </div>
          </div>

          <div className="space-y-2 pt-3 border-t border-[var(--border)]/60">
            <div className="text-[11px] font-semibold text-[var(--text-secondary)]">
              挂买单净差价门槛（智能分级下生效，未达标自动归入拖卖单）
            </div>
            <div className="grid grid-cols-3 gap-2">
              <label className="space-y-1">
                <div className="flex items-center justify-between gap-1">
                  <span className="text-[11px] text-[var(--text-secondary)]">
                    买单中介费 (%)
                    {!buyBrokerIsManual && buyBrokerSource ? (
                      <span className="ml-1 text-[10px] text-[var(--accent-green)]">自动·{buyBrokerSource}</span>
                    ) : null}
                  </span>
                  {strategyDraft.buy_order_broker_pct.trim() !== "" && (
                    <button
                      type="button"
                      onClick={() => setStrategyDraft((d) => ({ ...d, buy_order_broker_pct: "" }))}
                      className="text-[10px] text-[var(--primary)] hover:underline cursor-pointer"
                    >
                      恢复读角色
                    </button>
                  )}
                </div>
                <input
                  type="number"
                  step="0.05"
                  min="0"
                  max="10"
                  placeholder={`自动 ${buyBrokerPct}%`}
                  value={strategyDraft.buy_order_broker_pct}
                  onChange={(e) => setStrategyDraft((d) => ({ ...d, buy_order_broker_pct: e.target.value }))}
                  className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] tabular-nums"
                />
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-[var(--text-secondary)]">最低净省钱率 (%)</span>
                <input
                  type="number"
                  step="0.5"
                  min="0"
                  max="50"
                  value={strategyDraft.min_buy_net_save_pct}
                  onChange={(e) => setStrategyDraft((d) => ({ ...d, min_buy_net_save_pct: e.target.value }))}
                  className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] tabular-nums"
                />
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-[var(--text-secondary)]">最低净省钱额 (M)</span>
                <input
                  type="number"
                  step="0.5"
                  min="0"
                  value={strategyDraft.min_buy_net_save_m}
                  onChange={(e) => setStrategyDraft((d) => ({ ...d, min_buy_net_save_m: e.target.value }))}
                  className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] tabular-nums"
                />
              </label>
            </div>
          </div>

          <div className="space-y-2 pt-3 border-t border-[var(--border)]/60">
            <div className="text-[11px] font-semibold text-[var(--text-secondary)]">一键最优与排线策略</div>
            <div className="grid grid-cols-2 gap-2">
              <label className="space-y-1">
                <span className="text-[11px] text-[var(--text-secondary)]">自制最低省钱比例 (%)</span>
                <input
                  type="number"
                  step="0.5"
                  min="0"
                  max="50"
                  value={strategyDraft.min_make_save_pct}
                  onChange={(e) => setStrategyDraft((d) => ({ ...d, min_make_save_pct: e.target.value }))}
                  className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] tabular-nums"
                />
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-[var(--text-secondary)]">自制最低省钱额 (M)</span>
                <input
                  type="number"
                  step="0.5"
                  min="0"
                  value={strategyDraft.min_make_save_m}
                  onChange={(e) => setStrategyDraft((d) => ({ ...d, min_make_save_m: e.target.value }))}
                  className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] tabular-nums"
                />
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-[var(--text-secondary)]">子项目标工期上限</span>
                <select
                  value={strategyDraft.target_child_hours}
                  onChange={(e) => setStrategyDraft((d) => ({ ...d, target_child_hours: e.target.value }))}
                  className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
                >
                  <option value="0">不自动拆并行</option>
                  <option value="12">≤ 12 小时</option>
                  <option value="24">≤ 1 天</option>
                  <option value="48">≤ 2 天</option>
                  <option value="72">≤ 3 天</option>
                  <option value="168">≤ 7 天</option>
                  <option value="336">≤ 14 天</option>
                  <option value="720">≤ 30 天</option>
                </select>
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-[var(--text-secondary)]">蓝图复用策略</span>
                <select
                  value={strategyDraft.bp_reuse_strategy}
                  onChange={(e) =>
                    setStrategyDraft((d) => ({
                      ...d,
                      bp_reuse_strategy: e.target.value as "slot_saver" | "speed" | "clear_scraps",
                    }))
                  }
                  className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
                >
                  <option value="slot_saver">省槽位优先</option>
                  <option value="speed">工期优先</option>
                  <option value="clear_scraps">清仓零碎</option>
                </select>
              </label>
            </div>
          </div>
        </div>
      </RhineDialog>

      {/* 业务弹窗集合（与子代理 4 约定导出契约） */}
      <AddPlanDialog
        open={addOpen}
        onOpenChange={setAddOpen}
        onCreated={() => {
          pushToast("已创建计划", "新计划已写入数据库", "success");
          loadPlans();
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
      <PlanEditDialog
        open={Boolean(editingPlan)}
        plan={editingPlan}
        batchPlans={batchEditingPlans}
        onOpenChange={(o) => {
          if (!o) {
            setEditingPlan(null);
            setBatchEditingPlans([]);
          }
        }}
        onSaved={() => {
          pushToast("计划已更新", "参数已保存并重算指标", "success");
          loadPlans();
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
      <CompletePlansDialog
        open={completeTargets.length > 0}
        plans={completeTargets}
        onOpenChange={(o) => !o && setCompleteTargets([])}
        onCompleted={(msg) => {
          pushToast("下线处理完成", msg, "success");
          loadPlans();
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
      <CostBreakdownDialog open={costPlanId !== null} planId={costPlanId} onOpenChange={(o) => !o && setCostPlanId(null)} />
      <SummaryTableDialog open={summaryKind !== null} kind={summaryKind} onOpenChange={(o) => !o && setSummaryKind(null)} />
      <CharUsageDialog open={charUsageOpen} onOpenChange={setCharUsageOpen} />
      <BlueprintPickerDialog
        open={blueprintTarget !== null}
        planId={blueprintTarget?.id ?? null}
        planName={blueprintTarget?.product_name ?? blueprintTarget?.bp_name}
        onOpenChange={(o) => !o && setBlueprintTarget(null)}
        onSaved={() => {
          pushToast("蓝图绑定已更新", `#${blueprintTarget?.id ?? ""}`, "success");
          loadPlans();
        }}
        onError={(m) => pushToast("绑定蓝图失败", m, "error")}
        onCreatePrereq={(req) => {
          setResearchPrefill(req);
          setResearchOpen(true);
        }}
      />
      <ChildParallelDialog
        open={childParallelTarget !== null}
        planId={childParallelTarget?.id ?? null}
        planIds={childParallelIds}
        planName={childParallelTarget?.product_name ?? childParallelTarget?.bp_name}
        onOpenChange={(o) => {
          if (!o) {
            setChildParallelTarget(null);
            setChildParallelIds([]);
          }
        }}
        onSaved={() => {
          pushToast("子计划并行已更新", "已重算产线配置", "success");
          loadPlans();
        }}
        onError={(m) => pushToast("更新并行配置失败", m, "error")}
      />
      <MaterialCoverageDialog
        open={coverageOpen}
        hangarId={defaultCoverageHangarId}
        hangarName={defaultCoverageHangarName}
        onOpenChange={setCoverageOpen}
        onError={(m) => pushToast("读取物料覆盖失败", m, "error")}
      />
      <ResearchCostDialog
        open={researchCostTarget !== null}
        blueprintTypeId={researchCostTarget?.blueprint_type_id ?? researchCostTarget?.product_type_id ?? null}
        blueprintName={researchCostTarget?.bp_name ?? researchCostTarget?.product_name}
        onOpenChange={(o) => !o && setResearchCostTarget(null)}
        onError={(m) => pushToast("测算研究费用失败", m, "error")}
      />
      <ResearchCopyInventionDialog
        open={researchOpen}
        onOpenChange={(o) => {
          setResearchOpen(o);
          if (!o) setResearchPrefill(null);
        }}
        initialMode={researchPrefill?.mode}
        initialTypeId={researchPrefill?.typeId}
        initialName={researchPrefill?.name}
        initialRuns={researchPrefill?.runs}
        initialParallels={researchPrefill?.parallels}
        onCreated={() => {
          pushToast("已加入计划", "研究/拷贝/发明计划已创建", "success");
          loadPlans();
        }}
        onError={(m) => pushToast("创建计划失败", m, "error")}
      />
      <BlueprintAuditDialog
        open={bpAuditOpen}
        motherPlanId={bpAuditMother?.id ?? null}
        motherPlanName={bpAuditMother?.name}
        onClearMotherFilter={() => setBpAuditMother(null)}
        onOpenChange={(o) => {
          setBpAuditOpen(o);
          if (!o) setBpAuditMother(null);
        }}
        onJumpToPlan={(pid) => {
          openPlanBlueprintInline(pid);
        }}
        onChanged={(msg) => {
          if (msg) pushToast("蓝图齐套", msg, "success");
          loadPlans(true);
          loadBlueprintAuditSummary();
        }}
        onError={(m) => pushToast("蓝图齐套检查失败", m, "error")}
      />
      <MassParallelDialog
        open={parallelTargets.length > 0}
        planIds={parallelTargets.map((p) => p.id)}
        onOpenChange={(o) => !o && setParallelTargets([])}
        onApplied={(summary) => {
          pushToast("并行数已更新", summary || "已批量更新产线并行配置", "success");
          loadPlans();
        }}
        onError={(m) => pushToast("更新并行失败", m, "error")}
      />
      <DecomposeDialog
        open={decomposeTargets.length > 0}
        plans={decomposeTargets}
        onOpenChange={(o) => !o && setDecomposeTargets([])}
        onApplied={(summary) => {
          pushToast("BOM 拆解完成", summary || "已批量生成子制造计划", "success");
          loadPlans();
        }}
        onError={(m) => pushToast("BOM 拆解失败", m, "error")}
      />
      <InventionOutcomeDialog
        open={inventionOutcomeTarget !== null}
        plan={inventionOutcomeTarget}
        onOpenChange={(o) => !o && setInventionOutcomeTarget(null)}
        onCompleted={() => {
          pushToast("发明结算完成", "已登记 T2 蓝图产出并更新状态", "success");
          loadPlans();
        }}
        onError={(m) => pushToast("发明结算失败", m, "error")}
      />
      <PlanMaterialsDialog
        open={materialsTarget !== null}
        plan={materialsTarget}
        onOpenChange={(o) => !o && setMaterialsTarget(null)}
        onCopied={() => pushToast("已复制缺料清单", "可直接粘贴至游戏内批量购买", "success")}
      />
      <StartableFillDialog
        open={startableFillOpen}
        candidates={startableItems}
        onOpenChange={setStartableFillOpen}
        onCreated={(n) => {
          pushToast("已批量排产", `成功加入 ${n} 条可开工制造计划`, "success");
          loadPlans();
        }}
        onError={(m) => pushToast("批量排产失败", m, "error")}
      />
      <PartialStartDialog
        open={Boolean(partialTarget)}
        plan={partialTarget}
        onOpenChange={(o) => !o && setPartialTarget(null)}
        onStarted={() => {
          pushToast("部分启动成功", "已拆分并启动指定产线", "success");
          loadPlans();
        }}
        onError={(t, d) => pushToast(t, d, "error")}
      />
    </div>
  );
};
