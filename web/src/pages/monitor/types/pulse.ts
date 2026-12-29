/** 市场脉搏四个核心子面板的数据类型与 props 定义。 */

export interface PulseOverviewData {
  region_id?: number;
  days?: number;
  parquet_ready?: boolean;
  latest_date?: string | null;
  selected_chain_key?: string;
  index_cards?: Array<Record<string, unknown>>;
  indices?: Array<Record<string, unknown>>;
  chains?: Array<Record<string, unknown>>;
  active_chain?: Record<string, unknown> | null;
  catalog?: Array<Record<string, unknown>>;
}

export interface CatalogRow {
  type_id: number;
  name: string;
  en_name?: string;
  role?: string;
  price?: number | null;
  chg_1d?: number | null;
  chg_7d?: number | null;
  margin_pct?: number | null;
  build_cost?: number | null;
  daily_isk?: number | null;
  contribution?: number | null;
}

export interface MoverRow {
  type_id: number;
  name: string;
  price?: number | null;
  chg_pct?: number | null;
  chg_7d?: number | null;
  daily_isk?: number | null;
  vol_ratio?: number | null;
  volume_ratio?: number | null;
  spread_pct?: number | null;
  net_spread_pct?: number | null;
  signal_note?: string;
  is_thin?: boolean;
}

export interface PlanImpactRow {
  plan_id: number;
  product_type_id: number;
  plan_name: string;
  runs: number;
  out_qty: number;
  bom_delta_isk: number;
  bom_delta_pct: number | null;
  net_impact_isk: number;
  top_driver_type_id: number | null;
  top_driver_name: string;
  top_driver_chg_7d: number | null;
}

export interface AffectedAlertRow {
  type_id: number;
  name: string;
  source?: string;
  source_label?: string;
  chg_7d?: number | null;
  chg_pct?: number | null;
  impact_isk?: number | null;
}

export interface PulseCandleRow {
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

export interface AnchorLine {
  value: number;
  label: string;
  color?: string;
  kind?: string;
}

export interface AdviceData {
  verdict?: string;
  buySideVerdict?: string;
  sellSideVerdict?: string;
  marketMakingAdvice?: string;
  title?: string;
  buyPrice?: number | null;
  sellPrice?: number | null;
  suggestedBuyPrice?: number | null;
  suggestedSellPrice?: number | null;
  spreadPct?: number | null;
  net_spread_pct?: number | null;
  roundTripFeePct?: number | null;
  dayVolume?: number | null;
  safe_daily_volume?: number | null;
  percentile_90d?: number | null;
  orderVolume?: number | null;
  turnDays?: number | null;
  caliber?: string;
  buyAdvice?: string;
  sellAdvice?: string;
  reasons?: string[];
}

export interface TransmissionRow {
  level: number;
  parent_type_id: number;
  parent_output_qty?: number;
  typeId: number;
  name: string;
  qty: number | null;
  price: number | null;
  cost_share: number | null;
  chg30: number | null;
  chg90: number | null;
  chg180: number | null;
  not_caught_up: number | null;
  item_deviation?: number | null;
  source: string | null;
}

export interface ItemDetailPayload {
  type_id: number;
  name: string;
  icon_url?: string;
  region_id: number;
  source?: string;
  latest_buy_price: number | null;
  latest_sell_price: number | null;
  price_band: Array<{ date: string; low: number; high: number; average: number }>;
  volume_bars: Array<{ date: string; volume: number }>;
  anchors: AnchorLine[];
  ref_lines: AnchorLine[];
  advice: AdviceData;
  transmission_chain: TransmissionRow[];
  candles: PulseCandleRow[];
  multibuy_text?: string;
}

export interface PulseIndexCardsProps {
  cards: any[];
  selectedKey?: string;
  onSelect?: (key: string) => void;
  onAskAi?: (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => void;
}

export interface PulseChartPanelProps {
  regionId: number;
  days: number;
  overview: any;
  onSelectItem: (typeId: number, name: string) => void;
  onSelectChain: (chainKey: string) => void;
  onSearchCatalog: (q: string) => void;
  onAskAi?: (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => void;
}

export interface PulseMoverTablesProps {
  regionId: number;
  refreshToken?: number;
  isActive?: boolean;
  onSelectItem: (typeId: number, name: string) => void;
}

export interface PulseDetailDrawerProps {
  open: boolean;
  typeId: number | null;
  name?: string;
  regionId: number;
  initialDays?: number;
  onClose: () => void;
  onSelectItem?: (typeId: number, name: string) => void;
  onAskAi?: (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => void;
}
