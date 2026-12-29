/**
 * 合同市场页数据 Hook：两级分类/科技等级/构成/盈利筛选、角色税率、智能同步与明细加载。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend, fmtNum } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import { fetchCached, STALE_TIME } from "../../../lib/queryClient";
import { useActiveSignal } from "../../../hooks/useActiveSignal";
import { useShellStore } from "../../../stores/useShellStore";
import {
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
  type SyncSource,
  type TaxProfileInfo,
  type TechLevelOption,
} from "../types";
import {
  DEFAULT_CONTRACT_COUNTS,
  DEFAULT_MAX_DEVIATION_PCT,
  DEFAULT_MIN_DAILY_ISK,
  DEFAULT_MIN_SECURITY,
  DEFAULT_SORT_BY,
  DEFAULT_TASK_STATE,
  DEFAULT_TAX_PROFILE,
  type CategoriesApiResponse,
  type CharEsiMetaEntry,
  type CharactersApiResponse,
  type ContractData,
  type ContractDetailResponse,
  type ContractsQueryResponse,
  type LoadContractsOverrides,
} from "./contractDataTypes";
import { useContractRegions } from "./useContractRegions";

export type { ContractData };

function patchVerifiedBidRow(
  row: Record<string, unknown>,
  highest: number,
  bidCount: number
): Record<string, unknown> {
  const buyout = Number(row.buyout ?? 0);
  if (buyout > 0) {
    return { ...row, current_bid: highest, bid_verified: true, bid_count: bidCount };
  }
  const ask = Number(row.buyer_ask_value ?? 0);
  const eff = highest + ask;
  const ip = Number(row.instant_net_value ?? 0) - eff;
  const rp = Number(row.retail_net_value ?? 0) - eff;
  const hasBp = Boolean(row.has_blueprint ?? row.has_bpo ?? row.has_bpc);
  const hasBpc = Boolean(row.has_bpc);
  const impliedInstant = eff - Number(row.non_bp_instant_net ?? 0);
  const impliedRetail = eff - Number(row.non_bp_retail_net ?? 0);
  const bpVerdictInstant = hasBp ? Number(row.bp_value_instant ?? 0) - impliedInstant : row.bp_verdict_profit_instant;
  const bpVerdictRetail = hasBp ? Number(row.bp_value_retail ?? 0) - impliedRetail : row.bp_verdict_profit_retail;
  const bpPlusMfgCost = eff + Number(row.total_mfg_material_cost ?? 0);
  return {
    ...row,
    current_bid: highest,
    bid_verified: true,
    bid_count: bidCount,
    effective_cost: eff,
    instant_profit: ip,
    retail_profit: rp,
    instant_roi_pct: eff > 0 ? (ip / eff) * 100 : null,
    retail_roi_pct: eff > 0 ? (rp / eff) * 100 : null,
    implied_bp_cost_instant: impliedInstant,
    implied_bp_cost_retail: impliedRetail,
    bp_verdict_profit_instant: bpVerdictInstant,
    bp_verdict_profit_retail: bpVerdictRetail,
    bp_plus_mfg_cost: bpPlusMfgCost,
    mfg_profit: hasBpc ? bpVerdictRetail : null,
    risk_flags: ((row.risk_flags as string[] | undefined) ?? []).filter(
      (f) => f !== "unverified_bid"
    ),
  };
}

/**
 * 合同市场页核心数据 Hook，聚合星域切换、筛选条件、任务轮询与单条明细操作。
 * @returns 合同市场页完整状态与操作回调
 */
