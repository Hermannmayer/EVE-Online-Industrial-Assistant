/** 查询页共享的数据契约与组件 props 类型。 */

export interface SuggestItem {
  type_id: number;
  zh_name: string;
  en_name: string;
  name?: string;
  text?: string;
  query?: string;
  volume?: number;
  icon_url?: string;
}

export interface HubPriceRow {
  region_id: number;
  region_name: string;
  hub: string;
  empire: string;
  empire_token: string;
  sell_price: number;
  buy_price: number;
  avg_price: number;
  buy_volume: number;
  sell_volume: number;
  fetch_time: string;
  buy_pos: number;
  sell_pos: number;
  best_buy: boolean;
  best_sell: boolean;
}

export interface HistoryRow {
  date: string;
  average: number;
  highest: number;
  lowest: number;
  volume: number;
}

export interface ItemDetailResp {
  item: {
    type_id: number;
    zh_name?: string;
    en_name?: string;
    volume?: number;
    zh_group_name?: string;
    zh_category_name?: string;
    icon_url?: string;
  };
  region: string;
  hub_prices: HubPriceRow[];
  hub_summary?: string;
  history: HistoryRow[];
  price_snapshot: Record<string, number | null>;
}

export interface LiveOrderRow {
  rank: number;
  order_id: number;
  price: number;
  volume_remain: number;
  volume_total: number;
  location_id: number;
  location_name: string;
  issued: string;
  duration: number;
}

export interface LiveOrdersResp {
  ok: boolean;
  type_id: number;
  region: string;
  source: string;
  cached: boolean;
  status: string;
  error: string;
  fetched_at: string;
  best_buy: number;
  best_sell: number;
  buy_orders: LiveOrderRow[];
  sell_orders: LiveOrderRow[];
}

export interface RefineOutputRow {
  type_id: number;
  name: string;
  qty: number;
  price: number;
  total: number;
  icon_url?: string;
}

export interface RefineResp {
  type_id: number;
  region: string;
  char_name: string;
  char_names: string[];
  qty: number;
  facility: boolean;
  refinable: boolean;
  yield_rate: number;
  yield_pct: number;
  input_value: number;
  total_output_value: number;
  total_profit: number;
  margin_pct: number;
  ore_is_ore: boolean;
  ore_skill_name: string;
  ore_skill_level: number;
  ore_note: string;
  outputs: RefineOutputRow[];
  summary: string;
}

export interface FlatMaterialRow {
  type_id: number;
  name: string;
  total_qty: number;
  buy_price: number;
  sell_price: number;
  buy_total: number;
  sell_total: number;
  icon_url?: string;
}

export interface MaterialsResp {
  type_id: number;
  region: string;
  qty: number;
  bp_me: number;
  has_recipe: boolean;
  materials: FlatMaterialRow[];
  sell_total: number;
  buy_total: number;
  summary: string;
}

export interface LineSlot {
  index: number;
  state: "ready" | "active" | "free" | "overflow" | "unusable";
}

export interface OccupancyLine {
  key: string;
  line: string;
  label: string;
  color_token: string;
  active: number;
  max: number;
  cap: number;
  readyN: number;
  readyText: string;
  freeN: number;
  detailText: string;
  slots: LineSlot[];
}

export interface OccupancyCharBlock {
  name: string;
  statusText: string;
  statusToken: string;
  slotTotal: number;
  lines: OccupancyLine[];
}

export interface AssetSummaryRow {
  key: string;
  label: string;
  color_token: string;
  latest: number | null;
  value_text: string;
  base: number | null;
  delta: number | null;
  delta_pct: number | null;
  delta_text: string;
  delta_pos: boolean;
}

export interface AssetSeriesMeta {
  key: string;
  label: string;
  color_token: string;
}

export interface OpenOrderRow {
  order_id: number;
  type_id: number;
  name: string;
  is_buy: boolean;
  price: number;
  volume_remain: number;
  volume_total: number;
  location_name: string;
  region_id?: number;
  region_name?: string;
  char_name: string;
  icon_url?: string;
  position_status: "first" | "tied_first" | "not_first" | "unknown";
  position_text: string;
  position_detail: string;
  position_token: string;
  market_best_price: number | null;
  market_time: string;
  is_not_first: boolean;
}

export interface DashboardResp {
  range_key: string;
  include_corp_wallet: boolean;
  corp_wallet_setting: boolean;
  wallet_balance: number;
  wallet_personal_balance?: number | null;
  wallet_corp_balance?: number | null;
  parquet_ready: boolean;
  asset_history: Record<string, unknown>[];
  asset_baseline_date: string;
  asset_series_meta: AssetSeriesMeta[];
  asset_summary: AssetSummaryRow[];
  occupancy: {
    summary: string;
    slot_total: number;
    rows: OccupancyCharBlock[];
    by_char: OccupancyCharBlock[];
  };
  buy_orders: OpenOrderRow[];
  sell_orders: OpenOrderRow[];
  open_order_summary: {
    total_count: number;
    buy_count: number;
    sell_count: number;
    total_value: number;
    last_import_at: string;
    esi_orders_synced_at: string;
    text: string;
  };
}

export interface MarketTreeNode {
  id: number;
  name: string;
  depth: number;
  parent: number | null;
  hasChildren?: boolean;
  has_children?: boolean;
}

export interface CategoryOption {
  key: string;
  label: string;
}

export interface AllItemRow {
  type_id: number;
  icon_url: string;
  market_group_id: number | null;
  zh_name: string;
  en_name: string;
  buy_price: number;
  sell_price: number;
  avg_price: number;
  buy_volume: number;
  sell_volume: number;
  spread_pct?: number | null;
  daily_isk?: number | null;
  volume: number;
  group_name: string;
  category: string;
  category_name: string;
}

export type DashboardRangeKey = "7d" | "month" | "year" | "all";

export interface AllItemsBrowserProps {
  standalone?: boolean;
  region?: string;
  onRegionChange?: (region: string) => void;
  onSelectItem?: (item: SuggestItem) => void;
  onStatusChange?: (text: string) => void;
}
