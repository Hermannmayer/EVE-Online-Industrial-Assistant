/**
 * 合同市场页共享类型、常量、预设筛选与纯格式化函数。
 */

import type { TFunction } from "i18next";

export type ContractTabKey = "item_exchange" | "auction" | "public_courier" | "my_contracts";
export type BlueprintMode = "all" | "any" | "bpo" | "bpc";
export type ProfitMode = "all" | "any" | "instant" | "retail" | "mfg";
export type CompositionMode = "all" | "items_only" | "blueprints_only" | "mixed";
export type SyncSource = "auto" | "everef" | "esi";

export interface SavedRegion {
  region_id: number;
  name: string;
  en_name?: string;
  isDefault?: boolean;
}

export interface CategoryChildNode {
  id: number;
  name: string;
}

export interface CategoryNode {
  id: number;
  name: string;
  children: CategoryChildNode[];
}

export interface TechLevelOption {
  value: string;
  label: string;
}

export interface PresetFilterDef {
  id: "instant_arb" | "retail_arb" | "bp_mfg" | "expiring_auction";
  label: string;
  description: string;
  tab: Exclude<ContractTabKey, "public_courier" | "my_contracts">;
  profitMode: ProfitMode;
  composition: CompositionMode;
  bpMode: BlueprintMode;
  sortBy: string;
  sortDir: "asc" | "desc";
  minProfit?: string;
  minRoiPct?: string;
  filterScam?: boolean;
}

export interface TaxProfileInfo {
  char_name: string;
  sales_tax_rate: number;
  broker_fee_rate: number;
  standings_source?: string;
  source?: string;
}

export interface AuctionBidResult {
  ok: boolean;
  contract_id: number;
  bid_count: number;
  highest_bid: number | null;
  latest_date_bid?: string;
  error?: string;
  cached?: boolean;
}

export interface RegionSuggestItem {
  region_id: number;
  name: string;
  en_name: string;
}

export interface ContractTaskState {
  busy: boolean;
  task_id?: string;
  kind?: string;
  title?: string;
  current?: number;
  total?: number;
  message?: string;
  error?: string;
}

export interface ContractCounts {
  auction: number;
  item_exchange: number;
  courier: number;
  public_courier?: number;
  my_contracts?: number;
}

export const HUB_REGION_IDS: Record<string, number> = {
  Jita: 10000002,
  Amarr: 10000043,
  Dodixie: 10000032,
  Rens: 10000030,
  Hek: 10000042,
};

export const DEFAULT_SAVED_REGIONS: SavedRegion[] = [
  { region_id: 10000002, name: "伏尔戈", en_name: "Jita", isDefault: true },
  { region_id: 10000043, name: "域外", en_name: "Amarr", isDefault: true },
  { region_id: 10000032, name: "西玛尔", en_name: "Dodixie", isDefault: true },
  { region_id: 10000030, name: "海姆达尔", en_name: "Rens", isDefault: true },
  { region_id: 10000042, name: "美特伯里斯", en_name: "Hek", isDefault: true },
];

export const DEFAULT_TECH_LEVELS: TechLevelOption[] = [
  { value: "t1", label: "T1" },
  { value: "t2", label: "T2" },
  { value: "t3", label: "T3" },
  { value: "faction", label: "contract.techLevel.faction" },
  { value: "deadspace", label: "contract.techLevel.deadspace" },
  { value: "officer", label: "contract.techLevel.officer" },
];

export const PRESET_FILTERS: PresetFilterDef[] = [
  {
    id: "instant_arb",
    label: "contract.presets.instantArbLabel",
    description: "contract.presets.instantArbDesc",
    tab: "item_exchange",
    profitMode: "instant",
    composition: "all",
    bpMode: "all",
    sortBy: "instant_profit",
    sortDir: "desc",
    minProfit: "10000000",
    filterScam: true,
  },
  {
    id: "retail_arb",
    label: "contract.presets.retailArbLabel",
    description: "contract.presets.retailArbDesc",
    tab: "item_exchange",
    profitMode: "retail",
    composition: "items_only",
    bpMode: "all",
    sortBy: "retail_profit",
    sortDir: "desc",
    minProfit: "10000000",
    filterScam: true,
  },
  {
    id: "bp_mfg",
    label: "contract.presets.bpMfgLabel",
    description: "contract.presets.bpMfgDesc",
    tab: "item_exchange",
    profitMode: "mfg",
    composition: "all",
    bpMode: "any",
    sortBy: "mfg_profit",
    sortDir: "desc",
    filterScam: true,
  },
  {
    id: "expiring_auction",
    label: "contract.presets.expiringAuctionLabel",
    description: "contract.presets.expiringAuctionDesc",
    tab: "auction",
    profitMode: "any",
    composition: "all",
    bpMode: "all",
    sortBy: "remaining_seconds",
    sortDir: "asc",
    filterScam: true,
  },
];

export const DASH = "—";
export const UNVALUED_STATUSES = new Set(["no_items", "no_price"]);

export const JUMP_MODE_OPTIONS = [
  { value: "none", labelKey: "contract.jumpMode.none" },
  { value: "shortest", labelKey: "contract.jumpMode.shortest" },
  { value: "highsec", labelKey: "contract.jumpMode.highsec" },
  { value: "custom", labelKey: "contract.jumpMode.custom" },
] as const;

export type JumpMode = (typeof JUMP_MODE_OPTIONS)[number]["value"];