export function useContractData(active = true): ContractData {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const isActive = useShellStore((s) => s.activeNav === "contract") && active;
  const rawPricesTick = useShellStore((s) => s.eventVersion.prices_updated || 0);
  const rawContractsUpdatedTick = useShellStore((s) => s.eventVersion.contracts_updated || 0);
  const pricesTick = useActiveSignal(rawPricesTick, isActive);
  const contractsUpdatedTick = useActiveSignal(rawContractsUpdatedTick, isActive);
  const taskProgressTick = useShellStore((s) => s.eventVersion.contracts_task_progress || 0);

  const regions = useContractRegions(t("contract.region.defaultLabel"));
  const { selectedRegionIds, regionId, setRegionLabel } = regions;

  const prevPricesTick = useRef(pricesTick);
  const prevContractsUpdatedTick = useRef(contractsUpdatedTick);
  const prevTaskProgressTick = useRef(taskProgressTick);
  const wasBusyRef = useRef(false);
  const contractsReqRef = useRef(0);
  const detailReqRef = useRef(0);
  const selectedContractIdRef = useRef<number | null>(null);
  const loadContractsRef = useRef<(overrides?: LoadContractsOverrides, forceFresh?: boolean) => Promise<void>>(async () => {});
  const fetchTaskStatusRef = useRef<() => Promise<void>>(async () => {});

  const [tab, setTab] = useState<ContractTabKey>("item_exchange");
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
  const [charEsiMeta, setCharEsiMeta] = useState<Record<string, CharEsiMetaEntry>>({});
  const [taxProfile, setTaxProfile] = useState<TaxProfileInfo>(DEFAULT_TAX_PROFILE);

  const [priceType, setPriceType] = useState<"sell" | "buy">("sell");
  const [arbitrageOnly, setArbitrageOnly] = useState(false);
  const [bpMode, setBpMode] = useState<BlueprintMode>("all");
  const [filterScam, setFilterScam] = useState(true);
  const [minProfit, setMinProfit] = useState("");
  const [minRoiPct, setMinRoiPct] = useState("");
  const [minDailyIsk, setMinDailyIsk] = useState(DEFAULT_MIN_DAILY_ISK);
  const [maxDeviationPct, setMaxDeviationPct] = useState(DEFAULT_MAX_DEVIATION_PCT);
  const [priceMin, setPriceMin] = useState("");
  const [priceMax, setPriceMax] = useState("");
  const [minHoursLeft, setMinHoursLeft] = useState("");
  const [blueprintOnly, setBlueprintOnly] = useState(false);
  const [hideExpired, setHideExpired] = useState(true);
  const [jumpMode, setJumpMode] = useState<JumpMode>("none");
  const [minSecurity, setMinSecurity] = useState(DEFAULT_MIN_SECURITY);
  const [sortBy, setSortBy] = useState(DEFAULT_SORT_BY);
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");

  const [items, setItems] = useState<Record<string, unknown>[]>([]);
  const [counts, setCounts] = useState<ContractCounts>(DEFAULT_CONTRACT_COUNTS);
  const [elapsedMs, setElapsedMs] = useState(0);
  const [cached, setCached] = useState(false);
  const [itemsFilledCount, setItemsFilledCount] = useState(0);
  const [itemsTotalCount, setItemsTotalCount] = useState(0);
  const [loading, setLoading] = useState(false);
  const [statusText, setStatusText] = useState(() => t("contract.status.notFetched"));
  const [taskState, setTaskState] = useState<ContractTaskState>(DEFAULT_TASK_STATE);

  const [selectedContract, setSelectedContract] = useState<Record<string, unknown> | null>(null);
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null);
  const [detailItems, setDetailItems] = useState<Record<string, unknown>[]>([]);
  const [detailSummary, setDetailSummary] = useState<Record<string, unknown> | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [verifyingBids, setVerifyingBids] = useState(false);
  const [openingInGame, setOpeningInGame] = useState(false);
  const [checkedDetailIds, setCheckedDetailIds] = useState<Set<number>>(() => new Set());

  const taskStatusReqRef = useRef(0);
  const smartSyncInFlightRef = useRef(false);

  useEffect(() => {
    let cancelled = false;
    void fetchCached(
      ["system", "characters"],
      () => apiGet<CharactersApiResponse>("/api/system/characters"),
      STALE_TIME.CATALOG
    )
      .then((res) => {
        if (cancelled) return;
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

    void fetchCached(
      ["commerce", "contracts", "categories"],
      () => apiGet<CategoriesApiResponse>("/api/commerce/contracts/categories"),
      STALE_TIME.CATALOG
    )
      .then((res) => {
        if (cancelled) return;
        if (Array.isArray(res.categories)) setCategories(res.categories);
        if (Array.isArray(res.tech_levels) && res.tech_levels.length > 0) {
          setTechLevelOptions(res.tech_levels);
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  const toggleTechLevel = useCallback((level: string) => {
    setActivePreset(null);
    setTechLevels((prev) =>
      prev.includes(level) ? prev.filter((l) => l !== level) : [...prev, level]
    );
  }, []);

  const loadContracts = useCallback(
    async (overrides?: LoadContractsOverrides, forceFresh = false) => {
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
        min_daily_isk: minDailyIsk.trim() || DEFAULT_MIN_DAILY_ISK,
        max_deviation_pct: maxDeviationPct.trim() || DEFAULT_MAX_DEVIATION_PCT,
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
        const qs = params.toString();
        const res = await fetchCached(
          ["commerce", "contracts", "list", qs],
          () => apiGet<ContractsQueryResponse>(`/api/commerce/contracts?${qs}`),
          STALE_TIME.MARKET,
          forceFresh
        );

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
      setRegionLabel,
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
        setSortBy(DEFAULT_SORT_BY);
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
    const reqId = ++taskStatusReqRef.current;
    try {
      const st = await apiGet<ContractTaskState>("/api/commerce/contracts/task-status");
      if (reqId !== taskStatusReqRef.current) return;
      setTaskState(st);
      if (st.message) setStatusText(st.message);
      const finished = wasBusyRef.current && !st.busy;
      wasBusyRef.current = Boolean(st.busy);
      if (finished) {
        void loadContracts(undefined, true);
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
    tab, selectedRegionIdsKey, priceType, hideExpired, arbitrageOnly,
    profitMode, composition, bpMode, categoryId, subCategoryId,
    techLevelsKey, filterScam, charName, sortBy, sortDir,
  ]);

  useEffect(() => {
    if (prevPricesTick.current === pricesTick) return;
    prevPricesTick.current = pricesTick;
    void loadContracts(undefined, true);
  }, [pricesTick, loadContracts]);

  useEffect(() => {
    if (prevContractsUpdatedTick.current === contractsUpdatedTick) return;
    prevContractsUpdatedTick.current = contractsUpdatedTick;
    void loadContracts(undefined, true);
  }, [contractsUpdatedTick, loadContracts]);

  useEffect(() => {
    if (prevTaskProgressTick.current === taskProgressTick) return;
    prevTaskProgressTick.current = taskProgressTick;
    void fetchTaskStatus();
  }, [taskProgressTick, fetchTaskStatus]);

  useEffect(() => {
    if (!taskState.busy || !isActive) return;
    const timer = window.setInterval(() => {
      if (document.hidden) return;
      void fetchTaskStatus();
    }, 800);
    return () => window.clearInterval(timer);
  }, [taskState.busy, isActive, fetchTaskStatus]);

  useEffect(() => {
    return () => {
      contractsReqRef.current += 1;
      detailReqRef.current += 1;
      taskStatusReqRef.current += 1;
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
        const res = await fetchCached(
          ["commerce", "contracts", "detail", cid, rid, priceType, charName.trim()],
          () =>
            apiGet<ContractDetailResponse>(
              `/api/commerce/contracts/${cid}/items?region_id=${rid}&price_type=${priceType}${qChar}`
            ),
          STALE_TIME.MARKET
        );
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
    if (taskState.busy || smartSyncInFlightRef.current) return;
    smartSyncInFlightRef.current = true;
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
    } finally {
      smartSyncInFlightRef.current = false;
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
          let updatedRow: Record<string, unknown> | null = null;
          setItems((prev) =>
            prev.map((r) => {
              if (Number(r.contract_id ?? 0) !== contractId) return r;
              const next = patchVerifiedBidRow(r, highest, res.bid_count);
              updatedRow = next;
              return next;
            })
          );
          setSelectedContract((prev) => {
            if (!prev || Number(prev.contract_id ?? 0) !== contractId) return prev;
            const next = patchVerifiedBidRow(prev, highest, res.bid_count);
            updatedRow = next;
            return next;
          });
          setDetailSummary((prev) => {
            if (!prev || Number(prev.contract_id ?? 0) !== contractId) return prev;
            return updatedRow ? { ...prev, ...updatedRow } : patchVerifiedBidRow(prev, highest, res.bid_count);
          });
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
          const copied = await copyToClipboard(fallbackIssuer);
          pushToast(
            res.code === "missing_scope" ? "缺少游戏内打开权限，已复制发布者" : "无法游戏内打开，已复制发布者",
            copied ? `${res.message || ""}（已复制: ${fallbackIssuer}）` : `${res.message || ""} (${fallbackIssuer})`,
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

  const selectedCharId = useMemo(() => {
    const cid = charName ? charEsiMeta[charName]?.esi_character_id : undefined;
    return cid && Number.isFinite(cid) && cid > 0 ? Number(cid) : null;
  }, [charName, charEsiMeta]);

  return {
    ...regions,
    tab, setTab,
    categories, techLevelOptions,
    profitMode, setProfitMode,
    composition, setComposition,
    categoryId, setCategoryId,
    subCategoryId, setSubCategoryId,
    techLevels, toggleTechLevel, setTechLevels,
    activePreset, setActivePreset, applyPreset,
    syncSource, setSyncSource,
    search, setSearch,
    issuer, setIssuer,
    charName, setCharName, charOptions, selectedCharId, taxProfile,
    priceType, setPriceType,
    arbitrageOnly, setArbitrageOnly,
    bpMode, setBpMode,
    filterScam, setFilterScam,
    minProfit, setMinProfit,
    minRoiPct, setMinRoiPct,
    minDailyIsk, setMinDailyIsk,
    maxDeviationPct, setMaxDeviationPct,
    priceMin, setPriceMin,
    priceMax, setPriceMax,
    minHoursLeft, setMinHoursLeft,
    blueprintOnly, setBlueprintOnly,
    hideExpired, setHideExpired,
    jumpMode, setJumpMode,
    minSecurity, setMinSecurity,
    sortBy, setSortBy,
    sortDir, setSortDir,
    items, counts, elapsedMs, cached, itemsFilledCount, itemsTotalCount,
    loading, statusText, setStatusText, taskState, taskPct,
    selectedContract, setSelectedContract,
    selectedIndex, setSelectedIndex,
    detailItems, detailSummary, detailLoading,
    verifyingBids, openingInGame,
    checkedDetailIds, setCheckedDetailIds,
    loadContracts, loadDetail,
    handleSmartSync, handleCancelTask,
    verifyAuctionBids, openContractInGame,
  };
}
