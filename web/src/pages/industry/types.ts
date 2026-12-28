/** 工业制造页与单计划工作台的共享领域类型与 Props 契约。 */

import type { IndustryPlanRow } from "../../components/dialogs/IndustryDialogs";
import type { StartableCandidate } from "../../components/dialogs/ExtendedDialogs";

export type ToastLevel = "info" | "success" | "warning" | "error";
export type ToastFn = (title: string, message: string, level?: ToastLevel) => void;

/** 扩展行业计划行：补齐 /api/industry/plans 返回的 20 列与树形/研究派生字段。 */
export interface ExtendedPlanRow extends IndustryPlanRow {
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

export interface PlanStats {
  total: number;
  running: number;
  pending: number;
  ready: number;
  prepared_lines: number;
  prep_buy_isk: number;
  prep_buy_vol: number;
}

export interface PlansResponse {
  items?: ExtendedPlanRow[];
  total?: number;
  shown?: number;
  stats?: PlanStats;
}

export interface PriceSettings {
  mat_hub: string;
  mat_price_type: "sell" | "buy" | "tiered";
  mat_mult: number;
  prod_hub: string;
  prod_price_type: "sell" | "buy";
  prod_mult: number;
  hubs?: string[];
  price_types?: { value: string; label: string }[];
}

export interface GanttRow {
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

export interface GanttResponse {
  rows: GanttRow[];
  axis_start_ms: number;
  total_hours: number;
  max_hours: number;
}

export interface StartableItem extends StartableCandidate {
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

export interface StartableResponse {
  hangar_id: number | null;
  solar_system_id: number | null;
  items: StartableItem[];
  count: number;
}

export interface HangarOption {
  id: number;
  name: string;
}

export interface SuggestHit {
  type_id: number;
  zh_name: string;
  en_name: string;
}

/** 20 列元数据：严格对齐 ui_qml/models/industry_models.py::_HEADERS 顺序。 */
export interface PlanColumnDef {
  index: number;
  title: string;
  defaultWidth: number;
  minWidth: number;
  align: "left" | "center" | "right";
  stretch?: boolean;
  sortable: boolean;
  numeric?: boolean;
  sortKey?: string;
  group?: "core" | "wide" | "detail";
}

export type TableMode = "auto" | "compact" | "full";
export type IndustryView = "data" | "gantt" | "startable" | "manufacturable";
export type PriceMode = "tiered" | "sell" | "buy";
export type BpReuseStrategy = "slot_saver" | "speed" | "clear_scraps";

export interface StrategyDraft {
  mat_hub: string;
  mat_price_type: "sell" | "buy" | "tiered";
  mat_mult: string;
  prod_hub: string;
  prod_price_type: "sell" | "buy";
  prod_mult: string;
  buy_order_broker_pct: string;
  min_buy_net_save_pct: string;
  min_buy_net_save_m: string;
  min_make_save_pct: string;
  min_make_save_m: string;
  target_child_hours: string;
  bp_reuse_strategy: BpReuseStrategy;
}

export interface ResearchPrefill {
  mode?: "research_material" | "research_time" | "copying" | "invention";
  typeId?: number | null;
  name?: string;
  runs?: number;
  parallels?: number;
}

export interface EditingCell {
  planId: number;
  col: number;
  value: string;
}

export interface RowMenuState {
  x: number;
  y: number;
  row: ExtendedPlanRow;
  targets: ExtendedPlanRow[];
}

export interface HeaderMenuState {
  x: number;
  y: number;
}

export interface BpAuditSummary {
  short_count: number;
  auto_fixable_count: number;
}

export interface SlotSummary {
  total: number;
  running: number;
  planned: number;
  overloaded: number;
}

export interface ChildCounts {
  byGroup: Record<number, number>;
  shared: number;
}

export interface BlueprintCellInfo {
  text: string;
  tip: string;
  boundCount: number;
  needCount: number;
  shortBy: number;
}

export interface StatusDisplay {
  text: string;
  tip: string;
  isShort: boolean;
  isWaiting: boolean;
}

export interface TablePrefs {
  widths: Record<number, number>;
  hidden: number[];
}

export interface IndustryPlanTarget {
  row: ExtendedPlanRow;
  targets: ExtendedPlanRow[];
}

export interface WorkbenchPlanSummary {
  id: number;
  product_type_id?: number;
  product_name?: string;
  bp_name?: string;
  blueprint_type_id?: number;
  status?: string;
  activity?: string;
  category?: string;
  runs?: number;
  parallels?: number;
  me_level?: number;
  me?: number;
  te_level?: number;
  te?: number;
  char_name?: string;
  facility?: string;
  notes?: string;
  indent?: number;
  child_level?: number;
  sub_level?: number;
}

export interface DecisionNode {
  type_id: number;
  child_plan_id?: number | null;
  child_status?: string | null;
  child_remaining_sec?: number | null;
  child_parallels?: number | null;
  child_runs?: number | null;
  child_calculated_time?: number | null;
  child_bound_count?: number | null;
  child_need_count?: number | null;
  child_bound_runs?: number | null;
  child_total_runs_needed?: number | null;
  child_missing_runs?: number | null;
  child_bp_ready?: boolean | null;
  is_shared?: boolean;
  shared_mother_count?: number;
  name: string;
  group_name: string;
  qty: number;
  depth: number;
  is_root: boolean;
  makeable: boolean;
  has_blueprint: boolean;
  bp_me: number;
  bp_te: number;
  bp_runs_avail: number | null;
  runs_needed: number;
  order_type: "buy" | "sell";
  default_order_type: "buy" | "sell";
  is_override: boolean;
  fallback: boolean;
  auto_promoted_sell?: boolean;
  liquidity_reason?: string;
  sell_volume?: number;
  daily_volume?: number;
  sell_short?: boolean;
  tier_label: string;
  buy_price: number;
  sell_price: number;
  unit_price: number;
  outsource_total: number;
  node_job_fee: number;
  make_total_optimal: number | null;
  make_total_current: number | null;
  make_savings: number | null;
  make_savings_pct?: number | null;
  marginal_savings?: boolean;
  recommended_mode: "make" | "buy";
  current_mode: "make" | "buy";
  children: DecisionNode[];
}

export interface ScenarioMetrics {
  total_cost: number;
  profit: number;
  margin_pct: number;
  savings_vs_outsource?: number;
}

export interface LeafMaterial {
  type_id: number;
  name: string;
  group_name: string;
  volume: number;
  needed: number;
  in_stock: number;
  to_buy: number;
  unit_price: number;
  buy_price: number;
  sell_price: number;
  order_type: "buy" | "sell";
  default_order_type: "buy" | "sell";
  is_override: boolean;
  auto_promoted_sell?: boolean;
  liquidity_reason?: string;
  sell_volume?: number;
  daily_volume?: number;
  sell_short?: boolean;
  tier_label: string;
  total: number;
}

export interface MissingBlueprint {
  type_id: number;
  name: string;
  blueprint_type_id: number | null;
  runs_needed: number;
}

export interface DecisionTreeResponse {
  plan_id: number;
  root_bound_count?: number;
  root_need_count?: number;
  root_bound_runs?: number;
  root_total_runs_needed?: number;
  root_missing_runs?: number;
  root_bp_ready?: boolean;
  root_calculated_time?: number;
  is_manual_decision?: boolean;
  product_type_id: number;
  product_name: string;
  price_mode: "tiered" | "buy" | "sell";
  min_save_pct?: number;
  mat_hub: string;
  revenue: number;
  market_fee: number;
  tree: DecisionNode;
  scenarios: {
    all_outsource: ScenarioMetrics;
    current_plan: ScenarioMetrics;
    optimal_plan: ScenarioMetrics;
  };
  all_makeable_ids: number[];
  existing_make_ids: number[];
  shared_make_ids?: number[];
  recommended_make_ids: number[];
  leaf_materials: {
    all: LeafMaterial[];
    buy_orders: LeafMaterial[];
    sell_orders: LeafMaterial[];
    buy_total: number;
    sell_total: number;
  };
  missing_blueprints: MissingBlueprint[];
}

export interface ExpandedInline {
  planId: number;
  kind: "schedule" | "bp";
}

export interface PlanWorkbenchDrawerProps {
  plan: WorkbenchPlanSummary | null;
  matPriceType: "tiered" | "sell" | "buy";
  onChangeMatPriceType: (mode: "tiered" | "sell" | "buy") => void;
  onClose: () => void;
  onRefreshPlans: () => void;
  onPatchPlan: (planId: number, patch: Record<string, unknown>) => Promise<void>;
  onStartPlan: (planId: number) => Promise<void>;
  onRevertPlan: (planId: number) => Promise<void>;
  onCompletePlan: (planId: number) => void;
  onOpenBlueprintPicker?: (planId: number) => void;
  onOpenCostWindow: (planId: number, productName: string) => void;
  onOpenResearchWindow: (bpId: number, bpName: string) => void;
  autoExpandBpSeq?: number;
  onCreatePrereq?: (req: {
    mode: "copying" | "invention";
    typeId: number;
    name: string;
    runs: number;
    parallels: number;
  }) => void;
}
