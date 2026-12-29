/**
 * 合同页「公开跑快递」子标签面板：起点→目的地主干线顺路单、全量持久化、三档路线模式、自定义智能派单与时间轴。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend, fmtNum } from "../../../lib/api";
import { RhineBadge, RhineButton } from "../../../components/ui/RhineControls";
import { useShellStore } from "../../../stores/useShellStore";
import { CourierChainStrip } from "./CourierChainStrip";
import { CourierControlBar } from "./CourierControlBar";
import { CourierSystemManagerModal, type ManagedSystem } from "./CourierSystemManagerModal";
import { CourierTimelinePanel, type RoutePlanResp } from "./CourierTimelinePanel";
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
} from "./courierTypesAndPrefs";

export interface CourierTabPaneProps {
  regionId: number;
  regionIds?: number[];
  charName?: string;
  charOptions?: string[];
  onChangeChar?: (v: string) => void;
}

export const CourierTabPane: React.FC<CourierTabPaneProps> = ({
  regionId: _regionId,
  regionIds: _regionIds,
  charName = "",
  charOptions,
  onChangeChar,
}) => {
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
      pushToast("读取公开快递失败", String(err), "error");
    } finally {
      if (!ctrl.signal.aborted && reqId === scanReqIdRef.current) setLoading(false);
    }
  }, [
    npcOnly, routeMode, avoidGank, shortcutMaxKills, startSystem.system_id, destSystem,
    direction, maxDetourJumps, maxApproachJumps, minHoursLeft, corridorOnly, shipCap,
    maxCol, avoidIds, whitelistIds, keyword, sortBy, pushToast,
  ]);

  useEffect(() => {
    const t = window.setTimeout(() => void loadScan(), 150);
    return () => window.clearTimeout(t);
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
          "已读取角色位置",
          `${res.solar_system_name} (${(res.security ?? 0).toFixed(1)})`,
          "success"
        );
      } else {
        pushToast("读取角色位置失败", res.message || "请确认角色已在线并授权", "warning");
      }
    } catch (err) {
      pushToast("读取角色位置失败", String(err), "error");
    } finally {
      if (reqId === locateReqRef.current) setLocatingChar(false);
    }
  };

  const toggleSelect = (cid: number) => {
    setSelectedIds((prev) => {
      if (prev.includes(cid)) return prev.filter((x) => x !== cid);
      if (prev.length >= 20) {
        pushToast("已达上限", "单次拼车最多选择 20 笔合同", "warning");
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
      else pushToast("请选择合同", "请先勾选 1~10 笔快递合同", "info");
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
        pushToast("路线不可行", res.reason || "超出船型容量或安全约束", "warning");
      }
    } catch (err) {
      if (reqId !== planReqRef.current) return;
      if (!silent) pushToast("规划失败", String(err), "error");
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
          pushToast("暂无推荐链", "当前筛选条件下未找到可行的智能派单方案", "info");
        } else if (activeChainId !== null) {
          setActiveChainId(null);
          setPlan(null);
          setSelectedIds([]);
        }
      } else if (!silent) {
        selectChain(list[0]!, ms);
        pushToast("智能派单完成", `生成 ${list.length} 条推荐方案 (${ms}ms)`, "success");
      } else if (activeChainId !== null) {
        selectChain(list[0]!, ms);
      }
    } catch (err) {
      if (reqId !== dispatchReqRef.current) return;
      if (!silent) pushToast("智能派单失败", String(err), "error");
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
        pushToast("已进入主单模式", `合同 #${contractId} 找到 ${additions.length} 笔顺路单`, "info");
      }
    } catch (err) {
      if (reqId !== anchorReqRef.current) return;
      if (!silent) pushToast("查找顺路单失败", String(err), "error");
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
      pushToast("已达上限", "单次拼车最多选择 20 笔合同", "warning");
      return;
    }
    const next = [...selectedIds, contractId];
    setSelectedIds(next);
    void planRoute(next);
  };

  return (
    <div className="flex-1 min-h-0 flex flex-col gap-2 px-3 pb-2 text-[var(--text-primary)]">
      <CourierControlBar
        startSystem={startSystem} destSystem={destSystem} returnToStart={returnToStart}
        direction={direction} locatingChar={locatingChar} shipCap={shipCap} maxCol={maxCol}
        maxApproachJumps={maxApproachJumps} minHoursLeft={minHoursLeft} corridor={corridor}
        maxDetourJumps={maxDetourJumps} corridorOnly={corridorOnly} routeMode={routeMode}
        shortcutMaxKills={shortcutMaxKills} avoidCount={avoidList.length}
        whitelistCount={whitelistList.length} npcOnly={npcOnly} avoidGank={avoidGank}
        sortBy={sortBy} keyword={keyword} dispatchPrefs={dispatchPrefs}
        recommending={recommending} planning={planning} selectedCount={selectedIds.length}
        onSelectStart={(s) => { startPickedRef.current = true; setStartSystem(s); }}
        onSelectDest={(v) => setPrefs((p) => ({ ...p, destSystem: v, returnToStart: v ? false : p.returnToStart }))}
        onToggleReturnToStart={() => setPrefs((p) => ({ ...p, destSystem: null, returnToStart: !p.returnToStart }))}
        onChangeDirection={(d) => updatePref("direction", d)}
        onReadCharLocation={() => void readCharLocation()} onSwapStartDest={swapStartDest}
        onChangeShipCap={(v) => updatePref("shipCap", v)} onChangeMaxCol={(v) => updatePref("maxCol", v)}
        onChangeMaxApproachJumps={setMaxApproachJumps} onChangeMinHoursLeft={setMinHoursLeft}
        onChangeMaxDetourJumps={(v) => updatePref("maxDetourJumps", v)}
        onChangeCorridorOnly={(v) => updatePref("corridorOnly", v)}
        onChangeRouteMode={(v) => updatePref("routeMode", v)}
        onChangeShortcutMaxKills={(v) => updatePref("shortcutMaxKills", v)}
        onOpenManager={() => setManagerOpen(true)}
        onChangeNpcOnly={(v) => updatePref("npcOnly", v)}
        onChangeAvoidGank={(v) => updatePref("avoidGank", v)}
        onChangeSortBy={(v) => updatePref("sortBy", v)} onChangeKeyword={setKeyword}
        onSubmitSearch={() => void loadScan()} onChangeDispatchPrefs={handleDispatchPrefsChange}
        onRunSmartDispatch={() => void runSmartDispatch()} onPlanSelected={() => void planRoute()}
        charName={charName} charOptions={charOptions} onChangeChar={onChangeChar}
        onSyncCourier={() => void handleSyncCourier()} syncing={syncingCourier}
      />

      <CourierChainStrip
        chains={chains}
        activeChainId={activeChainId}
        onSelectChain={(chain) => selectChain(chain)}
      />

      <div className="flex-1 min-h-0 flex gap-2">
        <div className="flex-1 min-w-0 flex flex-col border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-hidden">
          {anchorContractId !== null && (
            <div className="flex items-center justify-between px-2.5 py-1.5 bg-[var(--accent-cyan)]/10 border-b border-[var(--accent-cyan)]/40 text-[11px] shrink-0">
              <div className="flex items-center gap-2">
                <RhineBadge tone="cyan">主单模式</RhineBadge>
                <span>
                  合同 #{anchorContractId} ·{" "}
                  {findingNearby ? "正在计算顺路单…" : `已找到 ${nearbyAdditions.length} 笔顺路单`}
                </span>
              </div>
              <RhineButton size="compact" onClick={exitAnchorMode}>
                退出主单
              </RhineButton>
            </div>
          )}

          <div
            className={`${tableGrid} items-center px-2 py-1.5 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[11px] text-[var(--text-secondary)] font-semibold shrink-0`}
          >
            <div />
            <div>起点</div>
            <div>终点</div>
            <div className="text-right">离我</div>
            {hasDest && <div className="text-right">绕路</div>}
            <div className="text-right">体积 m³</div>
            <div className="text-right">抵押</div>
            <div className="text-right">报酬</div>
            <div className="text-right">跳数</div>
            <div className="text-right">ISK/跳</div>
            <div className="text-center">操作</div>
          </div>

          <div ref={scrollRef} className="flex-1 min-h-0 overflow-auto">
            {rows.length === 0 ? (
              <div className="p-8 text-center text-[12px] text-[var(--text-secondary)]">
                {loading
                  ? "正在读取本地快照…"
                  : "暂无公开快递合同，请点击顶部「数据同步中心」同步公开合同"}
              </div>
            ) : (
              <div style={{ height: `${virtualizer.getTotalSize()}px`, position: "relative", width: "100%" }}>
                {virtualizer.getVirtualItems().map((vi) => {
                  const row = rows[vi.index]!;
                  const checked = selectedIds.includes(row.contract_id);
                  const privateBlocked = row.risk_flags.includes("structure_private_403");
                  const isAnchor = anchorContractId === row.contract_id;
                  const nearby = nearbyMap.get(row.contract_id);
                  const shortcutSaved = row.shortcut_saved_jumps ?? 0;
                  const detour = row.detour_jumps;

                  return (
                    <div
                      key={row.contract_id}
                      style={{
                        position: "absolute",
                        top: 0,
                        left: 0,
                        width: "100%",
                        height: `${vi.size}px`,
                        transform: `translateY(${vi.start}px)`,
                      }}
                      className={`${tableGrid} items-center px-2 text-[11px] border-b border-[var(--border)]/35 tabular-nums ${
                        isAnchor
                          ? "bg-[var(--accent-cyan)]/15"
                          : nearby
                            ? "bg-[var(--accent-green)]/10"
                            : checked
                              ? "bg-[var(--row-selected-bg)]"
                              : "hover:bg-[var(--row-hover-bg)]"
                      }`}
                    >
                      <div className="text-center">
                        <input
                          type="checkbox"
                          checked={checked}
                          disabled={privateBlocked}
                          onChange={() => toggleSelect(row.contract_id)}
                          className="cursor-pointer accent-[var(--primary)]"
                        />
                      </div>
                      <div className="min-w-0 pr-1.5">
                        <div className="truncate font-medium">
                          {row.start_is_structure && (
                            <RhineBadge tone={privateBlocked ? "red" : "yellow"}>建筑</RhineBadge>
                          )}{" "}
                          {row.start_name}
                        </div>
                        <div className="text-[10px] text-[var(--text-secondary)] truncate flex items-center gap-1">
                          <span>
                            {row.start_system_name} ({row.start_security.toFixed(1)})
                          </span>
                          {nearby && (
                            <span className="text-[var(--accent-green)] font-semibold">
                              +{nearby.extra_jumps}跳 · 增量{fmtNum(nearby.marginal_isk_per_jump, 0)}/跳
                            </span>
                          )}
                        </div>
                      </div>
                      <div className="min-w-0 pr-1.5">
                        <div className="truncate font-medium">
                          {row.end_is_structure && (
                            <RhineBadge tone={privateBlocked ? "red" : "yellow"}>建筑</RhineBadge>
                          )}{" "}
                          {row.end_name}
                        </div>
                        <div className="text-[10px] text-[var(--text-secondary)] truncate">
                          {row.end_system_name} ({row.end_security.toFixed(1)})
                        </div>
                      </div>
                      <div className="text-right text-[var(--text-secondary)]">
                        {row.approach_jumps ?? "—"}
                      </div>
                      {hasDest && (
                        <div className="text-right">
                          {detour === 0 ? (
                            <RhineBadge tone="green">顺路</RhineBadge>
                          ) : typeof detour === "number" ? (
                            <span className="text-[var(--text-secondary)]">+{detour}跳</span>
                          ) : (
                            <span className="text-[var(--text-secondary)]">—</span>
                          )}
                        </div>
                      )}
                      <div className="text-right">{fmtNum(row.volume, 0)}</div>
                      <div className="text-right">{fmtNum(row.collateral / 1_000_000, 1)}M</div>
                      <div className="text-right text-[var(--accent-green)] font-semibold">
                        {fmtNum(row.reward / 1_000_000, 2)}M
                      </div>
                      <div className="text-right">
                        <span>{row.jumps ?? "—"}</span>
                        {shortcutSaved > 0 && (
                          <span className="text-[var(--accent-green)] text-[10px] ml-0.5">
                            -{shortcutSaved}
                          </span>
                        )}
                        {(row.high_risk_systems.length > 0 || (row.lowsec_systems?.length ?? 0) > 0) && (
                          <span className="text-[var(--accent-yellow)] ml-0.5" title="途经低安/00或高危星系">
                            ⚠
                          </span>
                        )}
                      </div>
                      <div className="text-right font-semibold text-[var(--accent-cyan)]">
                        {fmtNum(row.isk_per_jump, 0)}
                      </div>
                      <div className="text-center">
                        {nearby ? (
                          selectedIds.includes(row.contract_id) ? (
                            <span className="text-[10px] text-[var(--accent-green)]">{t("contract.courierx.added")}</span>
                          ) : (
                            <button
                              type="button"
                              disabled={privateBlocked}
                              onClick={() => addNearbyToPlan(row.contract_id)}
                              className="text-[10px] px-1.5 py-0.5 rounded-[2px] bg-[var(--accent-green)]/20 border border-[var(--accent-green)]/60 text-[var(--accent-green)] hover:bg-[var(--accent-green)]/30 cursor-pointer disabled:opacity-40"
                            >
                              加入拼单
                            </button>
                          )
                        ) : (
                          <button
                            type="button"
                            disabled={privateBlocked}
                            onClick={() => void enterAnchorMode(row.contract_id)}
                            className="text-[10px] px-1.5 py-0.5 rounded-[2px] border border-[var(--border)] hover:border-[var(--accent-cyan)] hover:text-[var(--accent-cyan)] cursor-pointer disabled:opacity-40"
                          >
                            找顺路
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
          <div className="px-2.5 py-1 border-t border-[var(--border)] text-[11px] text-[var(--text-secondary)] tabular-nums shrink-0 flex items-center justify-between">
            <span>匹配 {totalMatched} 笔 · 读取耗时 {elapsedMs}ms · 起点 {startSystem.name}{destSystem ? ` → ${destSystem.name}` : ""}</span>
            {chainsElapsedMs > 0 && chains.length > 0 && <span>智能派单耗时 {chainsElapsedMs}ms</span>}
          </div>
        </div>

        {plan && (
          <CourierTimelinePanel
            plan={plan}
            startSystemName={startSystem.name}
            shipCap={shipCap}
            maxCol={maxCol}
            charName={charName}
            onClose={() => { setPlan(null); setActiveChainId(null); }}
          />
        )}
      </div>

      <CourierSystemManagerModal
        open={managerOpen}
        onClose={() => setManagerOpen(false)}
        avoidSystems={avoidList}
        whitelistSystems={whitelistList}
        onChangeAvoid={setAvoidList}
        onChangeWhitelist={setWhitelistList}
      />
    </div>
  );
};
