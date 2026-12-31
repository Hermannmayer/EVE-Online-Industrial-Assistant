/** 估价页共享的数据契约类型。 */

export interface EstimateRow {
  row_index: number;
  matched: boolean;
  selected: boolean;
  type_id: number | null;
  name: string;
  raw_name: string;
  en_name: string;
  qty: number;
  unit_volume: number;
  volume: number;
  portion_size: number;
  refine_batches: number;
  sell_price: number;
  buy_price: number;
  unit_price: number;
  sell_unit: number;
  buy_unit: number;
  avg_unit: number;
  sell_total: number;
  buy_total: number;
  avg_total: number;
  custom_price: number | null;
  custom_total: number | null;
  refine_value: number | null;
  refine_yield: number | null;
  is_ore: boolean;
  ore_skill_name: string;
  me: number;
  te: number;
  merged_count?: number;
  is_blueprint?: boolean;
  is_bpc?: boolean;
  has_blueprint?: boolean;
  is_fallback?: boolean;
  fallback_source?: string | null;
  runs?: number | null;
  mfg_cost?: number | null;
  mfg_profit?: number | null;
}

export interface EstimateTotals {
  volume: number;
  sell: number;
  buy: number;
  avg: number;
  refine: number;
  row_count: number;
  matched_count: number;
  unmatched_count: number;
  refinable_count: number;
}

export interface EstimateApiResp {
  hub: string;
  region: string;
  region_id: number;
  discount: number;
  char_name: string;
  characters: string[];
  refine_mode: string;
  is_player_facility: boolean;
  refine_failed: number;
  source_format?: string;
  fit_meta?: { ship_name: string; fit_name: string } | null;
  merged_groups?: number;
  items: EstimateRow[];
  unmatched: string[];
  totals: EstimateTotals;
  selected_totals: EstimateTotals;
}

export interface EstimateToPlanResp {
  ok: boolean;
  created: number;
  skipped: number;
  errors?: string[];
}

export interface EstimateHistoryEntry {
  id: string;
  ts: number;
  rowCount: number;
  matchedCount: number;
  sellTotal: number;
  buyTotal: number;
  sourceFormat: string;
  rawText: string;
}

export interface HangarOption {
  id: number;
  name: string;
}

export interface CharactersResp {
  names?: string[];
  data?: { current?: string };
}

export type PriceBasis = "buy" | "sell" | "avg";
