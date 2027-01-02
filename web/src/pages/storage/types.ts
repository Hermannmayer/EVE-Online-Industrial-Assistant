/**
 * 仓库管理页共享类型、常量与纯函数。
 */

import type {
  BlueprintPlanActivity,
  HangarOption,
  HangarPickItem,
} from "../../components/dialogs/StorageDialogs";

export interface InventoryItemRow {
  id: number;
  type_id: number;
  hangar_id: number;
  hangar_name: string;
  display_name: string;
  name: string;
  zh_name: string;
  en_name: string;
  quantity: number;
  cost_price: number;
  plan_usage: number;
  plan_active: number;
  plan_remain: number;
  shortage: number;
  tied_capital: number;
  sell_price: number | null;
  sell_total: number | null;
  buy_price: number | null;
  price_credible: boolean | null;
  price_tip: string;
  volume: number;
}

export interface BlueprintRow {
  id: number;
  blueprint_type_id: number;
  type_id: number;
  name: string;
  display_name: string;
  zh_name: string;
  en_name: string;
  hangar_id: number;
  hangar_name: string;
  product_type_id: number | null;
  product_name: string;
  product_quantity: number;
  is_bpo: boolean;
  is_copy: boolean;
  occupied: boolean;
  me_level: number;
  te_level: number;
  me: number;
  te: number;
  runs: number;
  runs_text: string;
  quantity: number;
  notes: string;
  tech_level: string;
  tech_level_num: number;
  is_reaction: boolean;
  market_group_id: number | null;
  base_time: number;
  mfg_time_text: string;
  cost_per_run: number;
  cost_per_run_text: string;
  status_text: string;
  status: string;
  material_cost: number | null;
  revenue: number | null;
  profit_per_run: number | null;
  margin_pct: number | null;
  margin: number | null;
}

export interface PriceSettings {
  mat_hub: string;
  mat_price_type: "sell" | "buy" | "avg" | "tiered";
  mat_mult: number;
  prod_hub: string;
  prod_price_type: "sell" | "buy" | "avg";
  prod_mult: number;
}

export interface MarketCategory {
  id: number;
  name: string;
}

export interface BlueprintSummary {
  total: number;
  bpo: number;
  bpc: number;
  unused: number;
}

export interface InventoryTotals {
  item_count: number;
  sell_total_value: number;
  unreliable_count: number;
  unreliable_value: number;
  book_total_cost: number;
}

export interface BatchCostItem {
  id: number;
  type_id?: number;
  name: string;
  cost_price: number;
}

export type StorageTab = "items" | "blueprints" | "bpo_npc";

export type ImportMode = "full" | "incremental";

export type BlueprintEditMode = "full" | "levels" | "runs" | "cost" | "hangar";

export const DEFAULT_PRICE_SETTINGS: PriceSettings = {
  mat_hub: "Jita",
  mat_price_type: "sell",
  mat_mult: 1.0,
  prod_hub: "Jita",
  prod_price_type: "sell",
  prod_mult: 1.0,
};

export const PRICE_TYPE_OPTIONS: Array<{ value: "sell" | "buy"; labelKey: string }> = [
  { value: "sell", labelKey: "storage.priceType.sell" },
  { value: "buy", labelKey: "storage.priceType.buy" },
];

export const BP_TYPE_FILTERS: Array<{ value: string; labelKey: string }> = [
  { value: "all", labelKey: "storage.blueprintType.all" },
  { value: "bpo", labelKey: "storage.blueprintType.bpo" },
  { value: "bpc", labelKey: "storage.blueprintType.bpc" },
  { value: "reaction", labelKey: "storage.blueprintType.reaction" },
];

export const BP_TECH_FILTERS: Array<{ value: string; labelKey: string }> = [
  { value: "all", labelKey: "storage.tech.all" },
  { value: "T1", labelKey: "storage.tech.t1" },
  { value: "T2", labelKey: "storage.tech.t2" },
  { value: "T3", labelKey: "storage.tech.t3" },
  { value: "faction", labelKey: "storage.tech.faction" },
];

export function formatMfgTime(secs: number): string {
  if (!Number.isFinite(secs) || secs <= 0) return "-";
  const totalMin = Math.floor(secs / 60);
  const hTotal = Math.floor(totalMin / 60);
  const m = totalMin % 60;
  const d = Math.floor(hTotal / 24);
  const h = hTotal % 24;
  return d > 0 ? `${d}d ${h}h ${m}m` : `${h}h ${m}m`;
}

