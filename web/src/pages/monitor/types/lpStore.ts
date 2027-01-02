/** LP 商店兑换率面板的数据契约与公共类型。 */

import type { components } from "../../../lib/api-types.generated";

export type NpcStationItem = components["schemas"]["NpcStationItem"];
export type LpCorpStationsResponse = components["schemas"]["LpCorpStationsResponse"];

export interface LpFaction {
  faction: string;
  offer_count: number;
  best_isk_per_lp: number;
}

export interface LpCorp {
  corp_id: number;
  corp_name: string;
  faction: string;
  offer_count: number;
  best_isk_per_lp: number;
}

export interface LpRow {
  corp_id: number;
  corp_name: string;
  faction: string;
  offer_id: number;
  type_id: number;
  name: string;
  en_name?: string;
  offer_type: string;
  product_type_id?: number;
  product_name?: string;
  product_qty?: number;
  build_cost?: number;
  install_fee?: number;
  quantity: number;
  lp_cost: number;
  isk_cost: number;
  ak_cost?: number;
  req_cost?: number;
  req_items_cost?: number;
  sell_price: number | null;
  buy_price: number | null;
  net_profit: number;
  daily_isk?: number;
  daily_isk_30d?: number;
  daily_vol_30d?: number;
  isk_per_lp: number;
  instant_isk_per_lp: number;
  order_isk_per_lp: number;
  liquidity_score: number;
  reliable?: boolean;
  icon_url?: string;
  is_favorite_corp?: boolean;
}

export interface LpResponse {
  synced: boolean;
  updated_at: string | null;
  sales_tax_pct?: number;
  broker_fee_pct?: number;
  items: LpRow[];
  total: number;
  factions: LpFaction[];
  corps: LpCorp[];
  hint?: string | null;
}

export interface BpcMaterialRow {
  type_id: number;
  name: string;
  required_qty: number;
  in_hangar_qty: number;
  missing_qty: number;
  unit_price: number;
  missing_cost: number;
  is_lp_required?: boolean;
}

export interface BpcGapsResponse {
  offer_id: number;
  bpc_type_id: number;
  product_type_id: number;
  product_name: string;
  output_qty: number;
  facility_type?: string;
  structure_mat_mult?: number;
  required_items?: BpcMaterialRow[];
  materials: BpcMaterialRow[];
  total_missing_cost: number;
  multibuy_text: string;
}

export interface HangarOption {
  id: number;
  name: string;
}

export type LpOfferType = "all" | "item" | "bpc";

export type LpPriceBasis = "sell" | "buy";

export interface LpStorePaneProps {
  regionId: number;
  refreshToken?: number;
  isActive?: boolean;
  onSelectItem?: (typeId: number, name: string) => void;
  onAskAi?: (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => void;
}
