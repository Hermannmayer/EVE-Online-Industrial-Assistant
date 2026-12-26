/** 市场贸易套利页的共享类型。 */

export interface MarketTreeNode {
  id: number;
  parent_id: number | null;
  name: string;
}

export interface TopCategory {
  id: number;
  name: string;
}

export interface FlatTreeRow {
  id: number;
  parent: number | null;
  name: string;
  depth: number;
  hasChildren: boolean;
  expanded: boolean;
  empty: boolean;
}

export interface TradeRow {
  id: number;
  type_id: number;
  icon_url: string;
  z: string;
  e: string;
  name: string;
  en_name: string;
  category: string;
  pa: number;
  pb: number;
  spread: number;
  margin_pct: number;
  v: number;
  pm3: number | null;
  chg: number | null;
  chg_days: number;
  vola: number | null;
  volb: number | null;
  va: number;
  vb: number;
}

export interface CartSummary {
  count: number;
  amount: number;
  volume: number;
  profit: number;
}

export type TradeSide = "sell" | "buy";

export interface TradeRankResponse {
  items?: TradeRow[];
  total_raw?: number;
  fetch_times?: Record<string, string>;
}

export interface TreeIndexNode {
  id: number;
  parent: number | null;
  name: string;
  depth: number;
  hasChildren: boolean;
}

export interface TreeIndex {
  ordered: TreeIndexNode[];
  nodeMap: Map<number, MarketTreeNode>;
  getSubtreeIds: (rootId: number) => number[];
}
