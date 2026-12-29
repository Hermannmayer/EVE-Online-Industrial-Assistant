/** 关注列表面板的数据结构、对话框状态与回调类型定义。 */

export interface HubOption {
  name: string;
  region_id: number;
}

export interface WatchItem {
  id: number;
  type_id: number;
  name: string;
  icon_url?: string;
  region: string;
  region_id: number;
  note: string;
  price_threshold_buy: number | null;
  price_threshold_sell: number | null;
  buy_trigger_mode?: "sell" | "buy";
  added_price: number | null;
  added_chg_pct: number | null;
  last_buy_price: number | null;
  last_sell_price: number | null;
  buy_dist_pct: number | null;
  sell_dist_pct: number | null;
  alert_triggered: boolean;
  alert_side: "buy" | "sell" | "both" | null;
}

export interface AlertPayload {
  count: number;
  threshold_count: number;
  alerts: Array<Record<string, unknown>>;
  summary: string;
}

export interface SuggestItem {
  type_id: number;
  zh_name?: string;
  en_name?: string;
  name?: string;
  text?: string;
}

export interface ComparisonRow {
  period: string;
  label: string;
  caliber: string;
  price: number | null;
  delta: number | null;
  pct: number | null;
}

export interface RefLine {
  value: number;
  label: string;
  color?: string;
  kind?: string;
}

export interface CandleRow {
  date: string;
  open: number;
  close: number;
  low: number;
  high: number;
  average: number;
  volume: number;
  ma5: number | null;
  ma10: number | null;
  ma20: number | null;
}

export interface BomRow {
  type_id: number;
  name: string;
  level: number;
  indent: number;
  qty: number;
  price: number | null;
  price_30d_ago: number | null;
  chg_30d_pct: number | null;
  caliber?: string;
}

export interface BomSeriesItem {
  type_id: number;
  label: string;
  color: string;
  points: Array<{ date: string; raw_price: number; value: number }>;
}

export interface WatchDetailPayload {
  item: WatchItem;
  note: string;
  source: string;
  latest_buy_price: number | null;
  latest_sell_price: number | null;
  comparisons: ComparisonRow[];
  ref_lines: RefLine[];
  candles: CandleRow[];
  bom_rows: BomRow[];
  bom_series: BomSeriesItem[];
  bom_hint: string;
}

export interface PickedItem {
  type_id: number;
  name: string;
}

export interface ThresholdDialogState {
  open: boolean;
  item: WatchItem | null;
  kind: "buy" | "sell";
  buyTriggerMode: "sell" | "buy";
  value: string;
  saving: boolean;
  error: string;
}

export interface ContextMenuState {
  x: number;
  y: number;
  item: WatchItem;
}

export type FullscreenChart = "kline" | "bom";

export type PushToast = (title: string, message: string, level?: "info" | "success" | "warning" | "error") => void;

export type DispatchAi = (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => void;