export const JUMP_STATUS_KEYS: Record<string, string | undefined> = {
  not_computed: "contract.jumpStatus.notComputed",
  unknown_endpoint: "contract.jumpStatus.unknownEndpoint",
  unroutable: "contract.jumpStatus.unroutable",
  ok: "",
};

export const TAB_DEFS: { key: ContractTabKey; labelKey: string; label?: string }[] = [
  { key: "item_exchange", labelKey: "contract.tabs.itemExchange" },
  { key: "auction", labelKey: "contract.tabs.auction" },
  { key: "public_courier", labelKey: "contract.tabs.publicCourier" },
  { key: "my_contracts", labelKey: "contract.tabs.myContracts" },
];

export const RISK_FLAG_LABELS: Record<string, { zh: string; tone: "red" | "yellow" | "cyan" }> = {
  buyer_gives_items: { zh: "contract.risk.buyerGivesItems", tone: "red" },
  low_liquidity_inflated: { zh: "contract.risk.lowLiquidityInflated", tone: "red" },
  buy_inverted: { zh: "buy_inverted", tone: "red" },
  has_abyssal: { zh: "contract.risk.hasAbyssal", tone: "yellow" },
  partial_price: { zh: "contract.risk.partialPrice", tone: "yellow" },
  no_price: { zh: "contract.risk.noPrice", tone: "yellow" },
  no_items: { zh: "contract.risk.noItems", tone: "cyan" },
  unverified_bid: { zh: "contract.risk.unverifiedBid", tone: "cyan" },
};

export const COMPOSITION_LABELS: Record<string, { zh: string; tone: "neutral" | "cyan" | "yellow" }> = {
  items_only: { zh: "contract.composition.itemsOnly", tone: "neutral" },
  blueprints_only: { zh: "contract.composition.blueprintsOnly", tone: "cyan" },
  mixed: { zh: "contract.composition.mixed", tone: "yellow" },
};

export function fmtCompactIsk(val: unknown): string {
  if (val === null || val === undefined || val === "") return DASH;
  const n = Number(val);
  if (Number.isNaN(n)) return DASH;
  const abs = Math.abs(n);
  const sign = n >= 0 ? "+" : "-";
  if (abs >= 1_000_000_000) return `${sign}${(abs / 1_000_000_000).toFixed(2)}B`;
  if (abs >= 1_000_000) return `${sign}${(abs / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) return `${sign}${(abs / 1_000).toFixed(0)}K`;
  return `${sign}${abs.toFixed(0)}`;
}

export function fmtCompactIskUnsigned(val: unknown): string {
  if (val === null || val === undefined || val === "") return DASH;
  const n = Number(val);
  if (Number.isNaN(n)) return DASH;
  const abs = Math.abs(n);
  const sign = n < 0 ? "-" : "";
  if (abs >= 1_000_000_000) return `${sign}${(abs / 1_000_000_000).toFixed(2)}B`;
  if (abs >= 1_000_000) return `${sign}${(abs / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) return `${sign}${(abs / 1_000).toFixed(0)}K`;
  return `${sign}${abs.toFixed(0)}`;
}

export function isValued(row: Record<string, unknown>): boolean {
  return !UNVALUED_STATUSES.has(String(row.status ?? ""));
}

export function fmtIskInt(val: unknown): string {
  const n = Number(val);
  if (val === null || val === undefined || val === "" || Number.isNaN(n)) return DASH;
  return n.toLocaleString("zh-CN", { maximumFractionDigits: 0 });
}

export function fmtIskSigned(val: unknown): string {
  if (val === null || val === undefined || val === "") return DASH;
  const n = Number(val);
  if (Number.isNaN(n)) return DASH;
  return `${n >= 0 ? "+" : ""}${n.toLocaleString("zh-CN", { maximumFractionDigits: 0 })}`;
}

export function fmtPctSigned(val: unknown): string {
  if (val === null || val === undefined || val === "") return DASH;
  const n = Number(val);
  if (Number.isNaN(n)) return DASH;
  return `${n >= 0 ? "+" : ""}${n.toFixed(1)}%`;
}

export function fmtRemaining(seconds: unknown, t: TFunction): string {
  if (seconds === null || seconds === undefined || seconds === "") return DASH;
  const secs = Math.floor(Number(seconds));
  if (Number.isNaN(secs)) return DASH;
  if (secs <= 0) return t("contract.remaining.expired");
  const days = Math.floor(secs / 86400);
  const rest = secs % 86400;
  const hours = Math.floor(rest / 3600);
  if (days > 0) return t("contract.remaining.daysHours", { days, hours });
  const minutes = Math.floor((rest % 3600) / 60);
  return t("contract.remaining.hoursMinutes", { hours, minutes });
}

export function fmtPlace(station: unknown, system: unknown, security: unknown, t: TFunction): string {
  if (!station) return t("contract.place.unknown");
  const sec = security !== null && security !== undefined && !Number.isNaN(Number(security))
    ? ` ${Number(security).toFixed(1)}`
    : "";
  return system ? `${String(station)} (${String(system)}${sec})` : String(station);
}

export function contentCellText(row: Record<string, unknown>): string {
  const name = String(row.top_item_name ?? "");
  if (!name) return "";
  const cnt = Number(row.item_count ?? 0);
  return cnt > 1 ? `${name} +${cnt - 1}` : name;
}
