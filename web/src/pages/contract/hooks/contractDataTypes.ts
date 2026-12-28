/**
 * 合同市场数据 Hook 的类型定义、查询覆盖参数与初始默认常量。
 */

import type { Dispatch, RefObject, SetStateAction } from "react";
import type {
  BlueprintMode,
  CategoryNode,
  CompositionMode,
  ContractCounts,
  ContractTabKey,
  ContractTaskState,
  JumpMode,
  PresetFilterDef,
  ProfitMode,
  RegionSuggestItem,
  SavedRegion,
  SyncSource,
  TaxProfileInfo,
  TechLevelOption,
} from "../types";

export const SAVED_REGIONS_STORAGE_KEY = "eve_contract_saved_regions_v1";
export const SELECTED_REGIONS_STORAGE_KEY = "eve_contract_selected_regions_v1";

export const DEFAULT_MIN_DAILY_ISK = "5000000";
export const DEFAULT_MAX_DEVIATION_PCT = "50";
export const DEFAULT_MIN_SECURITY = 0.45;
export const DEFAULT_SORT_BY = "instant_profit";

export const DEFAULT_TAX_PROFILE: TaxProfileInfo = {
  char_name: "",
  sales_tax_rate: 0.075,
  broker_fee_rate: 0.03,
  source: "default",
};

export const DEFAULT_CONTRACT_COUNTS: ContractCounts = {
  auction: 0,
  item_exchange: 0,
  courier: 0,
};

export const DEFAULT_TASK_STATE: ContractTaskState = {
  busy: false,
};

export interface LoadContractsOverrides {
  tab?: ContractTabKey;
  regionId?: number;
  regionIds?: number[];
  jumpMode?: string;
  minSecurity?: number;
  sortBy?: string;
  sortDir?: "asc" | "desc";
  profitMode?: ProfitMode;
  composition?: CompositionMode;
  bpMode?: BlueprintMode;
  categoryId?: number | null;
  subCategoryId?: number | null;
  techLevels?: string[];
  minProfit?: string;
  filterScam?: boolean;
}

export interface CharEsiMetaEntry {
  esi_character_id?: number;
  esi_name?: string;
}

export interface CharactersApiResponse {
  names?: string[];
  current?: string;
  characters?: Record<string, unknown>;
  data?: { current?: string; characters?: Record<string, unknown> };
  esi_meta?: Record<string, CharEsiMetaEntry>;
}

export interface CategoriesApiResponse {
  categories?: CategoryNode[];
  tech_levels?: TechLevelOption[];
}

export interface ContractsQueryResponse {
  items?: Record<string, unknown>[];
  counts?: Partial<ContractCounts>;
  region_label?: string;
  tax_profile?: TaxProfileInfo;
  elapsed_ms?: number;
  cached?: boolean;
  items_filled_count?: number;
  items_total_count?: number;
}

export interface ContractDetailResponse {
  items?: Record<string, unknown>[];
  contract?: Record<string, unknown> | null;
}

export interface ContractRegionsState {
  savedRegions: SavedRegion[];
  selectedRegionIds: number[];
  regionId: number;
  setRegionId: Dispatch<SetStateAction<number>>;
  regionLabel: string;
  setRegionLabel: Dispatch<SetStateAction<string>>;
  regionQuery: string;
  setRegionQuery: Dispatch<SetStateAction<string>>;
  regionSuggests: RegionSuggestItem[];
  setRegionSuggests: Dispatch<SetStateAction<RegionSuggestItem[]>>;
  suggestOpen: boolean;
  setSuggestOpen: Dispatch<SetStateAction<boolean>>;
  addSavedRegion: (item: RegionSuggestItem, switchOnly?: boolean) => void;
  removeSavedRegion: (id: number) => void;
  toggleSelectRegion: (id: number) => void;
  selectOnlyRegion: (id: number) => void;
  selectAllSavedRegions: () => void;
  selectUniverseAll: () => void;
  regionBoxRef: RefObject<HTMLDivElement | null>;
  currentHubName: string;
}

