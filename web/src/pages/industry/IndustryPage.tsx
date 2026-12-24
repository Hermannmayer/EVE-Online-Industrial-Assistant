/**
 * 工业制造主工作台 IndustryPage：5 区布局 + 20 列树形计划表 + 真 BOM 甘特图 + 库存可开工反查，
 * 对接 api/routes/industry.py 全部核心接口与弹窗契约，逐项对齐 ui_qml/qml/pages/IndustryPage.qml。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard, isDesktopEnv, openToolWindow } from "../../lib/desktop";
import { RhineBadge, RhineButton, RhineCard, RhineInput, RhineSearchField } from "../../components/ui/RhineControls";
import { RhineDialog } from "../../components/ui/RhineDialog";
import { RhineIcon, ItemIcon } from "../../components/ui/RhineIcon";
import { RhineContextMenu, type RhineMenuItem } from "../../components/ui/RhineContextMenu";
import { RhineDataTable } from "../../components/table/RhineDataTable";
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
  mat_price_type: "sell" | "buy";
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
  { index: 3, title: "产品", defaultWidth: 230, minWidth: 140, align: "left", stretch: true, sortable: true, sortKey: "product_name" },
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
  const [tickOffset, setTickOffset] = useState(0);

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

  // 20 列树形表交互状态
  const [collapsedGroups, setCollapsedGroups] = useState<Set<number>>(new Set());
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
  const [noteTarget, setNoteTarget] = useState<ExtendedPlanRow | null>(null);
  const [noteDraft, setNoteDraft] = useState("");
  const [costPlanId, setCostPlanId] = useState<number | null>(null);
  const [completeTargets, setCompleteTargets] = useState<IndustryPlanRow[]>([]);
  const [partialTarget, setPartialTarget] = useState<IndustryPlanRow | null>(null);
  const [summaryKind, setSummaryKind] = useState<"blueprints" | "materials" | "outputs" | null>(null);
  const [charUsageOpen, setCharUsageOpen] = useState(false);
  const [researchOpen, setResearchOpen] = useState(false);
  const [parallelTargets, setParallelTargets] = useState<SimplePlanRow[]>([]);
  const [decomposeTarget, setDecomposeTarget] = useState<SimplePlanRow | null>(null);
  const [inventionOutcomeTarget, setInventionOutcomeTarget] = useState<SimplePlanRow | null>(null);
  const [materialsTarget, setMaterialsTarget] = useState<SimplePlanRow | null>(null);
  const [startableFillOpen, setStartableFillOpen] = useState(false);
  const [blueprintTarget, setBlueprintTarget] = useState<ExtendedPlanRow | null>(null);
  const [childParallelTarget, setChildParallelTarget] = useState<ExtendedPlanRow | null>(null);
  const [coverageOpen, setCoverageOpen] = useState(false);
  const [researchCostTarget, setResearchCostTarget] = useState<ExtendedPlanRow | null>(null);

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
          setTickOffset(0);
        })
        .catch((err) => {
          if (!silent) pushToast("读取计划失败", String(err), "error");
        });
    },
    [statusFilter, categoryFilter, pushToast]
  );

  const loadPriceSettings = useCallback(() => {
    void apiGet<PriceSettings>("/api/industry/price-settings")
      .then((res) => {
        setPriceSettings({
          mat_hub: res.mat_hub || "Jita",
          mat_price_type: res.mat_price_type === "buy" ? "buy" : "sell",
          mat_mult: Number(res.mat_mult ?? 1.0),
          prod_hub: res.prod_hub || "Jita",
          prod_price_type: res.prod_price_type === "buy" ? "buy" : "sell",
          prod_mult: Number(res.prod_mult ?? 1.0),
          hubs: res.hubs?.length ? res.hubs : DEFAULT_HUBS,
          price_types: res.price_types?.length ? res.price_types : DEFAULT_PRICE_TYPES,
        });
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

  // 运行中计划倒计时心跳：仅在有运行中计划时每秒本地递减 + 每 30 秒静默同步服务端到期状态
  const hasRunningPlan = useMemo(() => plans.some((p) => isRunningStatus(p.status)), [plans]);
  useEffect(() => {
    const syncTimer = window.setInterval(() => loadPlans(true), 30000);
    if (!hasRunningPlan) {
      return () => window.clearInterval(syncTimer);
    }
    const secTimer = window.setInterval(() => setTickOffset((t) => t + 1), 1000);
    return () => {
      window.clearInterval(secTimer);
      window.clearInterval(syncTimer);
    };
  }, [hasRunningPlan, loadPlans]);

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
    if (!window.confirm(`确定删除 ${desc} 及其连带子项吗？（不会返还已扣库存材料）`)) return;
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
    setCollapsedGroups((prev) => {
      const next = new Set(prev);
      if (next.has(gid)) next.delete(gid);
      else next.add(gid);
      return next;
    });
  };

  // 折叠过滤 + 排序后的可见行
  const visibleRows = useMemo(() => {
    const filtered = plans.filter((p) => {
      if (p._synthetic) return true;
      const gid = Number(p.group_id ?? p.group_number ?? 0);
      if (gid === -1) return !collapsedGroups.has(-1);
      const lvl = Number(p.indent ?? p.child_level ?? p.sub_level ?? 0);
      if (lvl === 0) return true;
      return !collapsedGroups.has(gid);
    });
    if (sortCol < 0) return filtered;
    const colDef = PLAN_COLUMNS[sortCol];
    if (!colDef || !colDef.sortKey) return filtered;
    const key = colDef.sortKey;
    const dir = sortAsc ? 1 : -1;
    const sorted = [...filtered].sort((a, b) => {
      if (a._synthetic && !b._synthetic) return -1;
      if (!a._synthetic && b._synthetic) return 1;
      const va = (a as unknown as Record<string, unknown>)[key];
      const vb = (b as unknown as Record<string, unknown>)[key];
      if (colDef.numeric) {
        const na = Number(va ?? (key === "make_cost" ? -Infinity : 0)) || 0;
        const nb = Number(vb ?? (key === "make_cost" ? -Infinity : 0)) || 0;
        return (na - nb) * dir;
      }
      return String(va ?? "").localeCompare(String(vb ?? ""), "zh-CN") * dir;
    });
    return sorted;
  }, [plans, collapsedGroups, sortCol, sortAsc]);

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
    const isChild = Number(row.indent ?? row.child_level ?? 0) > 0;
    const simpleTargets = targets.map(toSimplePlan);
    const items: RhineMenuItem[] = [];

    // 1. 计划编辑
    if (isChild) {
      items.push({ key: "child-hint", label: "子项数量请在「智能调整」里改", disabled: true });
    } else {
      items.push({ key: "edit-plan", label: "编辑生产计划", onClick: () => setEditingPlan(row) });
    }
    items.push({ key: "bind-bp", label: "绑定库存蓝图...", onClick: () => setBlueprintTarget(row) });
    items.push({
      key: "add-note",
      label: "添加备注",
      onClick: () => {
        setNoteTarget(row);
        setNoteDraft(row.notes ?? "");
      },
    });
    items.push({ key: "sep-1", divider: true });

    // 2. 备料与状态
    const isReadyFlag = Boolean(row.materials_ready);
    items.push({
      key: "toggle-ready",
      label: isReadyFlag ? "取消勾选备料" : "勾选备料",
      onClick: () => void handleBatchMaterialsReady(targets, isReadyFlag ? 0 : 1),
    });
    if (st === "pending") {
      items.push({
        key: "start-plan",
        label: targets.length > 1 ? `项目启动 (${targets.length} 项)` : "项目启动",
        onClick: () => void handleStatusAction(targets, "start"),
      });
      if ((row.parallels ?? 1) > 1) {
        items.push({ key: "partial-start", label: "部分启动...", onClick: () => setPartialTarget(row) });
      }
    }
    if (isRunningStatus(st)) {
      items.push({
        key: "revert-plan",
        label: "撤销启动（返还材料）",
        onClick: () => void handleStatusAction(targets, "revert"),
      });
      items.push({
        key: "complete-now",
        label: targets.length > 1 ? `立即完成 (${targets.length} 项)` : "立即完成（不等倒计时）",
        onClick: () => setCompleteTargets(targets),
      });
    }
    if (isReadyStatus(st)) {
      items.push({
        key: "complete-ready",
        label: targets.length > 1 ? `批量下线 (${targets.length} 项)` : "下线",
        onClick: () => setCompleteTargets(targets),
      });
    }
    if (isDoneStatus(st)) {
      items.push({
        key: "reuse-plan",
        label: "设为待生产（复用）",
        onClick: () => void handleStatusAction(targets, "reset_for_reuse"),
      });
    }
    items.push({ key: "sep-2", divider: true });

    // 3. 智能调整（二级子菜单）
    items.push({
      key: "smart-adjust",
      label: "智能调整",
      children: [
        { key: "decompose", label: "母项调整（BOM 递归拆解）", onClick: () => setDecomposeTarget(toSimplePlan(row)) },
        { key: "child-parallel", label: "子项调整（并行配置）", onClick: () => setChildParallelTarget(row) },
        {
          key: "mass-parallel",
          label: targets.length > 1 ? `子项大规模产线并行 (${targets.length} 项)` : "子项大规模产线并行",
          onClick: () => setParallelTargets(simpleTargets),
        },
      ],
    });
    items.push({ key: "sep-3", divider: true });

    // 4. 查看与核算
    items.push({
      key: "cost-breakdown",
      label: "查看核算（成本拆解）",
      onClick: () => {
        if (isDesktopEnv()) {
          void openToolWindow(
            `cost-breakdown:${row.id}`,
            `/window/cost-breakdown?planId=${row.id}&name=${encodeURIComponent(row.product_name || "")}`,
            `核算 — ${row.product_name || "#" + row.id}`,
            1120,
            720,
            false
          );
        } else {
          setCostPlanId(row.id);
        }
      },
    });
    items.push({
      key: "plan-materials",
      label: "查看单计划物料缺口",
      onClick: () => {
        if (isDesktopEnv()) {
          const me = row.me_level ?? row.me ?? 0;
          const typeId = row.product_type_id ?? 0;
          const runs = row.runs ?? 1;
          void openToolWindow(
            `plan-materials:${typeId}:${runs}:${me}`,
            `/window/plan-materials?typeId=${typeId}&runs=${runs}&me=${me}&name=${encodeURIComponent(row.product_name || "")}`,
            "制造材料",
            560,
            400,
            false
          );
        } else {
          setMaterialsTarget(toSimplePlan(row));
        }
      },
    });
    items.push({
      key: "material-coverage",
      label: "物料覆盖分析",
      onClick: () => {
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
      },
    });
    items.push({
      key: "research-cost",
      label: "研究费用测算",
      onClick: () => {
        if (isDesktopEnv()) {
          const bpId = row.blueprint_type_id ?? row.product_type_id ?? 0;
          const bpName = row.bp_name || row.product_name || "";
          void openToolWindow(
            `research-cost:${bpId}`,
            `/window/research-cost?blueprintTypeId=${bpId}&blueprintName=${encodeURIComponent(bpName)}`,
            `研究分析 — ${bpName}`,
            680,
            560,
            false
          );
        } else {
          setResearchCostTarget(row);
        }
      },
    });
    if (row.category === "invention" || row.activity === "invention") {
      items.push({ key: "invention-outcome", label: "T2 发明结果结算", onClick: () => setInventionOutcomeTarget(toSimplePlan(row)) });
    }
    items.push({
      key: "copy-bp",
      label: "复制蓝图名称",
      onClick: () => {
        const name = String(row.bp_name ?? row.product_name ?? "");
        void copyToClipboard(name);
        pushToast("已复制蓝图名", name, "success");
      },
    });
    items.push({
      key: "ask-ai",
      label: "问 AI 优化此计划",
      onClick: () => {
        const planName = String(row.product_name ?? row.bp_name ?? `#${row.id}`);
        addAiContextPill({
          id: `plan:${row.id}`,
          label: `计划 #${row.id} ${planName}`,
          type: "plan",
          data: {
            plan_id: row.id,
            product_type_id: row.product_type_id,
            name: planName,
            activity: row.activity ?? row.category,
          },
        });
        askAi(
          `请调用 plan.simulate 分析生产计划 #${row.id}（${planName}，product_type_id=${row.product_type_id}）的利润、原料成本与排产优化空间，并输出 plan_update 提案。`
        );
      },
    });
    items.push({ key: "sep-4", divider: true });

    // 5. 删除
    items.push({
      key: "delete-plan",
      label: targets.length > 1 ? `删除产线 (${targets.length} 项，级联)` : "删除产线（级联）",
      danger: true,
      onClick: () => void handleDelete(targets),
    });
    return items;
  };

  const visibleColumns = useMemo(
    () => PLAN_COLUMNS.filter((c) => !hiddenCols.has(c.index)),
    [hiddenCols]
  );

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

  return (
    <div className="flex flex-col w-full h-full bg-[var(--bg-dark)] text-[var(--text-primary)] min-h-0">
      {/* 1. 页面标题栏 */}
      <div className="flex items-center justify-between px-3 h-10 shrink-0 gap-3 border-b border-[var(--border)]/50">
        <div className="flex items-center gap-3 min-w-0">
          <h1 className="text-[16px] font-bold text-[var(--text-bright)] shrink-0">工业制造</h1>
          <span className="text-[12px] text-[var(--text-secondary)] shrink-0 tabular-nums">
            {plans.length === totalPlans ? `共 ${totalPlans} 条计划` : `显示 ${plans.length} / ${totalPlans} 条`}
          </span>
        </div>
        <div className="flex items-center gap-2 text-[11px] text-[var(--text-secondary)] flex-wrap justify-end tabular-nums">
          <RhineBadge tone="yellow">运行中 {stats.running}</RhineBadge>
          <RhineBadge tone="neutral">待排 {stats.pending}</RhineBadge>
          <RhineBadge tone={stats.ready > 0 ? "green" : "neutral"}>待下线 {stats.ready}</RhineBadge>
          <RhineBadge tone="cyan">备料产线 {stats.prepared_lines}</RhineBadge>
          <span className="hidden lg:inline">
            待购 <b className="text-[var(--text-primary)]">{fmtIsk(stats.prep_buy_isk, 0)}</b> ·{" "}
            {fmtNum(stats.prep_buy_vol, 0)} m³
          </span>
        </div>
      </div>

      {/* 2. 顶部工具栏（可换行 Flow，对齐 QML IndustryPage.qml） */}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-3 py-2 shrink-0 text-[12px]">
        {/* 组 1：添加与研究 */}
        <div className="flex items-center gap-1.5 flex-wrap">
          <RhineButton
            size="compact"
            onClick={() =>
              void openToolWindow("manufacturable", "/window/manufacturable", "可制造物品浏览器", 1040, 680, true)
            }
          >
            从全物品添加
          </RhineButton>
          <span className="w-px h-4 bg-[var(--border)] mx-0.5" />
          <span className="text-[var(--text-secondary)]">蓝图</span>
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
              placeholder="粘贴蓝图名或剪贴板内容"
              className="w-56"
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
          <RhineButton size="compact" icon="plus" onClick={() => setAddOpen(true)}>
            详细新增
          </RhineButton>
          <RhineButton size="compact" icon="flask" onClick={() => setResearchOpen(true)}>
            研究/发明
          </RhineButton>
        </div>

        {/* 组 2：双行价格源工具条 */}
        <div className="flex items-center gap-1.5 flex-wrap">
          <span className="w-px h-4 bg-[var(--border)] mx-0.5" />
          <span className="text-[var(--text-secondary)]">材料</span>
          <select
            value={priceSettings.mat_hub}
            onChange={(e) => void updatePriceSetting({ mat_hub: e.target.value })}
            className="h-7 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[11px]"
          >
            {hubs.map((h) => (
              <option key={h} value={h}>
                {h}
              </option>
            ))}
          </select>
          <select
            value={priceSettings.mat_price_type}
            onChange={(e) => void updatePriceSetting({ mat_price_type: e.target.value as "sell" | "buy" })}
            className="h-7 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[11px]"
          >
            {priceTypes.map((pt) => (
              <option key={pt.value} value={pt.value}>
                {pt.label}
              </option>
            ))}
          </select>
          <input
            type="number"
            step="0.01"
            min="0.01"
            max="100"
            value={matMultDraft}
            onChange={(e) => setMatMultDraft(e.target.value)}
            onBlur={() => {
              const v = Number(matMultDraft);
              if (Number.isFinite(v) && v > 0 && Math.abs(v - priceSettings.mat_mult) > 0.0001) {
                void updatePriceSetting({ mat_mult: v });
              } else {
                setMatMultDraft(priceSettings.mat_mult.toFixed(2));
              }
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter") (e.currentTarget as HTMLInputElement).blur();
            }}
            className="w-14 h-7 px-1.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[11px] tabular-nums"
            title="材料价格系数"
          />

          <span className="w-px h-4 bg-[var(--border)] mx-0.5" />
          <span className="text-[var(--text-secondary)]">成品</span>
          <select
            value={priceSettings.prod_hub}
            onChange={(e) => void updatePriceSetting({ prod_hub: e.target.value })}
            className="h-7 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[11px]"
          >
            {hubs.map((h) => (
              <option key={h} value={h}>
                {h}
              </option>
            ))}
          </select>
          <select
            value={priceSettings.prod_price_type}
            onChange={(e) => void updatePriceSetting({ prod_price_type: e.target.value as "sell" | "buy" })}
            className="h-7 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[11px]"
          >
            {priceTypes.map((pt) => (
              <option key={pt.value} value={pt.value}>
                {pt.label}
              </option>
            ))}
          </select>
          <input
            type="number"
            step="0.01"
            min="0.01"
            max="100"
            value={prodMultDraft}
            onChange={(e) => setProdMultDraft(e.target.value)}
            onBlur={() => {
              const v = Number(prodMultDraft);
              if (Number.isFinite(v) && v > 0 && Math.abs(v - priceSettings.prod_mult) > 0.0001) {
                void updatePriceSetting({ prod_mult: v });
              } else {
                setProdMultDraft(priceSettings.prod_mult.toFixed(2));
              }
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter") (e.currentTarget as HTMLInputElement).blur();
            }}
            className="w-14 h-7 px-1.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[11px] tabular-nums"
            title="成品价格系数"
          />
        </div>

        {/* 组 3：视图切换 + 正交筛选 + 操作 */}
        <div className="flex items-center gap-1.5 flex-wrap">
          <span className="w-px h-4 bg-[var(--border)] mx-0.5" />
          <span className="text-[var(--text-secondary)]">视图:</span>
          <RhineButton size="compact" variant={view === "data" ? "primary" : "default"} onClick={() => setView("data")}>
            数据视图
          </RhineButton>
          <RhineButton size="compact" variant={view === "gantt" ? "primary" : "default"} onClick={() => setView("gantt")}>
            甘特图
          </RhineButton>
          <RhineButton
            size="compact"
            variant={view === "startable" ? "primary" : "default"}
            onClick={() => setView("startable")}
          >
            可开工
          </RhineButton>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="h-7 w-24 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[11px]"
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
            className="h-7 w-24 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[11px]"
          >
            {CATEGORY_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          <RhineButton
            size="compact"
            onClick={() => {
              if (startableItems.length === 0) loadStartable();
              setStartableFillOpen(true);
            }}
          >
            从库存填充
          </RhineButton>
          <RhineButton
            size="compact"
            onClick={() => {
              const picked = visibleRows.filter((r) => !r._synthetic && selectedIds.has(r.id));
              setParallelTargets((picked.length > 0 ? picked : plans.filter((r) => !r._synthetic)).map(toSimplePlan));
            }}
          >
            批量并行
          </RhineButton>
          <RhineButton size="compact" icon="arrows-clockwise" disabled={refreshing} onClick={() => void handleRefreshPrices()}>
            {refreshing ? "刷新中..." : "刷新"}
          </RhineButton>
        </div>
      </div>

      {/* 3. 主工作区 */}
      <div className="flex-1 min-h-0 mx-2 mb-1.5 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] flex flex-col overflow-hidden">
        {view === "data" ? (
          <div className="flex-1 min-h-0 overflow-auto relative">
            <table className="w-full border-collapse table-fixed text-[12px]" style={{ minWidth: 1320 }}>
              <thead className="sticky top-0 z-10 bg-[var(--bg-surface)] shadow-[0_1px_0_var(--border)]">
                <tr>
                  {visibleColumns.map((col) => {
                    const width = colWidths[col.index] ?? col.defaultWidth;
                    const isSorted = sortCol === col.index;
                    return (
                      <th
                        key={col.index}
                        style={{
                          width: col.stretch ? undefined : width,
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
                          <span className="truncate">{col.title}</span>
                          {isSorted && (
                            <span className="text-[var(--primary)] text-[9px] shrink-0">{sortAsc ? "▲" : "▼"}</span>
                          )}
                        </div>
                        {!col.stretch && (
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
                    const isCollapsed = gid !== 0 && collapsedGroups.has(gid);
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
                          if (indent > 0) {
                            pushToast("子项提示", "子项数量请在右键「智能调整」里修改", "info");
                            return;
                          }
                          setEditingPlan(p);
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
                            case 3: { // 产品（含折叠与缩进）
                              const displayName = p.product_name || `ID:${p.product_type_id ?? ""}`;
                              cellTitle = displayName;
                              content = (
                                <div
                                  className="flex items-center gap-1 min-w-0"
                                  style={{ paddingLeft: indent * 14 }}
                                >
                                  {isSelected && (
                                    <span className="w-0.5 h-5 bg-[var(--primary)] -ml-1.5 mr-1 shrink-0" />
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
                                  ) : null}
                                  <span className={`truncate ${isSyn ? "font-semibold text-[var(--accent-cyan)]" : ""}`}>
                                    {displayName}
                                  </span>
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
                                content = <span className={`truncate block ${tone}`}>{stInfo.text}</span>;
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
                            case 9: // 流程
                              content = isSyn ? "" : `${p.parallels ?? 1}X${p.runs ?? 0}`;
                              break;
                            case 10: // 蓝图（点击绑定）
                              if (!isSyn) {
                                cellTitle = bpInfo.tip;
                                content = (
                                  <button
                                    type="button"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      setBlueprintTarget(p);
                                    }}
                                    className={`block w-full text-left truncate hover:underline cursor-pointer ${
                                      bpInfo.text.includes("差")
                                        ? "text-[var(--accent-red)]"
                                        : bpInfo.text.includes("✔")
                                        ? "text-[var(--accent-green)]"
                                        : "text-[var(--text-primary)]"
                                    }`}
                                  >
                                    {bpInfo.text}
                                  </button>
                                );
                              }
                              break;
                            case 11: { // 时长（运行中动态倒计时）
                              if (isSyn) break;
                              if (isRunningStatus(st)) {
                                if (p.remaining_sec !== null && p.remaining_sec !== undefined) {
                                  const liveRem = Number(p.remaining_sec) - tickOffset;
                                  content =
                                    liveRem <= 0 ? (
                                      <span className="text-[var(--accent-red)] font-medium">已超时</span>
                                    ) : (
                                      <span className="text-[var(--accent-cyan)] tabular-nums">
                                        剩余 {fmtDhms(liveRem)}
                                      </span>
                                    );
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
                            case 15: // 成本
                              content = isSyn ? "" : Number(p.material_cost ?? 0).toLocaleString("zh-CN", { maximumFractionDigits: 0 });
                              break;
                            case 16: // 自制成本/件
                              content =
                                isSyn
                                  ? ""
                                  : p.make_cost === null || p.make_cost === undefined
                                  ? "—"
                                  : Number(p.make_cost).toLocaleString("zh-CN", {
                                      minimumFractionDigits: 2,
                                      maximumFractionDigits: 2,
                                    });
                              break;
                            case 17: { // 利润
                              if (isSyn) break;
                              const pv = Number(p.profit ?? 0);
                              content = (
                                <span className={pv > 0 ? "text-[var(--accent-green)]" : pv < 0 ? "text-[var(--accent-red)]" : ""}>
                                  {pv.toLocaleString("zh-CN", { maximumFractionDigits: 0 })}
                                </span>
                              );
                              break;
                            }
                            case 18: { // 市场利润率%
                              if (isSyn) break;
                              const mv = Number(p.market_margin ?? p.margin ?? 0);
                              content = (
                                <span className={mv > 0 ? "text-[var(--accent-green)]" : mv < 0 ? "text-[var(--accent-red)]" : ""}>
                                  {mv.toFixed(1)}%
                                </span>
                              );
                              break;
                            }
                            case 19: { // 个人利润率%
                              if (isSyn) break;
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

      {/* 4. 状态栏（甘特图模式下隐藏） */}
      {view !== "gantt" && (
        <div className="flex items-center justify-between px-3 h-8 shrink-0 text-[12px] text-[var(--text-secondary)] gap-3">
          <div className="flex items-center gap-3 min-w-0 truncate tabular-nums">
            <span className="truncate">
              总计 {stats.total} · 运行中 {stats.running} · 待生产 {stats.pending} · 待下线 {stats.ready} · 备料产线{" "}
              {stats.prepared_lines}
            </span>
            {readyPlans.length > 0 && (
              <RhineButton size="compact" variant="primary" onClick={() => setCompleteTargets(readyPlans)}>
                全部下线 ({readyPlans.length})
              </RhineButton>
            )}
          </div>
          <div className="flex items-center gap-3 shrink-0 tabular-nums">
            <span>
              备料待购：{fmtIsk(stats.prep_buy_isk, 0)} ISK · {fmtNum(stats.prep_buy_vol, 0)} m³
            </span>
            <RhineButton size="compact" onClick={() => void handleSavePrices()}>
              保存价格
            </RhineButton>
          </div>
        </div>
      )}

      {/* 5. 底部功能按钮栏（甘特图模式下隐藏） */}
      {view !== "gantt" && (
        <div className="flex items-center gap-2 px-3 py-1.5 border-t border-[var(--border)]/60 bg-[var(--bg-dark)] shrink-0 flex-wrap">
          <RhineButton
            size="compact"
            icon="play"
            onClick={() =>
              void openToolWindow("launcher", "/window/launcher", "产线启动小助手 (置顶)", 680, 760, true)
            }
          >
            产线启动小助手
          </RhineButton>
          <RhineButton
            size="compact"
            icon="clipboard-text"
            onClick={() =>
              void openToolWindow("procurement", "/window/procurement", "采购小助手 (置顶)", 720, 820, true)
            }
          >
            采购小助手
          </RhineButton>
          <RhineButton
            size="compact"
            onClick={() => {
              if (isDesktopEnv()) {
                void openToolWindow("summary-blueprints", "/window/summary/blueprints", "所需蓝图清单", 900, 520, false);
              } else {
                setSummaryKind("blueprints");
              }
            }}
          >
            所需蓝图表
          </RhineButton>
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
          >
            人物占用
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
        onOpenChange={(o) => !o && setNoteTarget(null)}
        title={noteTarget ? `编辑备注 · #${noteTarget.id}` : "编辑备注"}
        width={420}
      >
        <div className="space-y-3">
          <div className="text-[12px] text-[var(--text-secondary)]">
            {noteTarget?.product_name ?? noteTarget?.bp_name ?? ""}
          </div>
          <RhineInput
            label="备注内容"
            value={noteDraft}
            onChange={(e) => setNoteDraft(e.target.value)}
            placeholder="输入计划备注..."
            onKeyDown={(e) => {
              if (e.key === "Enter" && noteTarget) {
                void handlePatchPlan(noteTarget.id, { notes: noteDraft }, "备注已保存");
                setNoteTarget(null);
              }
            }}
          />
          <div className="flex justify-end gap-2">
            <RhineButton size="compact" onClick={() => setNoteTarget(null)}>
              取消
            </RhineButton>
            <RhineButton
              size="compact"
              variant="primary"
              onClick={() => {
                if (noteTarget) {
                  void handlePatchPlan(noteTarget.id, { notes: noteDraft }, "备注已保存");
                }
                setNoteTarget(null);
              }}
            >
              保存
            </RhineButton>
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
        onOpenChange={(o) => !o && setEditingPlan(null)}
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
      />
      <ChildParallelDialog
        open={childParallelTarget !== null}
        planId={childParallelTarget?.id ?? null}
        planName={childParallelTarget?.product_name ?? childParallelTarget?.bp_name}
        onOpenChange={(o) => !o && setChildParallelTarget(null)}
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
        onOpenChange={setResearchOpen}
        onCreated={() => {
          pushToast("已加入计划", "研究/拷贝/发明计划已创建", "success");
          loadPlans();
        }}
        onError={(m) => pushToast("创建计划失败", m, "error")}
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
        open={decomposeTarget !== null}
        plan={decomposeTarget}
        onOpenChange={(o) => !o && setDecomposeTarget(null)}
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