export function normalizePriceSettings(raw?: Partial<PriceSettings> | null): PriceSettings {
  const matMult = Number(raw?.mat_mult);
  const prodMult = Number(raw?.prod_mult);
  const matType =
    raw?.mat_price_type === "buy" || raw?.mat_price_type === "avg" || raw?.mat_price_type === "tiered"
      ? raw.mat_price_type
      : "sell";
  const prodType = raw?.prod_price_type === "buy" || raw?.prod_price_type === "avg" ? raw.prod_price_type : "sell";
  return {
    mat_hub: raw?.mat_hub || "Jita",
    mat_price_type: matType,
    mat_mult: Number.isFinite(matMult) && matMult > 0 ? matMult : 1.0,
    prod_hub: raw?.prod_hub || "Jita",
    prod_price_type: prodType,
    prod_mult: Number.isFinite(prodMult) && prodMult > 0 ? prodMult : 1.0,
  };
}

export function itemDisplayName(row: InventoryItemRow): string {
  return row.display_name || row.zh_name || row.en_name || row.name || `ID:${row.type_id}`;
}

export function bpDisplayName(row: BlueprintRow): string {
  return row.zh_name || row.display_name || row.name || row.en_name || `ID:${row.blueprint_type_id}`;
}

export interface StorageDialogsData {
  hangars: HangarOption[];
  hangarId: number | null;
  currentHangarLabel: string;
  otherHangarsForPick: HangarOption[];
  bpSummary: BlueprintSummary;
  shortageItems: InventoryItemRow[];
}

export interface StorageDialogsActions {
  importOpen: boolean;
  importMode: ImportMode;
  setImportOpen: (open: boolean) => void;
  walletImportOpen: boolean;
  setWalletImportOpen: (open: boolean) => void;
  esiImportOpen: boolean;
  esiImportKind: "items" | "blueprints";
  setEsiImportOpen: (open: boolean) => void;
  coverageOpen: boolean;
  setCoverageOpen: (open: boolean) => void;
  bpImportOpen: boolean;
  setBpImportOpen: (open: boolean) => void;
  clearBpOpen: boolean;
  setClearBpOpen: (open: boolean) => void;
  clearingBps: boolean;
  batchCostItems: BatchCostItem[];
  batchCostOpen: boolean;
  setBatchCostOpen: (open: boolean) => void;
  pickSourceHangar: HangarOption | null;
  setPickSourceHangar: (hangar: HangarOption | null) => void;
  pickSourceSelectOpen: boolean;
  setPickSourceSelectOpen: (open: boolean) => void;
  planBp: Record<string, unknown> | null;
  planActivity: BlueprintPlanActivity;
  planOpen: boolean;
  setPlanOpen: (open: boolean) => void;
  editQtyRow: InventoryItemRow | null;
  setEditQtyRow: (row: InventoryItemRow | null) => void;
  editQtyVal: number;
  setEditQtyVal: (value: number) => void;
  editBpTargets: BlueprintRow[];
  setEditBpTargets: (rows: BlueprintRow[]) => void;
  editBpMode: BlueprintEditMode | null;
  setEditBpMode: (mode: BlueprintEditMode | null) => void;
  bpMe: number;
  setBpMe: (value: number) => void;
  bpTe: number;
  setBpTe: (value: number) => void;
  bpRuns: number;
  setBpRuns: (value: number) => void;
  bpCostRun: number;
  setBpCostRun: (value: number) => void;
  bpTargetHangar: number;
  setBpTargetHangar: (value: number) => void;
  researchTarget: BlueprintRow | null;
  setResearchTarget: (row: BlueprintRow | null) => void;
  handleSaveQty: () => void;
  handleClearHangarBlueprints: () => void;
  handlePickConfirm: (picked: HangarPickItem[]) => void;
  handlePickSourceSelect: (hangar: HangarOption) => void;
  handleSaveBpEdit: () => void;
  handleItemsApplied: () => void;
  handleBlueprintImportApplied: (count: number) => void;
  handleBlueprintImportError: (message: string) => void;
  handlePlanCreated: () => void;
}

export interface StorageAiActions {
  handlePushDrawerToAi: () => void;
  handleCopyShortageMultibuy: () => void;
  handleAskAiForShortage: (onDone: () => void) => void;
  handleAskAiResearch: (target: BlueprintRow, onDone: () => void) => void;
}
