/**
 * 蹲站做市（Station Trading）模块共享类型定义。
 */

export interface TradeProfile {
  character_id: number | null;
  character_name: string;
  region_id: number;
  station_id: number;
  corporation_id: number;
  faction_id: number;
  accounting_level: number;
  broker_relations_level: number;
  advanced_broker_relations_level: number;
  faction_standing: number;
  corp_standing: number;
  sales_tax_rate: number;
  npc_broker_rate: number;
  relist_multiplier: number;
  standings_synced: boolean;
  standings_source?: "esi" | "char_config" | "default";
  needs_reauth: boolean;
  satellite_hub: { name: string; system_id: number; default_owner_tax: number } | null;
}

export interface StationTradingRow {
  type_id: number;
  zh_name: string;
  en_name: string;
  name: string;
  icon_url: string;
  meta_group_id: number | null;
  buy_price: number;
  sell_price: number;
  rec_buy_price: number;
  rec_sell_price: number;
  unit_net_profit: number;
  net_margin_pct: number;
  breakeven_relists: number;
  daily_volume: number;
  daily_orders: number;
  daily_isk: number;
  daily_net_profit: number;
  fill_bias: number;
  buy_fill_ease: "fast" | "medium" | "slow";
  sell_fill_ease: "fast" | "medium" | "slow";
  price_deviation_pct: number;
  balance_tag: "balanced" | "sell_heavy" | "buy_heavy" | "illiquid";
  suggested_qty: number;
  volume: number;
  risk_flags: string[];
}

export interface StationOrderRow {
  order_id: number;
  price: number;
  volume_remain: number;
  min_volume: number;
  location_id: number;
  is_structure: boolean;
  range: string;
  issued: string;
  updated_minutes_ago: number | null;
}

export interface StationOrderbookResponse {
  region_id: number;
  type_id: number;
  best_buy: number;
  best_sell: number;
  rec_buy_price: number;
  rec_sell_price: number;
  buy_order_count: number;
  sell_order_count: number;
  competition_1h: number;
  buy_competition_1h: number;
  sell_competition_1h: number;
  competition_tag: "mild" | "active" | "fierce";
  buys: StationOrderRow[];
  sells: StationOrderRow[];
}
