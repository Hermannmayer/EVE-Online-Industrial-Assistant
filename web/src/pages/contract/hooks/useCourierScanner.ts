/**
 * 公开跑快递子标签核心状态与请求 Hook：管理起终点偏好、扫描筛选、路径规划、智能派单与主单模式。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";
import type { ManagedSystem } from "../components/CourierSystemManagerModal";
import type { RoutePlanResp } from "../components/CourierTimelinePanel";
import {
  STORAGE_AVOID_KEY,
  STORAGE_PREFS_KEY,
  STORAGE_START_KEY,
  STORAGE_WHITELIST_KEY,
  buildCourierScanParams,
  buildRouteConstraintPayload,
  chainToRoutePlan,
  loadManagedList,
  loadStartSystem,
  resolveCourierPrefs,
  saveToStorage,
  type CorridorInfo,
  type CourierChain,
  type CourierContractRow,
  type DispatchPrefs,
  type NearbyAddition,
  type ResolvedCourierPrefs,
} from "../components/courierTypesAndPrefs";

export function useCourierScanner(charName: string) {
  const pushToast = useShellStore((s) => s.pushToast);
  const { t } = useTranslation();
  const courierTick = useShellStore((s) => s.eventVersion.courier_contracts_updated || 0);
  const prevTick = useRef(courierTick);

  const [startSystem, setStartSystem] = useState<ManagedSystem>(() => loadStartSystem());
  const [prefs, setPrefs] = useState<ResolvedCourierPrefs>(() => resolveCourierPrefs());
  const [locatingChar, setLocatingChar] = useState(false);
  const [avoidList, setAvoidList] = useState<ManagedSystem[]>(() =>
    loadManagedList(STORAGE_AVOID_KEY)
  );
  const [whitelistList, setWhitelistList] = useState<ManagedSystem[]>(() =>
    loadManagedList(STORAGE_WHITELIST_KEY)
  );
  const [managerOpen, setManagerOpen] = useState(false);
  const [keyword, setKeyword] = useState("");
  const [maxApproachJumps, setMaxApproachJumps] = useState<number>(() => {
    const raw = window.localStorage.getItem("eve_courier_max_approach_v2");
    const n = raw === null ? Number.NaN : Number(raw);
    return Number.isFinite(n) ? n : -1;
  });
  const [minHoursLeft, setMinHoursLeft] = useState<number>(() => {
    const n = Number(window.localStorage.getItem("eve_courier_min_hours_v1") ?? "0");
    return Number.isFinite(n) && n > 0 ? n : 0;
  });
  const [syncingCourier, setSyncingCourier] = useState(false);
  const autoLocatedRef = useRef(false);
  const hadSavedStartRef = useRef<boolean>(window.localStorage.getItem(STORAGE_START_KEY) !== null);
  const startPickedRef = useRef(false);
  const hasDispatchedRef = useRef(false);
  const recomputeRef = useRef<() => void>(() => {});
  const rowsReadyRef = useRef(false);
  const dispatchReqRef = useRef(0);
  const planReqRef = useRef(0);
  const anchorReqRef = useRef(0);
  const locateReqRef = useRef(0);

  const [rows, setRows] = useState<CourierContractRow[]>([]);
  const [corridor, setCorridor] = useState<CorridorInfo | null>(null);
  const [totalMatched, setTotalMatched] = useState(0);
  const [elapsedMs, setElapsedMs] = useState(0);
  const [loading, setLoading] = useState(false);

  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [plan, setPlan] = useState<RoutePlanResp | null>(null);
  const [planning, setPlanning] = useState(false);

  const [chains, setChains] = useState<CourierChain[]>([]);
  const [chainsElapsedMs, setChainsElapsedMs] = useState(0);
  const [activeChainId, setActiveChainId] = useState<string | null>(null);
  const [recommending, setRecommending] = useState(false);

  const [anchorContractId, setAnchorContractId] = useState<number | null>(null);
  const [nearbyAdditions, setNearbyAdditions] = useState<NearbyAddition[]>([]);
  const [findingNearby, setFindingNearby] = useState(false);

  const {
    destSystem,
    returnToStart,
    direction,
    npcOnly,
    routeMode,
    shortcutMaxKills,
    avoidGank,
    shipCap,
    maxCol,
    maxDetourJumps,
    corridorOnly,
    sortBy,
    dispatchPrefs,
  } = prefs;
  const updatePref = useCallback(
    <K extends keyof ResolvedCourierPrefs>(key: K, val: ResolvedCourierPrefs[K]) => {
      setPrefs((prev) => ({ ...prev, [key]: val }));
    },
    []
  );
  const handleDispatchPrefsChange = useCallback((updater: React.SetStateAction<DispatchPrefs>) => {
    setPrefs((prev) => ({
      ...prev,
      dispatchPrefs: typeof updater === "function" ? updater(prev.dispatchPrefs) : updater,
    }));
  }, []);

  const hasDest = destSystem !== null;
  const tableGrid = hasDest
    ? "grid grid-cols-[32px_minmax(145px,1.7fr)_minmax(145px,1.7fr)_54px_68px_64px_64px_70px_54px_76px_62px]"
    : "grid grid-cols-[32px_minmax(150px,1.8fr)_minmax(150px,1.8fr)_58px_68px_68px_72px_58px_78px_62px]";

  useEffect(() => saveToStorage(STORAGE_AVOID_KEY, avoidList), [avoidList]);
  useEffect(() => saveToStorage(STORAGE_WHITELIST_KEY, whitelistList), [whitelistList]);
  useEffect(() => saveToStorage(STORAGE_START_KEY, startSystem), [startSystem]);
  useEffect(() => saveToStorage(STORAGE_PREFS_KEY, prefs), [prefs]);
  useEffect(() => saveToStorage("eve_courier_max_approach_v2", maxApproachJumps), [maxApproachJumps]);
  useEffect(() => saveToStorage("eve_courier_min_hours_v1", minHoursLeft), [minHoursLeft]);

  const avoidIds = useMemo(() => avoidList.map((s) => s.system_id), [avoidList]);
  const whitelistIds = useMemo(() => whitelistList.map((s) => s.system_id), [whitelistList]);
  const nearbyMap = useMemo(() => {
    const map = new Map<number, NearbyAddition>();
    for (const item of nearbyAdditions) map.set(item.contract_id, item);
    return map;
  }, [nearbyAdditions]);

  const scanAbortRef = useRef<AbortController | null>(null);
  const scanReqIdRef = useRef(0);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const virtualizer = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => 46,
    overscan: 12,
  });

  const loadScan = useCallback(async () => {
    scanAbortRef.current?.abort();
    const ctrl = new AbortController();
    scanAbortRef.current = ctrl;
    const reqId = ++scanReqIdRef.current;
    setLoading(true);
    const params = buildCourierScanParams({
      npcOnly, routeMode, avoidGank, shortcutMaxKills, startSystemId: startSystem.system_id,
      shipCap, maxCol, sortBy, destSystemId: destSystem?.system_id ?? null, direction,
      maxDetourJumps, maxApproachJumps: maxApproachJumps >= 0 ? maxApproachJumps : null,
      minHoursLeft: minHoursLeft > 0 ? minHoursLeft : null, corridorOnly, regionId: 0,
      regionIds: [], avoidIds, whitelistIds, keyword,
    });
    try {
      const res = await apiGet<{
        total_matched: number;
        elapsed_ms: number;
        corridor?: CorridorInfo | null;
        items: CourierContractRow[];
      }>(`/api/commerce/contracts/courier/scan?${params.toString()}`, { signal: ctrl.signal });
      if (ctrl.signal.aborted || reqId !== scanReqIdRef.current) return;
      setRows(res.items || []);
      setCorridor(destSystem ? (res.corridor ?? null) : null);
      setTotalMatched(res.total_matched || 0);
      setElapsedMs(res.elapsed_ms || 0);
    } catch (err) {
      if (ctrl.signal.aborted || reqId !== scanReqIdRef.current) return;
      pushToast(t("contract.courierx.loadFailed"), String(err), "error");
    } finally {
      if (!ctrl.signal.aborted && reqId === scanReqIdRef.current) setLoading(false);
    }
  }, [
    npcOnly, routeMode, avoidGank, shortcutMaxKills, startSystem.system_id, destSystem,
    direction, maxDetourJumps, maxApproachJumps, minHoursLeft, corridorOnly, shipCap,
    maxCol, avoidIds, whitelistIds, keyword, sortBy, pushToast, t,
  ]);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadScan(), 150);
    return () => window.clearTimeout(timer);
  }, [loadScan]);

  useEffect(() => {
    return () => {
      scanReqIdRef.current += 1;
      scanAbortRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (prevTick.current === courierTick) return;
    prevTick.current = courierTick;
    void loadScan();
  }, [courierTick, loadScan]);

  useEffect(() => {
    if (autoLocatedRef.current) return;
    autoLocatedRef.current = true;
    if (hadSavedStartRef.current) return;
    const reqId = ++locateReqRef.current;
    const params = new URLSearchParams();
    if (charName.trim()) params.set("char_name", charName.trim());
    void apiGet<{
      ok: boolean;
      solar_system_id?: number;
      solar_system_name?: string;
      security?: number;
    }>(`/api/commerce/contracts/courier/character-location?${params.toString()}`)
      .then((res) => {
        if (startPickedRef.current || reqId !== locateReqRef.current) return;
        if (res.ok && res.solar_system_id && res.solar_system_name) {
          setStartSystem({
            system_id: res.solar_system_id,
            name: res.solar_system_name,
            security: res.security ?? 0,
          });
        }
      })
      .catch(() => {
        // 首次静默定位失败时保持当前默认星系
      });
  }, [charName]);

  useEffect(() => {
    if (!rowsReadyRef.current) {
      rowsReadyRef.current = true;
      return;
    }
    const alive = new Set(rows.map((r) => r.contract_id));
    setSelectedIds((prev) => {
      const next = prev.filter((id) => alive.has(id));
      return next.length === prev.length ? prev : next;
    });
    recomputeRef.current();
  }, [rows]);

  useEffect(() => {
    if (!hasDispatchedRef.current) return;
    const timer = window.setTimeout(() => recomputeRef.current(), 250);
    return () => window.clearTimeout(timer);
  }, [dispatchPrefs]);

  const swapStartDest = () => {
    if (!destSystem) return;
    const prevStart = startSystem;
    setStartSystem(destSystem);
    updatePref("destSystem", prevStart);
  };

  const readCharLocation = async () => {
    const reqId = ++locateReqRef.current;
    setLocatingChar(true);
    try {
      const params = new URLSearchParams();
      if (charName.trim()) params.set("char_name", charName.trim());
      const res = await apiGet<{
        ok: boolean;
        solar_system_id?: number;
        solar_system_name?: string;
        security?: number;
        message?: string;
      }>(`/api/commerce/contracts/courier/character-location?${params.toString()}`);
      if (reqId !== locateReqRef.current) return;
      if (res.ok && res.solar_system_id && res.solar_system_name) {
        startPickedRef.current = true;
        setStartSystem({
          system_id: res.solar_system_id,
          name: res.solar_system_name,
          security: res.security ?? 0,
        });
        pushToast(
          t("contract.courierx.locationLoaded"),
          `${res.solar_system_name} (${(res.security ?? 0).toFixed(1)})`,
          "success"
        );
      } else {
        pushToast(t("contract.courierx.locationFailed"), res.message || "", "warning");
      }
    } catch (err) {
      pushToast(t("contract.courierx.locationFailed"), String(err), "error");
    } finally {
      if (reqId === locateReqRef.current) setLocatingChar(false);
    }
  };

  const toggleSelect = (cid: number) => {
    setSelectedIds((prev) => {
      if (prev.includes(cid)) return prev.filter((x) => x !== cid);
      if (prev.length >= 20) {
        pushToast(t("contract.courierx.limitTitle"), t("contract.courierx.limitDesc"), "warning");
        return prev;
      }
      return [...prev, cid];
    });
  };

  const routeConstraintPayload = buildRouteConstraintPayload({
    startSystemId: startSystem.system_id,
    destSystemId: destSystem?.system_id ?? null,
    shipCap,
    maxCol,
    routeMode,
    avoidGank,
    avoidIds,
    whitelistIds,
    shortcutMaxKills,
  });

  const planRoute = async (overrideIds?: number[], silent = false) => {
    const ids = overrideIds ?? selectedIds;
    const chosen = rows.filter((r) => ids.includes(r.contract_id));
    const reqId = ++planReqRef.current;
    if (chosen.length === 0) {
      if (silent) setPlan(null);
      else pushToast(t("contract.courierx.selectPromptTitle"), t("contract.courierx.selectPromptDesc"), "info");
      return;
    }
    setPlanning(true);
    if (!silent) setActiveChainId(null);
    try {
      const res = await apiSend<RoutePlanResp>("POST", "/api/commerce/contracts/courier/plan-route", {
        ...routeConstraintPayload,
        contracts: chosen,
      });
      if (reqId !== planReqRef.current) return;
      setPlan(res);
      if (res.unfeasible && !silent) {
        pushToast(t("contract.courierx.routeUnfeasible"), res.reason || "", "warning");
      }
    } catch (err) {
      if (reqId !== planReqRef.current) return;
      if (!silent) pushToast(t("contract.courierx.planFailed"), String(err), "error");
    } finally {
      if (reqId === planReqRef.current) setPlanning(false);
    }
  };

  const selectChain = (chain: CourierChain, elapsedOverride?: number) => {
    setActiveChainId(chain.chain_id);
    setSelectedIds(chain.contract_ids.slice(0, 20));
    setPlan(chainToRoutePlan(chain, routeMode, elapsedOverride ?? chainsElapsedMs));
  };

  const runSmartDispatch = async (silent = false) => {
    const reqId = ++dispatchReqRef.current;
    hasDispatchedRef.current = true;
    setRecommending(true);
    if (!silent) {
      setAnchorContractId(null);
      setNearbyAdditions([]);
    }
    try {
      const res = await apiSend<{ chains: CourierChain[]; elapsed_ms: number }>(
        "POST",
        "/api/commerce/contracts/courier/recommend-chains",
        {
          ...routeConstraintPayload,
          use_full_pool: true,
          npc_only: npcOnly,
          min_hours_left: minHoursLeft > 0 ? minHoursLeft : null,
          max_approach_jumps: maxApproachJumps >= 0 ? maxApproachJumps : null,
          return_to_start: returnToStart && !destSystem,
          corridor_only: corridorOnly,
          q: keyword,
          max_chains: 5,
          strategy: dispatchPrefs.strategy,
          max_total_jumps: dispatchPrefs.maxTotalJumps,
          max_detour_jumps: maxDetourJumps,
          min_reward_isk: Math.max(0, dispatchPrefs.minRewardM) * 1_000_000,
          max_contracts_per_chain: dispatchPrefs.maxContracts,
        }
      );
      if (reqId !== dispatchReqRef.current) return;
      const list = res.chains || [];
      const ms = res.elapsed_ms || 0;
      setChains(list);
      setChainsElapsedMs(ms);
      if (list.length === 0) {
        if (!silent) {
          pushToast(t("contract.courierx.noChainsTitle"), t("contract.courierx.noChainsDesc"), "info");
        } else if (activeChainId !== null) {
          setActiveChainId(null);
          setPlan(null);
          setSelectedIds([]);
        }
      } else if (!silent) {
        selectChain(list[0]!, ms);
        pushToast(
          t("contract.courierx.dispatchDone"),
          t("contract.courierx.dispatchDoneDesc", { count: list.length, ms }),
          "success"
        );
      } else if (activeChainId !== null) {
        selectChain(list[0]!, ms);
      }
    } catch (err) {
      if (reqId !== dispatchReqRef.current) return;
      if (!silent) pushToast(t("contract.courierx.dispatchFailed"), String(err), "error");
    } finally {
      if (reqId === dispatchReqRef.current) setRecommending(false);
    }
  };

  const enterAnchorMode = async (contractId: number, silent = false) => {
    const reqId = ++anchorReqRef.current;
    setFindingNearby(true);
    setAnchorContractId(contractId);
    if (!silent) {
      setChains([]);
      setActiveChainId(null);
      setSelectedIds((prev) => (prev.includes(contractId) ? prev : [contractId]));
    }
    try {
      const res = await apiSend<{
        base_plan?: RoutePlanResp;
        nearby_additions?: NearbyAddition[];
        elapsed_ms?: number;
      }>("POST", "/api/commerce/contracts/courier/recommend-chains", {
        ...routeConstraintPayload,
        candidates: rows,
        anchor_contract_id: contractId,
        strategy: dispatchPrefs.strategy,
        max_total_jumps: dispatchPrefs.maxTotalJumps,
        max_detour_jumps: maxDetourJumps,
        min_reward_isk: Math.max(0, dispatchPrefs.minRewardM) * 1_000_000,
      });
      if (reqId !== anchorReqRef.current) return;
      const additions = res.nearby_additions || [];
      setNearbyAdditions(additions);
      if (res.base_plan) setPlan(res.base_plan);
      if (!silent) {
        pushToast(
          t("contract.courierx.anchorModeEntered"),
          t("contract.courierx.anchorModeDesc", { id: contractId, count: additions.length }),
          "info"
        );
      }
    } catch (err) {
      if (reqId !== anchorReqRef.current) return;
      if (!silent) pushToast(t("contract.courierx.nearbyFailed"), String(err), "error");
    } finally {
      if (reqId === anchorReqRef.current) setFindingNearby(false);
    }
  };

  recomputeRef.current = () => {
    if (anchorContractId !== null) {
      if (rows.some((r) => r.contract_id === anchorContractId)) {
        void enterAnchorMode(anchorContractId, true);
      } else {
        setAnchorContractId(null);
        setNearbyAdditions([]);
      }
      return;
    }
    if (hasDispatchedRef.current && (chains.length > 0 || activeChainId !== null)) {
      void runSmartDispatch(true);
      return;
    }
    if (plan && selectedIds.length > 0) {
      void planRoute(undefined, true);
    }
  };

  const handleSyncCourier = async () => {
    setSyncingCourier(true);
    try {
      await apiSend("POST", "/api/commerce/contracts/courier/sync");
      pushToast(t("contract.courierx.syncStarted"), "", "info");
    } catch (err) {
      pushToast(t("contract.courierx.syncFailed"), String(err), "error");
    } finally {
      setSyncingCourier(false);
    }
  };

  const exitAnchorMode = () => {
    setAnchorContractId(null);
    setNearbyAdditions([]);
  };

  const addNearbyToPlan = (contractId: number) => {
    if (selectedIds.includes(contractId)) return;
    if (selectedIds.length >= 20) {
      pushToast(t("contract.courierx.limitTitle"), t("contract.courierx.limitDesc"), "warning");
      return;
    }
    const next = [...selectedIds, contractId];
    setSelectedIds(next);
    void planRoute(next);
  };

  return {
    startSystem, setStartSystem,
    prefs, setPrefs, updatePref, handleDispatchPrefsChange,
    locatingChar,
    avoidList, setAvoidList,
    whitelistList, setWhitelistList,
    managerOpen, setManagerOpen,
    keyword, setKeyword,
    maxApproachJumps, setMaxApproachJumps,
    minHoursLeft, setMinHoursLeft,
    syncingCourier,
    startPickedRef,
    rows, corridor, totalMatched, elapsedMs, loading,
    selectedIds, plan, setPlan, planning,
    chains, chainsElapsedMs, activeChainId, setActiveChainId, recommending,
    anchorContractId, nearbyAdditions, findingNearby, nearbyMap,
    hasDest, tableGrid, scrollRef, virtualizer,
    loadScan, swapStartDest, readCharLocation, toggleSelect,
    planRoute, selectChain, runSmartDispatch, enterAnchorMode,
    handleSyncCourier, exitAnchorMode, addNearbyToPlan,
  };
}