export interface ContractData extends ContractRegionsState {
  tab: ContractTabKey;
  setTab: Dispatch<SetStateAction<ContractTabKey>>;
  categories: CategoryNode[];
  techLevelOptions: TechLevelOption[];
  profitMode: ProfitMode;
  setProfitMode: Dispatch<SetStateAction<ProfitMode>>;
  composition: CompositionMode;
  setComposition: Dispatch<SetStateAction<CompositionMode>>;
  categoryId: number | null;
  setCategoryId: Dispatch<SetStateAction<number | null>>;
  subCategoryId: number | null;
  setSubCategoryId: Dispatch<SetStateAction<number | null>>;
  techLevels: string[];
  toggleTechLevel: (level: string) => void;
  setTechLevels: Dispatch<SetStateAction<string[]>>;
  activePreset: PresetFilterDef["id"] | null;
  setActivePreset: Dispatch<SetStateAction<PresetFilterDef["id"] | null>>;
  applyPreset: (presetId: PresetFilterDef["id"]) => void;
  syncSource: SyncSource;
  setSyncSource: Dispatch<SetStateAction<SyncSource>>;
  search: string;
  setSearch: Dispatch<SetStateAction<string>>;
  issuer: string;
  setIssuer: Dispatch<SetStateAction<string>>;
  charName: string;
  setCharName: Dispatch<SetStateAction<string>>;
  charOptions: string[];
  selectedCharId: number | null;
  taxProfile: TaxProfileInfo;
  priceType: "sell" | "buy";
  setPriceType: Dispatch<SetStateAction<"sell" | "buy">>;
  arbitrageOnly: boolean;
  setArbitrageOnly: Dispatch<SetStateAction<boolean>>;
  bpMode: BlueprintMode;
  setBpMode: Dispatch<SetStateAction<BlueprintMode>>;
  filterScam: boolean;
  setFilterScam: Dispatch<SetStateAction<boolean>>;
  minProfit: string;
  setMinProfit: Dispatch<SetStateAction<string>>;
  minRoiPct: string;
  setMinRoiPct: Dispatch<SetStateAction<string>>;
  minDailyIsk: string;
  setMinDailyIsk: Dispatch<SetStateAction<string>>;
  maxDeviationPct: string;
  setMaxDeviationPct: Dispatch<SetStateAction<string>>;
  priceMin: string;
  setPriceMin: Dispatch<SetStateAction<string>>;
  priceMax: string;
  setPriceMax: Dispatch<SetStateAction<string>>;
  minHoursLeft: string;
  setMinHoursLeft: Dispatch<SetStateAction<string>>;
  blueprintOnly: boolean;
  setBlueprintOnly: Dispatch<SetStateAction<boolean>>;
  hideExpired: boolean;
  setHideExpired: Dispatch<SetStateAction<boolean>>;
  jumpMode: JumpMode;
  setJumpMode: Dispatch<SetStateAction<JumpMode>>;
  minSecurity: number;
  setMinSecurity: Dispatch<SetStateAction<number>>;
  sortBy: string;
  setSortBy: Dispatch<SetStateAction<string>>;
  sortDir: "asc" | "desc";
  setSortDir: Dispatch<SetStateAction<"asc" | "desc">>;
  items: Record<string, unknown>[];
  counts: ContractCounts;
  elapsedMs: number;
  cached: boolean;
  itemsFilledCount: number;
  itemsTotalCount: number;
  loading: boolean;
  statusText: string;
  setStatusText: Dispatch<SetStateAction<string>>;
  taskState: ContractTaskState;
  selectedContract: Record<string, unknown> | null;
  setSelectedContract: Dispatch<SetStateAction<Record<string, unknown> | null>>;
  selectedIndex: number | null;
  setSelectedIndex: Dispatch<SetStateAction<number | null>>;
  detailItems: Record<string, unknown>[];
  detailSummary: Record<string, unknown> | null;
  detailLoading: boolean;
  verifyingBids: boolean;
  openingInGame: boolean;
  checkedDetailIds: Set<number>;
  setCheckedDetailIds: Dispatch<SetStateAction<Set<number>>>;
  taskPct: number | null;
  loadContracts: (overrides?: LoadContractsOverrides) => Promise<void>;
  loadDetail: (row: Record<string, unknown>, idx: number) => Promise<void>;
  handleSmartSync: () => Promise<void>;
  handleCancelTask: () => Promise<void>;
  verifyAuctionBids: (contractId: number) => Promise<void>;
  openContractInGame: (contractId: number, fallbackIssuer?: string) => Promise<void>;
}
