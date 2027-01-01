/**
 * LauncherWindow 与 ProcurementWindow 共用的数据类型与推送签名。
 */

import type { IndustryPlanRow } from "../../../components/dialogs/IndustryDialogs";
import type { ToastItem } from "../../../stores/useShellStore";

export interface OccupancyLine {
  line: string;
  label: string;
  active: number;
  max: number;
  cap: number;
  color?: string;
}

export interface OccupancyRow {
  name: string;
  statusText: string;
  statusToken: string;
  lines: OccupancyLine[];
  slotTotal?: number;
}

export interface LauncherExecutorOption {
  label: string;
  value: string;
}

export interface LauncherPlanRow extends IndustryPlanRow {
  icon_type_id?: number;
  group_id?: number;
  group_number?: number;
  child_level?: number;
  sub_level?: number;
  indent?: number;
  _pending_children?: number;
  action_kind?: "toggle" | "complete" | "start" | "blocked" | "none";
  action_text?: string;
  action_tip?: string;
  can_force_start?: boolean;
  bp_short?: string | null;
  blueprint_ready?: boolean;
  block_code?: string | null;
  block_reason?: string | null;
  duration_text?: string;
  duration_tip?: string;
  mat_hangar_id_effective?: number | null;
  executor_options?: LauncherExecutorOption[];
  line_type?: string;
  line_label?: string;
  planned_total_runs?: number;
  esi_bound_runs?: number;
  esi_bound_lines?: number;
  esi_unmatched_runs?: number;
  esi_unmatched_lines?: number;
  esi_unmatched_job_ids?: number[];
}

export interface LauncherPayload {
  occupancy?: {
    summary?: string;
    slot_total?: number;
    rows?: OccupancyRow[];
  };
  default_mat_hangar_id?: number | null;
  plans?: LauncherPlanRow[];
  total?: number;
  shown?: number;
}

export interface LauncherContextMenu {
  x: number;
  y: number;
  plan: LauncherPlanRow;
}

export interface ProcurementRow {
  type_id?: number;
  name?: string;
  zh_name?: string;
  en_name?: string;
  type_name?: string;
  need?: number;
  owned?: number;
  needed?: number;
  in_stock?: number;
  to_buy?: number;
  price?: number;
  buy_price?: number;
  sell_price?: number;
  order_type?: "buy" | "sell";
  default_order_type?: "buy" | "sell";
  is_override?: boolean;
  auto_promoted_sell?: boolean;
  liquidity_reason?: string;
  sell_volume?: number;
  sell_short?: boolean;
  tier_label?: string;
  spread?: number | null;
  make_cost?: number | null;
  total?: number;
  volume?: number;
}

export interface MissingBlueprintRow {
  type_id?: number;
  blueprint_type_id?: number;
  blueprint_name?: string;
  product_name?: string;
  name?: string;
  need?: number;
  owned?: number;
  missing?: number;
}

export interface ProcurementPayload {
  title?: string;
  summary?: string;
  complete_all_text?: string;
  need_buy?: ProcurementRow[];
  buy_order_items?: ProcurementRow[];
  sell_order_items?: ProcurementRow[];
  buy_clipboard_text?: string;
  sell_clipboard_text?: string;
  missing_blueprints?: MissingBlueprintRow[];
  in_stock?: ProcurementRow[];
  clipboard_text?: string;
  total_buy_qty?: number;
  default_mat_hangar_id?: number | null;
  ready_plan_ids?: number[];
}

export interface HangarOption {
  id: number;
  name: string;
}

export interface WalletImportResult {
  ok: boolean;
  hangar_id: number;
  added: number;
  unmatched_count: number;
  sales_skipped: number;
  unparsed_lines: number;
  total_cost: number;
  items?: {
    time?: string;
    type_id: number | null;
    name: string;
    qty: number;
    unit_price: number;
    total_price: number;
    status: string;
  }[];
  changes?: unknown[];
}

export type PushToast = (title: string, message: string, level?: ToastItem["level"]) => void;
