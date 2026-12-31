/**
 * 商贸工具窗口共享数据类型：贸易购物车行/分组与可制造物品查询响应。
 */

export type CartTab = "hauling_buy" | "hauling_order" | "station_buy" | "station_sell";
export type CopyLang = "EN" | "ZH";

export interface LiquidationItem {
  order_id: number;
  type_id: number;
  name: string;
  en_name: string;
  icon_url: string;
  my_price: number;
  volume_remain: number;
  age_days: number;
  best_buy: number;
  best_sell: number;
  cost_basis: number;
  breakeven_price: number;
  match_sell_price: number;
  match_sell_net_pnl: number;
  dump_buy_price: number;
  dump_buy_net_pnl: number;
  flags: string[];
}

export interface LiquidationResp {
  character_name: string;
  needs_reauth: boolean;
  source: string;
  kpi: {
    period_days: number;
    realized_net_profit: number;
    avg_roi_pct: number;
    relist_fee_to_gross_pct: number;
    over_competitive_warning: boolean;
  };
  items: LiquidationItem[];
}

export interface CartRow {
  group_index: number;
  row_index: number;
  type_id: number;
  icon_url?: string;
  name: string;
  en_name: string;
  from_hub: string;
  from_mode: string;
  to_hub: string;
  to_mode: string;
  price_a: number;
  price_b: number;
  spread: number;
  spread_text?: string;
  volume: number;
  qty: number;
  amount?: number;
  amount_text?: string;
  purchased: boolean;
  checked?: boolean;
  list_type?: "procurement" | "buy_order" | "sell_order";
  target_price?: number;
  cost_basis?: number;
  breakeven_price?: number;
  jumps?: number;
  net_profit?: number;
}

export interface CartGroup {
  key: string;
  label: string;
  summary: string;
  rows: CartRow[];
}

export interface CartSummary {
  count: number;
  amount: number;
  volume: number;
  profit: number;
  total_jumps?: number;
  total_isk_per_jump?: number;
  total_net_profit?: number;
  cargo_used_m3?: number;
  collateral_total_isk?: number;
}

export interface MfgTreeNode {
  id: number;
  parent?: number | null;
  p?: number | null;
  name?: string;
  n?: string;
  depth: number;
  hasChildren?: boolean;
  counts?: Record<string, number>;
}

export interface MfgCategoryOption {
  key: string;
  label?: string;
  labelKey?: string;
}

export interface MfgFilterOption {
  key: string;
  label?: string;
  labelKey?: string;
}

export interface MfgRow {
  type_id: number;
  icon_url: string;
  zh_name: string;
  en_name: string;
  buy_price: number | null;
  sell_price: number | null;
  cost_per_unit: number | null;
  revenue_per_unit: number | null;
  profit_per_unit: number | null;
  profit_per_run: number;
  runs_per_day: number;
  daily_order_count: number | null;
  daily_volume: number | null;
  status: string;
  status_text: string;
  margin_pct: number | null;
  isk_per_hour: number | null;
  daily_profit?: number | null;
  score: number | null;
  breakdown?: Record<string, number>;
  blueprint_name?: string;
}

export interface MfgResp {
  hub: string;
  items: MfgRow[];
  count: number;
  total_matched: number;
  has_any_prices: boolean;
  history_missing: boolean;
  history_stale: boolean;
  cached?: boolean;
  categories?: MfgCategoryOption[];
  stock_filters?: MfgFilterOption[];
  sales_filters?: { key: string; label: string; threshold?: number }[];
}

export interface MaterialRow {
  type_id: number;
  name: string;
  quantity: number;
  sell_price: number;
  buy_price: number;
  sell_total: number;
  buy_total: number;
}

export interface MfgAdviceTarget {
  typeId: number;
  name: string;
}

export interface MfgMaterialsTarget {
  row: MfgRow;
  loading: boolean;
  mats: MaterialRow[];
}

export type MfgPlanMode = "runs" | "duration";
export type MfgDurationRounding = "floor" | "ceil";

export interface MfgAddPlanTarget {
  row: MfgRow;
  runs: number;
  parallels: number;
  me: number;
  te: number;
  planMode?: MfgPlanMode;
  targetHours?: number;
  rounding?: MfgDurationRounding;
  queryBpTe?: number;
}

export interface MfgBatchAddPlanTarget {
  rows: MfgRow[];
  runs: number;
  parallels: number;
  me: number;
  te: number;
  planMode?: MfgPlanMode;
  targetHours?: number;
  rounding?: MfgDurationRounding;
  queryBpTe?: number;
}

export interface MfgTreeRow {
  id: number;
  name: string;
  depth: number;
  hasChildren: boolean;
  expanded: boolean;
  empty: boolean;
  count: number;
}
