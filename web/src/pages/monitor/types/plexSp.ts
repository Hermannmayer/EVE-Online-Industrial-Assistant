/** PLEX 与 SP 农场面板的数据类型定义。 */

export interface PlexCandle {
  date: string;
  open: number;
  close: number;
  low: number;
  high: number;
  volume?: number;
  turnover?: number;
  chg_pct?: number;
  ma5?: number | null;
  ma10?: number | null;
  ma20?: number | null;
}

export interface TrainingProfile {
  remap_mode?: string;
  implant_bonus?: number;
  biology_level?: number;
  sp_tier?: string;
  sp_per_hour?: number;
  monthly_sp?: number;
  monthly_extractions?: number;
  monthly_plex?: number;
}

export interface SpCostRow {
  method: string;
  sp_gain: number | null;
  unit_price: number | null;
  isk_per_100k_sp: number | null;
  isk_per_10k_sp?: number | null;
  cost_1m_sp?: number | null;
  time_1m_sp?: string;
  premium_vs_omega_pct?: number | null;
  note?: string;
  is_user_tier?: boolean;
  recommended?: boolean;
}

export interface AccountCurveItem {
  chars: number;
  monthly_gross: Array<number | null>;
  monthly_net: Array<number | null>;
}

export interface HoldingRow {
  key: string;
  type_id: number;
  label: string;
  qty: number;
  cost: number;
  market_price: number | null;
  pnl_unit: number | null;
  pnl_total: number | null;
  pnl_pct: number | null;
}

export interface HoldingsView {
  plexQty: number;
  plexCost: number;
  extQty: number;
  extCost: number;
  injQty: number;
  injCost: number;
  rows: HoldingRow[];
  total_pnl: number | null;
  sales_tax_pct?: number;
}

export interface PricePercentiles {
  pct_90d?: number | null;
  pct_365d?: number | null;
  low_365d?: number | null;
  high_365d?: number | null;
}

export interface PlexResponse {
  days?: number;
  use_accounting_tax: boolean;
  accounting_level?: number;
  broker_level?: number;
  sales_tax_pct: number;
  broker_fee_pct: number;
  plex_price: number | null;
  plex_chg_7d: number | null;
  extractor_price: number | null;
  extractor_chg_7d: number | null;
  injector_price: number | null;
  injector_chg_7d: number | null;
  brain_net_profit: number | null;
  brain_margin_pct: number | null;
  omega_monthly_isk: number | null;
  skill_farm_monthly_net: number | null;
  single_slot_monthly_gross: number | null;
  breakeven_plex_isk: number | null;
  breakeven_plex_500: number | null;
  price_basis_text?: string | null;
  percentiles?: PricePercentiles;
  extractor_percentiles?: PricePercentiles;
  injector_percentiles?: PricePercentiles;
  training_profile?: TrainingProfile | null;
  sp_cost_table?: SpCostRow[];
  dates?: string[];
  plex_candles?: PlexCandle[];
  extractor_candles?: PlexCandle[];
  injector_candles?: PlexCandle[];
  plex_series?: Array<number | null>;
  brain_tube_series?: Array<number | null>;
  account_curves?: Record<string, AccountCurveItem>;
  holdings?: HoldingsView;
}

export interface HoldingsDraft {
  plexQty: string;
  plexCost: string;
  extQty: string;
  extCost: string;
  injQty: string;
  injCost: string;
}

export type PlexSpChartMode = "plex" | "extractor" | "injector" | "brain";

export type PlexSpBrainMode = "tube" | "monthly_gross" | "monthly_net";
