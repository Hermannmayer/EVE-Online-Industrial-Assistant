/**
 * 合同市场页数据 Hook：多星域持久化管理、两级分类/科技等级/构成/盈利筛选、角色税率与智能同步。
 */

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type Dispatch,
  type RefObject,
  type SetStateAction,
} from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend, fmtNum } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import { useShellStore } from "../../../stores/useShellStore";
import {
  DEFAULT_SAVED_REGIONS,
  DEFAULT_TECH_LEVELS,
  HUB_REGION_IDS,
  PRESET_FILTERS,
  TAB_DEFS,
  type AuctionBidResult,
  type BlueprintMode,
  type CategoryNode,
  type CompositionMode,
  type ContractCounts,
  type ContractTabKey,
  type ContractTaskState,
  type JumpMode,
  type PresetFilterDef,
  type ProfitMode,
  type RegionSuggestItem,
  type SavedRegion,
  type SyncSource,
  type TaxProfileInfo,
  type TechLevelOption,
} from "../types";

const SAVED_REGIONS_STORAGE_KEY = "eve_contract_saved_regions_v1";
const SELECTED_REGIONS_STORAGE_KEY = "eve_contract_selected_regions_v1";

function loadSavedRegionsFromStorage(): SavedRegion[] {
  try {
    const raw = window.localStorage.getItem(SAVED_REGIONS_STORAGE_KEY);
    if (!raw) return DEFAULT_SAVED_REGIONS;
    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed) || parsed.length === 0) return DEFAULT_SAVED_REGIONS;
    const defaultIds = new Set(DEFAULT_SAVED_REGIONS.map((r) => r.region_id));
    const cleaned: SavedRegion[] = [];
    const seen = new Set<number>();
    for (const item of parsed) {
      if (!item || typeof item !== "object") continue;
      const obj = item as Partial<SavedRegion>;
      const id = Number(obj.region_id ?? 0);
      if (!Number.isFinite(id) || id <= 0 || seen.has(id)) continue;
      seen.add(id);
      cleaned.push({
        region_id: id,
        name: String(obj.name || id),
        en_name: obj.en_name ? String(obj.en_name) : undefined,
        isDefault: Boolean(obj.isDefault || defaultIds.has(id)),
      });
    }
    return cleaned.length > 0 ? cleaned : DEFAULT_SAVED_REGIONS;
  } catch {
    return DEFAULT_SAVED_REGIONS;
  }
}

function loadSelectedRegionIdsFromStorage(): number[] {
  try {
    const raw = window.localStorage.getItem(SELECTED_REGIONS_STORAGE_KEY);
    if (!raw) return [HUB_REGION_IDS.Jita];
    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed)) return [HUB_REGION_IDS.Jita];
    const ids = Array.from(new Set(parsed.map((v) => Number(v)).filter((n) => Number.isFinite(n) && n > 0)));
    return ids;
  } catch {
    return [HUB_REGION_IDS.Jita];
  }
}

export interface ContractData {
  tab: ContractTabKey;
  setTab: Dispatch<SetStateAction<ContractTabKey>>;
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
  regionBoxRef: RefObject<HTMLDivElement | null>;
  taskPct: number | null;
  currentHubName: string;
  loadContracts: (overrides?: {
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
  }) => Promise<void>;
  loadDetail: (row: Record<string, unknown>, idx: number) => Promise<void>;
  handleSmartSync: () => Promise<void>;
  handleCancelTask: () => Promise<void>;
  verifyAuctionBids: (contractId: number) => Promise<void>;
  openContractInGame: (contractId: number, fallbackIssuer?: string) => Promise<void>;
}

