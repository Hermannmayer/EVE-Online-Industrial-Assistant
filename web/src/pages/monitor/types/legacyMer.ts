/** 经典 MER 面板的数据响应、派生行与表格页签类型定义。 */

export interface MerCard {
  key: string;
  label: string;
  subtitle?: string;
  value: number | null;
  chg1: number | null;
  chg7: number | null;
  chg30: number | null;
  chg90: number | null;
  chg180: number | null;
  days: number;
  base_date: string | null;
}

export interface MerPoint {
  date: string;
  raw_value: number;
  value: number;
  ma7?: number | null;
}

export interface MerStats {
  count?: number;
  start?: number | null;
  end?: number | null;
  chg_pct?: number | null;
  max_drawdown_pct?: number | null;
}

export interface MerSeries {
  key: string;
  label: string;
  color: string;
  points: MerPoint[];
  stats?: MerStats;
}

export interface MerDiagnosis {
  text: string;
  tone?: string;
}

export interface MerBreadth {
  date: string | null;
  advancers: number | null;
  decliners: number | null;
  unchanged: number | null;
  turnover: number | null;
  turnover_series?: Array<{ date: string; isk: number }>;
  turnover_chg_pct?: number | null;
  divergence?: boolean;
  divergence_message?: string;
}

export interface MerMemberRow {
  typeId?: number;
  type_id?: number;
  name?: string;
  weight?: number | null;
  capped?: boolean;
  price?: number | null;
  chg30?: number | null;
  source?: string;
}

export interface MerMoverRow {
  typeId?: number;
  type_id?: number;
  name?: string;
  price?: number | null;
  chg?: number | null;
  volume?: number | null;
  volume_ratio?: number | null;
  qualified?: boolean;
  extreme?: boolean;
  thin?: boolean;
  index_keys?: string[];
}

export interface MerHubStatus {
  hub: string;
  days: number;
  last: string;
  short: boolean;
}

export interface MerResponse {
  region_id: number;
  days: number;
  selected_key: string;
  show_ma7: boolean;
  cards: MerCard[];
  series: MerSeries[];
  diagnosis: MerDiagnosis[];
  breadth: MerBreadth;
  tables: {
    members: MerMemberRow[];
    qualified_movers: MerMoverRow[];
    market_movers: MerMoverRow[];
  };
  hubs: MerHubStatus[];
}

export type TableViewTab = "members" | "qualified_movers" | "market_movers" | "all";

export interface MerPinnedRow {
  key: string;
  label: string;
  color: string;
  pt: MerPoint | undefined;
}

export interface MerRangeStatRow {
  key: string;
  label: string;
  color: string;
  start: number | null;
  end: number | null;
  chg: number | null;
}