export function useContractData(): ContractData {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const isActive = useShellStore((s) => s.activeNav === "contract");
  const pricesTick = useShellStore((s) => s.eventVersion.prices_updated || 0);
  const contractsUpdatedTick = useShellStore((s) => s.eventVersion.contracts_updated || 0);
  const taskProgressTick = useShellStore((s) => s.eventVersion.contracts_task_progress || 0);

  const prevPricesTick = useRef(pricesTick);
  const prevContractsUpdatedTick = useRef(contractsUpdatedTick);
  const prevTaskProgressTick = useRef(taskProgressTick);
  const wasBusyRef = useRef(false);
  const regionBoxRef = useRef<HTMLDivElement>(null);
  const contractsReqRef = useRef(0);
  const detailReqRef = useRef(0);
  const regionSuggestReqRef = useRef(0);
  const selectedContractIdRef = useRef<number | null>(null);
  const loadContractsRef = useRef<() => Promise<void>>(async () => {});
  const fetchTaskStatusRef = useRef<() => Promise<void>>(async () => {});

  const [tab, setTab] = useState<ContractTabKey>("item_exchange");
  const [savedRegions, setSavedRegions] = useState<SavedRegion[]>(loadSavedRegionsFromStorage);
  const [selectedRegionIds, setSelectedRegionIds] = useState<number[]>(loadSelectedRegionIdsFromStorage);
  const [regionId, setRegionId] = useState<number>(() => {
    const ids = loadSelectedRegionIdsFromStorage();
    return ids.length === 1 ? ids[0]! : 0;
  });
  const [regionLabel, setRegionLabel] = useState(() => t("contract.region.defaultLabel"));
  const [regionQuery, setRegionQuery] = useState("");
  const [regionSuggests, setRegionSuggests] = useState<RegionSuggestItem[]>([]);
  const [suggestOpen, setSuggestOpen] = useState(false);

  const [categories, setCategories] = useState<CategoryNode[]>([]);
  const [techLevelOptions, setTechLevelOptions] = useState<TechLevelOption[]>(DEFAULT_TECH_LEVELS);
  const [profitMode, setProfitMode] = useState<ProfitMode>("all");
  const [composition, setComposition] = useState<CompositionMode>("all");
  const [categoryId, setCategoryId] = useState<number | null>(null);
  const [subCategoryId, setSubCategoryId] = useState<number | null>(null);
  const [techLevels, setTechLevels] = useState<string[]>([]);
  const [activePreset, setActivePreset] = useState<PresetFilterDef["id"] | null>(null);
  const [syncSource, setSyncSource] = useState<SyncSource>("auto");

  const [search, setSearch] = useState("");
  const [issuer, setIssuer] = useState("");
  const [charName, setCharName] = useState("");
  const [charOptions, setCharOptions] = useState<string[]>([]);
  const [charEsiMeta, setCharEsiMeta] = useState<Record<string, { esi_character_id?: number; esi_name?: string }>>({});
  const [taxProfile, setTaxProfile] = useState<TaxProfileInfo>({
    char_name: "",
    sales_tax_rate: 0.075,
    broker_fee_rate: 0.03,
    source: "default",
  });

  const [priceType, setPriceType] = useState<"sell" | "buy">("sell");
  const [arbitrageOnly, setArbitrageOnly] = useState(false);
  const [bpMode, setBpMode] = useState<BlueprintMode>("all");
  const [filterScam, setFilterScam] = useState(true);
  const [minProfit, setMinProfit] = useState("");
  const [minRoiPct, setMinRoiPct] = useState("");
  const [minDailyIsk, setMinDailyIsk] = useState("5000000");
  const [maxDeviationPct, setMaxDeviationPct] = useState("50");
  const [priceMin, setPriceMin] = useState("");
  const [priceMax, setPriceMax] = useState("");
  const [minHoursLeft, setMinHoursLeft] = useState("");
  const [blueprintOnly, setBlueprintOnly] = useState(false);
  const [hideExpired, setHideExpired] = useState(true);
  const [jumpMode, setJumpMode] = useState<JumpMode>("none");
  const [minSecurity, setMinSecurity] = useState(0.45);
  const [sortBy, setSortBy] = useState("instant_profit");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");

  const [items, setItems] = useState<Record<string, unknown>[]>([]);
  const [counts, setCounts] = useState<ContractCounts>({ auction: 0, item_exchange: 0, courier: 0 });
  const [elapsedMs, setElapsedMs] = useState(0);
  const [cached, setCached] = useState(false);
  const [itemsFilledCount, setItemsFilledCount] = useState(0);
  const [itemsTotalCount, setItemsTotalCount] = useState(0);
  const [loading, setLoading] = useState(false);
  const [statusText, setStatusText] = useState(() => t("contract.status.notFetched"));
  const [taskState, setTaskState] = useState<ContractTaskState>({ busy: false });

  const [selectedContract, setSelectedContract] = useState<Record<string, unknown> | null>(null);
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null);
  const [detailItems, setDetailItems] = useState<Record<string, unknown>[]>([]);
  const [detailSummary, setDetailSummary] = useState<Record<string, unknown> | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [verifyingBids, setVerifyingBids] = useState(false);
  const [openingInGame, setOpeningInGame] = useState(false);
  const [checkedDetailIds, setCheckedDetailIds] = useState<Set<number>>(() => new Set());

  useEffect(() => {
    try {
      window.localStorage.setItem(SAVED_REGIONS_STORAGE_KEY, JSON.stringify(savedRegions));
    } catch {
      // ignore storage quota errors
    }
  }, [savedRegions]);

  useEffect(() => {
    try {
      window.localStorage.setItem(SELECTED_REGIONS_STORAGE_KEY, JSON.stringify(selectedRegionIds));
    } catch {
      // ignore storage quota errors
    }
    setRegionId(selectedRegionIds.length === 1 ? selectedRegionIds[0]! : 0);
  }, [selectedRegionIds]);

  useEffect(() => {
    if (selectedRegionIds.length === 0) {
      setRegionLabel("全宇宙");
      return;
    }
    if (selectedRegionIds.length === 1) {
      const found = savedRegions.find((r) => r.region_id === selectedRegionIds[0]);
      if (found) {
        setRegionLabel(found.en_name ? `${found.name} (${found.en_name})` : found.name);
      }
      return;
    }
    setRegionLabel(`已选 ${selectedRegionIds.length} 个星域`);
  }, [selectedRegionIds, savedRegions]);

  useEffect(() => {
    void apiGet<{
      names?: string[];
      current?: string;
      characters?: Record<string, unknown>;
      data?: { current?: string; characters?: Record<string, unknown> };
      esi_meta?: Record<string, { esi_character_id?: number; esi_name?: string }>;
    }>("/api/system/characters")
      .then((res) => {
        const cmap = res.data?.characters ?? res.characters ?? {};
        const names = Array.isArray(res.names) && res.names.length > 0 ? res.names : Object.keys(cmap);
        const preferred = res.data?.current ?? res.current;
        setCharOptions(names);
        setCharEsiMeta(res.esi_meta && typeof res.esi_meta === "object" ? res.esi_meta : {});
        if (preferred && names.includes(preferred)) {
          setCharName(preferred);
        } else if (names.length > 0) {
          setCharName(names[0]!);
        }
      })
      .catch(() => {});

    void apiGet<{ categories?: CategoryNode[]; tech_levels?: TechLevelOption[] }>(
      "/api/commerce/contracts/categories"
    )
      .then((res) => {
        if (Array.isArray(res.categories)) setCategories(res.categories);
        if (Array.isArray(res.tech_levels) && res.tech_levels.length > 0) {
          setTechLevelOptions(res.tech_levels);
        }
      })
      .catch(() => {});
  }, []);

  const addSavedRegion = useCallback((item: RegionSuggestItem, switchOnly = false) => {
    const rid = Number(item.region_id);
    if (!Number.isFinite(rid) || rid <= 0) return;
    setSavedRegions((prev) => {
      if (prev.some((r) => r.region_id === rid)) return prev;
      return [...prev, { region_id: rid, name: item.name, en_name: item.en_name, isDefault: false }];
    });
    if (switchOnly) {
      setSelectedRegionIds([rid]);
    } else {
      setSelectedRegionIds((prev) => (prev.includes(rid) ? prev : [...prev, rid]));
    }
  }, []);

  const removeSavedRegion = useCallback((id: number) => {
    setSavedRegions((prev) => prev.filter((r) => r.region_id !== id || r.isDefault));
    setSelectedRegionIds((prev) => prev.filter((rid) => rid !== id));
  }, []);

  const toggleSelectRegion = useCallback((id: number) => {
    setSelectedRegionIds((prev) =>
      prev.includes(id) ? prev.filter((rid) => rid !== id) : [...prev, id]
    );
  }, []);

  const selectOnlyRegion = useCallback((id: number) => {
    setSelectedRegionIds([id]);
  }, []);

  const selectAllSavedRegions = useCallback(() => {
    setSelectedRegionIds(savedRegions.map((r) => r.region_id));
  }, [savedRegions]);

  const selectUniverseAll = useCallback(() => {
    setSelectedRegionIds([]);
  }, []);

  const toggleTechLevel = useCallback((level: string) => {
    setActivePreset(null);
    setTechLevels((prev) =>
      prev.includes(level) ? prev.filter((l) => l !== level) : [...prev, level]
    );
  }, []);

  const loadContracts = useCallback(
    async (overrides?: {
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
    }) => {
      const targetTab = overrides?.tab ?? tab;
      if (targetTab === "public_courier" || targetTab === "my_contracts") return;
      const targetRegionIds =
        overrides?.regionIds !== undefined
          ? overrides.regionIds
          : overrides?.regionId !== undefined
            ? overrides.regionId > 0
              ? [overrides.regionId]
              : []
            : selectedRegionIds;
      const targetJump = overrides?.jumpMode ?? jumpMode;
      const targetSec = overrides?.minSecurity !== undefined ? overrides.minSecurity : minSecurity;
      const targetSortBy = overrides?.sortBy ?? sortBy;
      const targetSortDir = overrides?.sortDir ?? sortDir;
      const targetProfitMode = overrides?.profitMode ?? profitMode;
      const targetComposition = overrides?.composition ?? composition;
      const targetBpMode = overrides?.bpMode ?? bpMode;
      const targetCategoryId = overrides?.categoryId !== undefined ? overrides.categoryId : categoryId;
      const targetSubCategoryId =
        overrides?.subCategoryId !== undefined ? overrides.subCategoryId : subCategoryId;
      const targetTechLevels = overrides?.techLevels ?? techLevels;
      const targetMinProfit = overrides?.minProfit !== undefined ? overrides.minProfit : minProfit;
      const targetFilterScam = overrides?.filterScam !== undefined ? overrides.filterScam : filterScam;

      const params = new URLSearchParams({
        contract_type: targetTab,
        price_type: priceType,
        hide_expired: hideExpired ? "true" : "false",
        jump_mode: targetJump,
        min_security: String(targetSec),
        arbitrage_only: arbitrageOnly ? "true" : "false",
        profit_mode: targetProfitMode,
        composition: targetComposition,
        bp_mode: targetComposition === "items_only" ? "all" : targetBpMode,
        filter_scam: targetFilterScam ? "true" : "false",
        min_daily_isk: minDailyIsk.trim() || "5000000",
        max_deviation_pct: maxDeviationPct.trim() || "50",
        sort_by: targetSortBy,
        sort_dir: targetSortDir,
        limit: "3000",
      });
      if (targetRegionIds.length > 0) {
        params.set("region_ids", targetRegionIds.join(","));
        if (targetRegionIds.length === 1) {
          params.set("region_id", String(targetRegionIds[0]));
        }
      }
      if (targetCategoryId !== null && targetCategoryId > 0) {
        params.set("category_id", String(targetCategoryId));
      }
      if (targetSubCategoryId !== null && targetSubCategoryId > 0) {
        params.set("group_id", String(targetSubCategoryId));
      }
      if (targetTechLevels.length > 0) {
        params.set("tech_levels", targetTechLevels.join(","));
      }
      if (charName.trim()) params.set("char_name", charName.trim());
      if (search.trim()) params.set("q", search.trim());
      if (issuer.trim()) params.set("issuer", issuer.trim());
      if (priceMin.trim()) params.set("min_price", priceMin.trim());
      if (priceMax.trim()) params.set("max_price", priceMax.trim());
      if (minHoursLeft.trim()) params.set("min_hours_left", minHoursLeft.trim());
      if (targetMinProfit.trim()) params.set("min_profit", targetMinProfit.trim());
      if (minRoiPct.trim()) params.set("min_roi_pct", minRoiPct.trim());

      const reqId = ++contractsReqRef.current;
      setLoading(true);
      try {
        const res = await apiGet<{
          items?: Record<string, unknown>[];
          counts?: Partial<ContractCounts>;
          region_label?: string;
          tax_profile?: TaxProfileInfo;
          elapsed_ms?: number;
          cached?: boolean;
          items_filled_count?: number;
          items_total_count?: number;
        }>(`/api/commerce/contracts?${params.toString()}`);

        if (reqId !== contractsReqRef.current) return;
        const nextItems = Array.isArray(res.items) ? res.items : [];
        setItems(nextItems);
        setCounts({
          auction: Number(res.counts?.auction ?? 0),
          item_exchange: Number(res.counts?.item_exchange ?? 0),
          courier: Number(res.counts?.courier ?? 0),
        });
        if (targetRegionIds.length === 1 && res.region_label) {
          setRegionLabel(res.region_label);
        }
        if (res.tax_profile) setTaxProfile(res.tax_profile);
        setElapsedMs(Number(res.elapsed_ms ?? 0));
        setCached(Boolean(res.cached));
        setItemsFilledCount(Number(res.items_filled_count ?? 0));
        setItemsTotalCount(Number(res.items_total_count ?? 0));
        const tabDef = TAB_DEFS.find((item) => item.key === targetTab);
        const tabLabel = tabDef ? t(tabDef.labelKey) : targetTab;
        if (!taskState.busy) {
          setStatusText(
            t("contract.status.count", {
              tab: tabLabel,
              count: fmtNum(nextItems.length),
            })
          );
        }
        const prevId = selectedContractIdRef.current;
        if (prevId) {
          const foundIdx = nextItems.findIndex((r) => Number(r.contract_id ?? 0) === prevId);
          if (foundIdx >= 0) {
            setSelectedIndex(foundIdx);
            setSelectedContract(nextItems[foundIdx]!);
          } else {
            setSelectedIndex(null);
            setSelectedContract(null);
            setDetailItems([]);
            setDetailSummary(null);
            setCheckedDetailIds(new Set());
          }
        }
      } catch (err) {
        if (reqId !== contractsReqRef.current) return;
        setStatusText(t("contract.status.dbQueryFailed", { error: String(err) }));
        pushToast(t("contract.toast.loadContractsFailed"), String(err), "error");
      } finally {
        if (reqId === contractsReqRef.current) setLoading(false);
      }
    },
    [
      tab,
      selectedRegionIds,
      priceType,
      hideExpired,
      jumpMode,
      minSecurity,
      arbitrageOnly,
      profitMode,
      composition,
      bpMode,
      categoryId,
      subCategoryId,
      techLevels,
      filterScam,
      minDailyIsk,
      maxDeviationPct,
      sortBy,
      sortDir,
      charName,
      search,
      issuer,
      priceMin,
      priceMax,
      minHoursLeft,
      minProfit,
      minRoiPct,
      taskState.busy,
      pushToast,
      t,
    ]
  );

  const applyPreset = useCallback(
    (presetId: PresetFilterDef["id"]) => {
      const def = PRESET_FILTERS.find((p) => p.id === presetId);
      if (!def) return;
      if (activePreset === presetId) {
        setActivePreset(null);
        setProfitMode("all");
        setComposition("all");
        setBpMode("all");
        setMinProfit("");
        setSortBy("instant_profit");
        setSortDir("desc");
        return;
      }
      setActivePreset(def.id);
      setTab(def.tab);
      setProfitMode(def.profitMode);
      setComposition(def.composition);
      setBpMode(def.bpMode);
      setSortBy(def.sortBy);
      setSortDir(def.sortDir);
      if (def.minProfit !== undefined) setMinProfit(def.minProfit);
      if (def.minRoiPct !== undefined) setMinRoiPct(def.minRoiPct);
      if (def.filterScam !== undefined) setFilterScam(def.filterScam);
    },
    [activePreset]
  );

  const fetchTaskStatus = useCallback(async () => {
    try {
      const st = await apiGet<ContractTaskState>("/api/commerce/contracts/task-status");
      setTaskState(st);
      if (st.message) setStatusText(st.message);
      const finished = wasBusyRef.current && !st.busy;
      wasBusyRef.current = Boolean(st.busy);
      if (finished) {
        void loadContracts();
      }
    } catch {
      // ignore transient status poll error
    }
  }, [loadContracts]);

  const techLevelsKey = techLevels.join(",");
  const selectedRegionIdsKey = selectedRegionIds.join(",");

  selectedContractIdRef.current = selectedContract ? Number(selectedContract.contract_id ?? 0) : null;
  loadContractsRef.current = loadContracts;
  fetchTaskStatusRef.current = fetchTaskStatus;

  useEffect(() => {
    void loadContractsRef.current();
    void fetchTaskStatusRef.current();
  }, [
    tab,
    selectedRegionIdsKey,
    priceType,
    hideExpired,
    arbitrageOnly,
    profitMode,
    composition,
    bpMode,
    categoryId,
    subCategoryId,
    techLevelsKey,
    filterScam,
    charName,
    sortBy,
    sortDir,
  ]);

  useEffect(() => {
    if (prevPricesTick.current === pricesTick) return;
    prevPricesTick.current = pricesTick;
    void loadContracts();
  }, [pricesTick, loadContracts]);

  useEffect(() => {
    if (prevContractsUpdatedTick.current === contractsUpdatedTick) return;
    prevContractsUpdatedTick.current = contractsUpdatedTick;
    void loadContracts();
  }, [contractsUpdatedTick, loadContracts]);

  useEffect(() => {
    if (prevTaskProgressTick.current === taskProgressTick) return;
    prevTaskProgressTick.current = taskProgressTick;
    void fetchTaskStatus();
  }, [taskProgressTick, fetchTaskStatus]);

  useEffect(() => {
    if (!taskState.busy || !isActive) return;
    const timer = window.setInterval(() => {
      void fetchTaskStatus();
    }, 800);
    return () => window.clearInterval(timer);
  }, [taskState.busy, isActive, fetchTaskStatus]);

  useEffect(() => {
    const q = regionQuery.trim();
    const reqId = ++regionSuggestReqRef.current;
    if (!q) {
      setRegionSuggests([]);
      return;
    }
    const timer = window.setTimeout(() => {
      void apiGet<{ items?: RegionSuggestItem[] }>(
        `/api/commerce/contracts/regions?q=${encodeURIComponent(q)}&limit=30`
      )
        .then((res) => {
          if (reqId !== regionSuggestReqRef.current) return;
          const list = Array.isArray(res.items) ? res.items : [];
          setRegionSuggests(list);
          setSuggestOpen(list.length > 0);
        })
        .catch(() => {
          if (reqId === regionSuggestReqRef.current) setRegionSuggests([]);
        });
    }, 120);
    return () => window.clearTimeout(timer);
  }, [regionQuery]);

  useEffect(() => {
    return () => {
      contractsReqRef.current += 1;
      detailReqRef.current += 1;
      regionSuggestReqRef.current += 1;
    };
  }, []);

  const loadDetail = useCallback(
    async (row: Record<string, unknown>, idx: number) => {
      const reqId = ++detailReqRef.current;
      setSelectedIndex(idx);
      setSelectedContract(row);
      setCheckedDetailIds(new Set());
      const cid = Number(row.contract_id ?? 0);
      if (!cid) {
        setDetailItems([]);
        setDetailSummary(null);
        setDetailLoading(false);
        return;
      }
      const rid = Number(row.region_id ?? (regionId > 0 ? regionId : HUB_REGION_IDS.Jita));
      const qChar = charName.trim() ? `&char_name=${encodeURIComponent(charName.trim())}` : "";
      setDetailLoading(true);
      try {
        const res = await apiGet<{
          items?: Record<string, unknown>[];
          contract?: Record<string, unknown> | null;
        }>(`/api/commerce/contracts/${cid}/items?region_id=${rid}&price_type=${priceType}${qChar}`);
        if (reqId !== detailReqRef.current) return;
        setDetailItems(Array.isArray(res.items) ? res.items : []);
        setDetailSummary(res.contract ?? null);
      } catch (err) {
        if (reqId !== detailReqRef.current) return;
        setDetailItems([]);
        setDetailSummary(null);
        pushToast(t("contract.toast.loadDetailFailed"), String(err), "error");
      } finally {
        if (reqId === detailReqRef.current) setDetailLoading(false);
      }
    },
    [regionId, priceType, charName, pushToast, t]
  );

  const handleSmartSync = async () => {
    if (taskState.busy) return;
    try {
      const syncType =
        tab === "public_courier" || tab === "my_contracts" ? "courier" : tab;
      const targetSingleId =
        selectedRegionIds.length === 1
          ? selectedRegionIds[0]!
          : regionId > 0
            ? regionId
            : HUB_REGION_IDS.Jita;
      const res = await apiSend<{ ok: boolean } & ContractTaskState>(
        "POST",
        "/api/commerce/contracts/smart-sync",
        {
          region_id: targetSingleId,
          region_ids: selectedRegionIds,
          contract_type: syncType,
          max_fill: 600,
          source: syncSource,
        }
      );
      wasBusyRef.current = Boolean(res.busy);
      setTaskState(res);
      setStatusText(res.message || t("contract.status.fetching"));
    } catch (err) {
      pushToast(t("contract.toast.startFetchFailed"), String(err), "error");
    }
  };

  const handleCancelTask = async () => {
    try {
      const res = await apiSend<{ ok: boolean; message?: string } & ContractTaskState>(
        "POST",
        "/api/commerce/contracts/cancel"
      );
      setTaskState(res);
      setStatusText(res.message || t("contract.status.stopping"));
    } catch (err) {
      pushToast(t("contract.toast.cancelFailed"), String(err), "error");
    }
  };

  const verifyAuctionBids = useCallback(
    async (contractId: number) => {
      if (!contractId) return;
      setVerifyingBids(true);
      try {
        const res = await apiGet<AuctionBidResult>(`/api/commerce/contracts/${contractId}/bids`);
        if (!res.ok) {
          pushToast("核验出价失败", res.error || "ESI 暂不可用", "warning");
          return;
        }
        const highest = res.highest_bid;
        pushToast(
          "已核验实盘出价",
          res.bid_count > 0
            ? `共 ${res.bid_count} 次出价，当前最高 ${Number(highest ?? 0).toLocaleString("zh-CN")} ISK`
            : "当前暂无玩家出价（维持起拍价）",
          "success"
        );
        if (highest !== null && highest > 0) {
          const patchBidRow = (r: Record<string, unknown>): Record<string, unknown> => {
            const buyout = Number(r.buyout ?? 0);
            if (buyout > 0) {
              return { ...r, current_bid: highest, bid_verified: true, bid_count: res.bid_count };
            }
            const ask = Number(r.buyer_ask_value ?? 0);
            const eff = highest + ask;
            const ip = Number(r.instant_net_value ?? 0) - eff;
            const rp = Number(r.retail_net_value ?? 0) - eff;
            return {
              ...r,
              current_bid: highest,
              bid_verified: true,
              bid_count: res.bid_count,
              effective_cost: eff,
              instant_profit: ip,
              retail_profit: rp,
              instant_roi_pct: eff > 0 ? (ip / eff) * 100 : null,
              retail_roi_pct: eff > 0 ? (rp / eff) * 100 : null,
              risk_flags: ((r.risk_flags as string[] | undefined) ?? []).filter((f) => f !== "unverified_bid"),
            };
          };
          setItems((prev) =>
            prev.map((r) => (Number(r.contract_id ?? 0) !== contractId ? r : patchBidRow(r)))
          );
          setSelectedContract((prev) =>
            !prev || Number(prev.contract_id ?? 0) !== contractId ? prev : patchBidRow(prev)
          );
        }
      } catch (err) {
        pushToast("核验出价失败", String(err), "error");
      } finally {
        setVerifyingBids(false);
      }
    },
    [pushToast]
  );

  const openContractInGame = useCallback(
    async (contractId: number, fallbackIssuer?: string) => {
      if (!contractId) return;
      setOpeningInGame(true);
      try {
        const res = await apiSend<{ ok: boolean; code?: string; message?: string }>(
          "POST",
          `/api/commerce/contracts/${contractId}/open-in-game`,
          { char_name: charName.trim() }
        );
        if (res.ok) {
          pushToast("已在游戏内发送打开指令", res.message || `合同 #${contractId}`, "success");
          return;
        }
        if (fallbackIssuer) {
          void copyToClipboard(fallbackIssuer);
          pushToast(
            res.code === "missing_scope" ? "缺少游戏内打开权限，已复制发布者" : "无法游戏内打开，已复制发布者",
            `${res.message || ""}（已复制: ${fallbackIssuer}）`,
            "warning"
          );
        } else {
          pushToast("无法游戏内打开", res.message || "请检查 ESI 授权", "warning");
        }
      } catch (err) {
        if (fallbackIssuer) void copyToClipboard(fallbackIssuer);
        pushToast("无法游戏内打开", String(err), "error");
      } finally {
        setOpeningInGame(false);
      }
    },
    [charName, pushToast]
  );

  const taskPct =
    taskState.busy && Number(taskState.total ?? 0) > 0
      ? Math.min(100, Math.round((Number(taskState.current ?? 0) / Number(taskState.total)) * 100))
      : null;

  const currentHubName = useMemo(() => {
    const entry = Object.entries(HUB_REGION_IDS).find(([, id]) => id === regionId);
    return entry ? entry[0] : "";
  }, [regionId]);

  const selectedCharId = useMemo(() => {
    const cid = charName ? charEsiMeta[charName]?.esi_character_id : undefined;
    return cid && Number.isFinite(cid) && cid > 0 ? Number(cid) : null;
  }, [charName, charEsiMeta]);

  return {
    tab,
    setTab,
    savedRegions,
    selectedRegionIds,
    regionId,
    setRegionId,
    regionLabel,
    setRegionLabel,
    regionQuery,
    setRegionQuery,
    regionSuggests,
    setRegionSuggests,
    suggestOpen,
    setSuggestOpen,
    addSavedRegion,
    removeSavedRegion,
    toggleSelectRegion,
    selectOnlyRegion,
    selectAllSavedRegions,
    selectUniverseAll,
    categories,
    techLevelOptions,
    profitMode,
    setProfitMode,
    composition,
    setComposition,
    categoryId,
    setCategoryId,
    subCategoryId,
    setSubCategoryId,
    techLevels,
    toggleTechLevel,
    setTechLevels,
    activePreset,
    setActivePreset,
    applyPreset,
    syncSource,
    setSyncSource,
    search,
    setSearch,
    issuer,
    setIssuer,
    charName,
    setCharName,
    charOptions,
    selectedCharId,
    taxProfile,
    priceType,
    setPriceType,
    arbitrageOnly,
    setArbitrageOnly,
    bpMode,
    setBpMode,
    filterScam,
    setFilterScam,
    minProfit,
    setMinProfit,
    minRoiPct,
    setMinRoiPct,
    minDailyIsk,
    setMinDailyIsk,
    maxDeviationPct,
    setMaxDeviationPct,
    priceMin,
    setPriceMin,
    priceMax,
    setPriceMax,
    minHoursLeft,
    setMinHoursLeft,
    blueprintOnly,
    setBlueprintOnly,
    hideExpired,
    setHideExpired,
    jumpMode,
    setJumpMode,
    minSecurity,
    setMinSecurity,
    sortBy,
    setSortBy,
    sortDir,
    setSortDir,
    items,
    counts,
    elapsedMs,
    cached,
    itemsFilledCount,
    itemsTotalCount,
    loading,
    statusText,
    setStatusText,
    taskState,
    selectedContract,
    setSelectedContract,
    selectedIndex,
    setSelectedIndex,
    detailItems,
    detailSummary,
    detailLoading,
    verifyingBids,
    openingInGame,
    checkedDetailIds,
    setCheckedDetailIds,
    regionBoxRef,
    taskPct,
    currentHubName,
    loadContracts,
    loadDetail,
    handleSmartSync,
    handleCancelTask,
    verifyAuctionBids,
    openContractInGame,
  };
}
