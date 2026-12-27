/**
 * 合同页「公开跑快递」子标签面板：起点→目的地主干线顺路单、全量持久化、三档路线模式、自定义智能派单与时间轴。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { apiGet, apiSend, fmtNum } from "../../../lib/api";
import {
  RhineBadge,
  RhineButton,
  RhineSearchField,
  RhineSelect,
} from "../../../components/ui/RhineControls";
import { useShellStore } from "../../../stores/useShellStore";
import { CourierSystemManagerModal, type ManagedSystem } from "./CourierSystemManagerModal";
import {
  CourierTimelinePanel,
  type LowsecSystemInfo,
  type RoutePlanResp,
  type RouteStep,
} from "./CourierTimelinePanel";

type RouteMode = "highsec" | "safe_shortcut" | "shortest";
type DispatchStrategy = "balanced" | "corridor" | "roundtrip" | "quick";

interface DispatchPrefs {
  strategy: DispatchStrategy;
  maxContracts: number;
  maxTotalJumps: number;
  minRewardM: number;
}

interface CourierPrefs {
  shipCap?: number;
  maxCol?: number;
  routeMode?: RouteMode;
  shortcutMaxKills?: number;
  npcOnly?: boolean;
  avoidGank?: boolean;
  destSystem?: ManagedSystem | null;
  maxDetourJumps?: number;
  corridorOnly?: boolean;
  sortBy?: string;
  dispatchPrefs?: Partial<DispatchPrefs>;
}

interface CorridorInfo {
  start_system_id: number;
  start_system_name: string;
  dest_system_id: number;
  dest_system_name: string;
  route_mode: RouteMode;
  corridor_jumps: number | null;
  highsec_jumps: number | null;
  shortcut_saved_jumps?: number | null;
  max_detour_jumps?: number;
}

interface CourierContractRow {
  contract_id: number;
  region_id: number;
  title: string;
  reward: number;
  collateral: number;
  volume: number;
  days_to_complete: number;
  start_location_id: number;
  end_location_id: number;
  start_name: string;
  end_name: string;
  start_system_id: number;
  end_system_id: number;
  start_system_name: string;
  end_system_name: string;
  start_security: number;
  end_security: number;
  start_is_structure: boolean;
  end_is_structure: boolean;
  jumps: number | null;
  approach_jumps: number | null;
  detour_jumps?: number | null;
  isk_per_detour_jump?: number | null;
  highsec_jumps: number | null;
  shortcut_saved_jumps: number | null;
  isk_per_jump: number;
  isk_per_m3_jump: number;
  high_risk_systems: { system_id: number; name: string; ship_kills: number }[];
  lowsec_systems: LowsecSystemInfo[];
  risk_flags: string[];
}

interface CourierChain {
  chain_id: string;
  chain_type: "roundtrip" | "oneway";
  contract_ids: number[];
  contracts: CourierContractRow[];
  approach_jumps: number;
  total_jumps: number;
  highsec_total_jumps?: number | null;
  shortcut_saved_jumps?: number | null;
  total_reward: number;
  isk_per_jump: number;
  peak_volume_m3: number;
  peak_collateral_isk: number;
  lowsec_systems: LowsecSystemInfo[];
  steps: RouteStep[];
  solver_mode: string;
  strategy_label?: string;
  summary?: string;
}

interface NearbyAddition {
  contract_id: number;
  start_system_name: string;
  end_system_name: string;
  reward: number;
  volume: number;
  collateral: number;
  extra_jumps: number;
  marginal_isk_per_jump: number;
  risk_flags: string[];
}

interface SystemSearchItem {
  solar_system_id: number;
  name: string;
  region_name: string;
  security: number;
  ship_kills: number;
  pod_kills: number;
}

export interface CourierTabPaneProps {
  regionId: number;
  regionIds?: number[];
  charName?: string;
}

const STORAGE_AVOID_KEY = "eve_courier_avoid_systems_v1";
const STORAGE_WHITELIST_KEY = "eve_courier_whitelist_systems_v1";
const STORAGE_START_KEY = "eve_courier_start_system_v1";
const STORAGE_PREFS_KEY = "eve_courier_prefs_v1";
const DEFAULT_START_SYSTEM: ManagedSystem = { system_id: 30000142, name: "Jita", security: 0.9 };

const DEFAULT_DISPATCH_PREFS: DispatchPrefs = {
  strategy: "balanced",
  maxContracts: 6,
  maxTotalJumps: 0,
  minRewardM: 0,
};

const SHIP_PRESETS: { label: string; cap: number }[] = [
  { label: "偷运 10k", cap: 10_000 },
  { label: "深空 62.5k", cap: 62_500 },
  { label: "货舰 350k", cap: 350_000 },
];

const ROUTE_MODES: { value: RouteMode; label: string }[] = [
  { value: "highsec", label: "纯高安" },
  { value: "safe_shortcut", label: "安全近道" },
  { value: "shortest", label: "最短路径" },
];

const STRATEGY_OPTIONS: { value: DispatchStrategy; label: string }[] = [
  { value: "balanced", label: "综合最优" },
  { value: "corridor", label: "沿途顺路带货" },
  { value: "roundtrip", label: "往返不空车" },
  { value: "quick", label: "短途快跑" },
];

const ROUTE_MODE_LABEL: Record<RouteMode, string> = {
  highsec: "纯高安",
  safe_shortcut: "安全近道",
  shortest: "最短路径",
};

const SORT_OPTIONS = [
  { value: "isk_per_jump", label: "按 ISK/跳" },
  { value: "total_isk_per_jump", label: "按总 ISK/跳" },
  { value: "approach_jumps", label: "离我最近" },
  { value: "detour_jumps", label: "绕路最少" },
  { value: "isk_per_detour_jump", label: "按 ISK/绕路跳" },
  { value: "reward", label: "按报酬" },
  { value: "isk_per_m3_jump", label: "按 ISK/(m³·跳)" },
  { value: "jumps", label: "按跳数升序" },
];

function isManagedSystem(value: unknown): value is ManagedSystem {
  if (!value || typeof value !== "object") return false;
  const item = value as Record<string, unknown>;
  return (
    typeof item.system_id === "number" &&
    typeof item.name === "string" &&
    typeof item.security === "number"
  );
}

function loadManagedList(key: string): ManagedSystem[] {
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(isManagedSystem);
  } catch {
    return [];
  }
}

function loadStartSystem(): ManagedSystem {
  try {
    const raw = window.localStorage.getItem(STORAGE_START_KEY);
    if (!raw) return DEFAULT_START_SYSTEM;
    const parsed = JSON.parse(raw);
    if (isManagedSystem(parsed)) return parsed;
  } catch {
    // 忽略损坏缓存，回退默认值
  }
  return DEFAULT_START_SYSTEM;
}

function loadCourierPrefs(): CourierPrefs {
  try {
    const raw = window.localStorage.getItem(STORAGE_PREFS_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") return {};
    return parsed as CourierPrefs;
  } catch {
    return {};
  }
}

function getSecurityTone(security: number): "green" | "yellow" | "red" {
  if (security >= 0.45) return "green";
  if (security > 0.0) return "yellow";
  return "red";
}

interface SystemPickerDropdownProps {
  label: string;
  system: ManagedSystem | null;
  placeholder: string;
  clearable?: boolean;
  onSelect: (sys: ManagedSystem) => void;
  onClear?: () => void;
}

const SystemPickerDropdown: React.FC<SystemPickerDropdownProps> = ({
  label,
  system,
  placeholder,
  clearable = false,
  onSelect,
  onClear,
}) => {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SystemSearchItem[]>([]);
  const [searching, setSearching] = useState(false);
  const ref = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onDocClick = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onDocKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDocClick);
    document.addEventListener("keydown", onDocKey);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      document.removeEventListener("keydown", onDocKey);
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const q = query.trim();
    if (!q) {
      setResults([]);
      return;
    }
    let active = true;
    const t = window.setTimeout(() => {
      setSearching(true);
      void apiGet<{ items: SystemSearchItem[] }>(
        `/api/commerce/contracts/courier/systems/search?q=${encodeURIComponent(q)}&limit=15`
      )
        .then((res) => {
          if (active) setResults(res.items || []);
        })
        .catch(() => {
          if (active) setResults([]);
        })
        .finally(() => {
          if (active) setSearching(false);
        });
    }, 200);
    return () => {
      active = false;
      window.clearTimeout(t);
    };
  }, [open, query]);

  return (
    <div ref={ref} className="relative flex items-center gap-1">
      <span className="text-[var(--text-secondary)]">{label}</span>
      <div className="inline-flex items-center">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className={`inline-flex items-center gap-1.5 px-2 py-0.5 border border-[var(--border)] bg-[var(--bg-surface-light)] hover:bg-[var(--bg-hover)] cursor-pointer min-w-[112px] max-w-[160px] justify-between ${
            clearable && system ? "rounded-l-[2px] border-r-0" : "rounded-[2px]"
          }`}
        >
          {system ? (
            <>
              <span className="font-medium truncate">{system.name}</span>
              <RhineBadge tone={getSecurityTone(system.security)}>
                {system.security.toFixed(1)}
              </RhineBadge>
            </>
          ) : (
            <span className="text-[var(--text-secondary)] truncate">{placeholder}</span>
          )}
        </button>
        {clearable && system && onClear && (
          <button
            type="button"
            title={`清空${label}`}
            aria-label={`清空${label}`}
            onClick={onClear}
            className="px-1.5 py-0.5 h-full rounded-r-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] hover:bg-[var(--bg-hover)] text-[var(--text-secondary)] hover:text-[var(--accent-red)] cursor-pointer"
          >
            ×
          </button>
        )}
      </div>
      {open && (
        <div className="absolute left-0 top-full mt-1 z-50 w-[260px] border border-[var(--border)] bg-[var(--bg-elevated)] rounded-[2px] shadow-2xl p-1.5 space-y-1.5">
          <RhineSearchField
            value={query}
            onChange={setQuery}
            placeholder={`输入星系名切换${label}…`}
            className="w-full"
          />
          <div className="max-h-[200px] overflow-auto divide-y divide-[var(--border)]/40">
            {searching ? (
              <div className="p-2 text-center text-[var(--text-secondary)]">搜索中…</div>
            ) : query.trim() && results.length === 0 ? (
              <div className="p-2 text-center text-[var(--text-secondary)]">无匹配星系</div>
            ) : !query.trim() ? (
              <div className="p-2 text-center text-[var(--text-secondary)]">输入关键词检索{label}星系</div>
            ) : (
              results.map((sys) => (
                <button
                  key={sys.solar_system_id}
                  type="button"
                  onClick={() => {
                    onSelect({
                      system_id: sys.solar_system_id,
                      name: sys.name,
                      security: sys.security,
                    });
                    setOpen(false);
                    setQuery("");
                  }}
                  className="w-full flex items-center justify-between px-2 py-1 text-left hover:bg-[var(--bg-hover)] cursor-pointer"
                >
                  <div className="min-w-0">
                    <div className="font-medium truncate">{sys.name}</div>
                    <div className="text-[10px] text-[var(--text-secondary)] truncate">
                      {sys.region_name}
                    </div>
                  </div>
                  <RhineBadge tone={getSecurityTone(sys.security)}>
                    {sys.security.toFixed(1)}
                  </RhineBadge>
                </button>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
};

export const CourierTabPane: React.FC<CourierTabPaneProps> = ({
  regionId,
  regionIds,
  charName = "",
}) => {
  const pushToast = useShellStore((s) => s.pushToast);
  const courierTick = useShellStore((s) => s.eventVersion.courier_contracts_updated || 0);
  const prevTick = useRef(courierTick);

  const initialPrefs = useMemo(() => loadCourierPrefs(), []);

  const [startSystem, setStartSystem] = useState<ManagedSystem>(() => loadStartSystem());
  const [destSystem, setDestSystem] = useState<ManagedSystem | null>(() =>
    isManagedSystem(initialPrefs.destSystem) ? initialPrefs.destSystem : null
  );
  const [locatingChar, setLocatingChar] = useState(false);

  const [avoidList, setAvoidList] = useState<ManagedSystem[]>(() => loadManagedList(STORAGE_AVOID_KEY));
  const [whitelistList, setWhitelistList] = useState<ManagedSystem[]>(() =>
    loadManagedList(STORAGE_WHITELIST_KEY)
  );
  const [managerOpen, setManagerOpen] = useState(false);

  const [npcOnly, setNpcOnly] = useState<boolean>(
    typeof initialPrefs.npcOnly === "boolean" ? initialPrefs.npcOnly : true
  );
  const [routeMode, setRouteMode] = useState<RouteMode>(() =>
    initialPrefs.routeMode === "safe_shortcut" || initialPrefs.routeMode === "shortest"
      ? initialPrefs.routeMode
      : "highsec"
  );
  const [shortcutMaxKills, setShortcutMaxKills] = useState<number>(() =>
    typeof initialPrefs.shortcutMaxKills === "number" ? initialPrefs.shortcutMaxKills : 1
  );
  const [avoidGank, setAvoidGank] = useState<boolean>(
    typeof initialPrefs.avoidGank === "boolean" ? initialPrefs.avoidGank : true
  );
  const [shipCap, setShipCap] = useState<number>(() =>
    typeof initialPrefs.shipCap === "number" && initialPrefs.shipCap >= 100
      ? initialPrefs.shipCap
      : 62_500
  );
  const [maxCol, setMaxCol] = useState<number>(() =>
    typeof initialPrefs.maxCol === "number" && initialPrefs.maxCol >= 10_000_000
      ? initialPrefs.maxCol
      : 1_500_000_000
  );
  const [maxDetourJumps, setMaxDetourJumps] = useState<number>(() =>
    typeof initialPrefs.maxDetourJumps === "number" && initialPrefs.maxDetourJumps >= 0
      ? initialPrefs.maxDetourJumps
      : 3
  );
  const [corridorOnly, setCorridorOnly] = useState<boolean>(
    typeof initialPrefs.corridorOnly === "boolean" ? initialPrefs.corridorOnly : false
  );
  const [keyword, setKeyword] = useState("");
  const [sortBy, setSortBy] = useState<string>(() =>
    typeof initialPrefs.sortBy === "string" && initialPrefs.sortBy
      ? initialPrefs.sortBy
      : "isk_per_jump"
  );

  const [dispatchPrefs, setDispatchPrefs] = useState<DispatchPrefs>(() => {
    const p = initialPrefs.dispatchPrefs;
    const strategy: DispatchStrategy =
      p?.strategy === "corridor" || p?.strategy === "roundtrip" || p?.strategy === "quick"
        ? p.strategy
        : DEFAULT_DISPATCH_PREFS.strategy;
    return {
      strategy,
      maxContracts:
        typeof p?.maxContracts === "number"
          ? Math.min(10, Math.max(1, Math.round(p.maxContracts)))
          : DEFAULT_DISPATCH_PREFS.maxContracts,
      maxTotalJumps:
        typeof p?.maxTotalJumps === "number"
          ? Math.max(0, Math.round(p.maxTotalJumps))
          : DEFAULT_DISPATCH_PREFS.maxTotalJumps,
      minRewardM:
        typeof p?.minRewardM === "number"
          ? Math.max(0, p.minRewardM)
          : DEFAULT_DISPATCH_PREFS.minRewardM,
    };
  });
  const [dispatchMenuOpen, setDispatchMenuOpen] = useState(false);
  const dispatchMenuRef = useRef<HTMLDivElement | null>(null);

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

  const hasDest = destSystem !== null;
  const tableGrid = hasDest
    ? "grid grid-cols-[32px_minmax(145px,1.7fr)_minmax(145px,1.7fr)_54px_68px_64px_64px_70px_54px_76px_62px]"
    : "grid grid-cols-[32px_minmax(150px,1.8fr)_minmax(150px,1.8fr)_58px_68px_68px_72px_58px_78px_62px]";

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_AVOID_KEY, JSON.stringify(avoidList));
    } catch {
      // 忽略 localStorage 配额异常
    }
  }, [avoidList]);

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_WHITELIST_KEY, JSON.stringify(whitelistList));
    } catch {
      // 忽略 localStorage 配额异常
    }
  }, [whitelistList]);

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_START_KEY, JSON.stringify(startSystem));
    } catch {
      // 忽略 localStorage 配额异常
    }
  }, [startSystem]);

  useEffect(() => {
    const payload: CourierPrefs = {
      shipCap,
      maxCol,
      routeMode,
      shortcutMaxKills,
      npcOnly,
      avoidGank,
      destSystem,
      maxDetourJumps,
      corridorOnly,
      sortBy,
      dispatchPrefs,
    };
    try {
      window.localStorage.setItem(STORAGE_PREFS_KEY, JSON.stringify(payload));
    } catch {
      // 忽略 localStorage 配额异常
    }
  }, [
    shipCap,
    maxCol,
    routeMode,
    shortcutMaxKills,
    npcOnly,
    avoidGank,
    destSystem,
    maxDetourJumps,
    corridorOnly,
    sortBy,
    dispatchPrefs,
  ]);

  useEffect(() => {
    if (!dispatchMenuOpen) return;
    const onDocClick = (e: MouseEvent) => {
      if (dispatchMenuRef.current && !dispatchMenuRef.current.contains(e.target as Node)) {
        setDispatchMenuOpen(false);
      }
    };
    const onDocKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setDispatchMenuOpen(false);
    };
    document.addEventListener("mousedown", onDocClick);
    document.addEventListener("keydown", onDocKey);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      document.removeEventListener("keydown", onDocKey);
    };
  }, [dispatchMenuOpen]);

  const avoidIds = useMemo(() => avoidList.map((s) => s.system_id), [avoidList]);
  const whitelistIds = useMemo(() => whitelistList.map((s) => s.system_id), [whitelistList]);
  const nearbyMap = useMemo(() => {
    const map = new Map<number, NearbyAddition>();
    for (const item of nearbyAdditions) {
      map.set(item.contract_id, item);
    }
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
    const params = new URLSearchParams({
      npc_only: String(npcOnly),
      route_mode: routeMode,
      avoid_gank_systems: String(avoidGank),
      shortcut_max_kills: String(shortcutMaxKills),
      start_system_id: String(startSystem.system_id),
      max_volume_m3: String(shipCap),
      max_collateral_isk: String(maxCol),
      sort_by: sortBy,
      limit: "500",
    });
    if (destSystem) {
      params.set("dest_system_id", String(destSystem.system_id));
      params.set("max_detour_jumps", String(maxDetourJumps));
      if (corridorOnly) params.set("corridor_only", "true");
    }
    if (regionIds && regionIds.length > 0) {
      params.set("region_ids", regionIds.join(","));
    } else if (regionId > 0) {
      params.set("region_id", String(regionId));
    }
    if (avoidIds.length > 0) params.set("avoid_systems", avoidIds.join(","));
    if (whitelistIds.length > 0) params.set("safe_whitelist", whitelistIds.join(","));
    if (keyword.trim()) params.set("q", keyword.trim());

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
    regionId,
    regionIds,
    npcOnly,
    routeMode,
    avoidGank,
    shortcutMaxKills,
    startSystem.system_id,
    destSystem,
    maxDetourJumps,
    corridorOnly,
    shipCap,
    maxCol,
    avoidIds,
    whitelistIds,
    keyword,
    sortBy,
    pushToast,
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

  const swapStartDest = () => {
    if (!destSystem) return;
    const prevStart = startSystem;
    setStartSystem(destSystem);
    setDestSystem(prevStart);
  };

  const readCharLocation = async () => {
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
      if (res.ok && res.solar_system_id && res.solar_system_name) {
        setStartSystem({
          system_id: res.solar_system_id,
          name: res.solar_system_name,
          security: res.security ?? 0,
        });
        pushToast("已读取角色位置", `${res.solar_system_name} (${(res.security ?? 0).toFixed(1)})`, "success");
      } else {
        pushToast("读取角色位置失败", res.message || "请确认角色已在线并授权", "warning");
      }
    } catch (err) {
      pushToast("读取角色位置失败", String(err), "error");
    } finally {
      setLocatingChar(false);
    }
  };

  const toggleSelect = (cid: number) => {
    setSelectedIds((prev) => {
      if (prev.includes(cid)) return prev.filter((x) => x !== cid);
      if (prev.length >= 10) {
        pushToast("已达上限", "单次拼车最多选择 10 笔合同", "warning");
        return prev;
      }
      return [...prev, cid];
    });
  };

  const planRoute = async (overrideIds?: number[]) => {
    const ids = overrideIds ?? selectedIds;
    const chosen = rows.filter((r) => ids.includes(r.contract_id));
    if (chosen.length === 0) {
      pushToast("请选择合同", "请先勾选 1~10 笔快递合同", "info");
      return;
    }
    setPlanning(true);
    setActiveChainId(null);
    try {
      const res = await apiSend<RoutePlanResp>("POST", "/api/commerce/contracts/courier/plan-route", {
        start_system_id: startSystem.system_id,
        dest_system_id: destSystem?.system_id ?? null,
        contracts: chosen,
        ship_capacity_m3: shipCap,
        max_collateral_isk: maxCol,
        route_mode: routeMode,
        avoid_gank_systems: avoidGank,
        avoid_systems: avoidIds,
        safe_whitelist: whitelistIds,
        shortcut_max_kills: shortcutMaxKills,
      });
      setPlan(res);
      if (res.unfeasible) {
        pushToast("路线不可行", res.reason || "超出船型容量或安全约束", "warning");
      }
    } catch (err) {
      pushToast("规划失败", String(err), "error");
    } finally {
      setPlanning(false);
    }
  };

  const selectChain = (chain: CourierChain) => {
    setActiveChainId(chain.chain_id);
    setSelectedIds(chain.contract_ids.slice(0, 10));
    setPlan({
      steps: chain.steps || [],
      total_jumps: chain.total_jumps,
      naive_jumps: chain.total_jumps,
      saved_jumps: 0,
      highsec_total_jumps: chain.highsec_total_jumps,
      shortcut_saved_jumps: chain.shortcut_saved_jumps,
      route_mode: routeMode,
      total_reward: chain.total_reward,
      isk_per_jump: chain.isk_per_jump,
      peak_volume_m3: chain.peak_volume_m3,
      peak_collateral_isk: chain.peak_collateral_isk,
      high_risk_systems: [],
      lowsec_systems: chain.lowsec_systems || [],
      solver_mode: chain.solver_mode,
      elapsed_ms: chainsElapsedMs,
      chain_type: chain.chain_type,
    });
  };

  const runSmartDispatch = async () => {
    setRecommending(true);
    setDispatchMenuOpen(false);
    setAnchorContractId(null);
    setNearbyAdditions([]);
    try {
      const res = await apiSend<{ chains: CourierChain[]; elapsed_ms: number }>(
        "POST",
        "/api/commerce/contracts/courier/recommend-chains",
        {
          start_system_id: startSystem.system_id,
          dest_system_id: destSystem?.system_id ?? null,
          candidates: rows,
          ship_capacity_m3: shipCap,
          max_collateral_isk: maxCol,
          route_mode: routeMode,
          avoid_gank_systems: avoidGank,
          avoid_systems: avoidIds,
          safe_whitelist: whitelistIds,
          shortcut_max_kills: shortcutMaxKills,
          max_chains: 5,
          strategy: dispatchPrefs.strategy,
          max_total_jumps: dispatchPrefs.maxTotalJumps,
          max_detour_jumps: maxDetourJumps,
          min_reward_isk: Math.max(0, dispatchPrefs.minRewardM) * 1_000_000,
          max_contracts_per_chain: dispatchPrefs.maxContracts,
        }
      );
      const list = res.chains || [];
      setChains(list);
      setChainsElapsedMs(res.elapsed_ms || 0);
      if (list.length === 0) {
        pushToast("暂无推荐链", "当前筛选条件下未找到可行的智能派单方案", "info");
      } else {
        selectChain(list[0]!);
        pushToast("智能派单完成", `生成 ${list.length} 条推荐方案 (${res.elapsed_ms}ms)`, "success");
      }
    } catch (err) {
      pushToast("智能派单失败", String(err), "error");
    } finally {
      setRecommending(false);
    }
  };

  const enterAnchorMode = async (contractId: number) => {
    setFindingNearby(true);
    setAnchorContractId(contractId);
    setChains([]);
    setActiveChainId(null);
    setSelectedIds((prev) => (prev.includes(contractId) ? prev : [contractId]));
    try {
      const res = await apiSend<{
        base_plan?: RoutePlanResp;
        nearby_additions?: NearbyAddition[];
        elapsed_ms?: number;
      }>("POST", "/api/commerce/contracts/courier/recommend-chains", {
        start_system_id: startSystem.system_id,
        dest_system_id: destSystem?.system_id ?? null,
        candidates: rows,
        ship_capacity_m3: shipCap,
        max_collateral_isk: maxCol,
        route_mode: routeMode,
        avoid_gank_systems: avoidGank,
        avoid_systems: avoidIds,
        safe_whitelist: whitelistIds,
        shortcut_max_kills: shortcutMaxKills,
        anchor_contract_id: contractId,
      });
      const additions = res.nearby_additions || [];
      setNearbyAdditions(additions);
      if (res.base_plan) setPlan(res.base_plan);
      pushToast("已进入主单模式", `合同 #${contractId} 找到 ${additions.length} 笔顺路单`, "info");
    } catch (err) {
      pushToast("查找顺路单失败", String(err), "error");
    } finally {
      setFindingNearby(false);
    }
  };

  const exitAnchorMode = () => {
    setAnchorContractId(null);
    setNearbyAdditions([]);
  };

  const addNearbyToPlan = (contractId: number) => {
    if (selectedIds.includes(contractId)) return;
    if (selectedIds.length >= 10) {
      pushToast("已达上限", "单次拼车最多选择 10 笔合同", "warning");
      return;
    }
    const next = [...selectedIds, contractId];
    setSelectedIds(next);
    void planRoute(next);
  };

  return (
    <div className="flex-1 min-h-0 flex flex-col gap-2 px-3 pb-2 text-[var(--text-primary)]">
      {/* 顶部两行紧凑莱茵控制台 */}
      <div className="flex flex-col gap-1.5 p-2 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] shrink-0 text-[11px]">
        {/* 第一行：起点 ⇄ 目的地 + 读角色位置 + 船型预设 + 舱容/抵押 */}
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <div className="flex items-center gap-2 flex-wrap">
            <SystemPickerDropdown
              label="起点"
              system={startSystem}
              placeholder="选择起点"
              onSelect={setStartSystem}
            />
            <RhineButton size="compact" onClick={() => void readCharLocation()} disabled={locatingChar}>
              {locatingChar ? "读取中…" : "读角色位置"}
            </RhineButton>

            <button
              type="button"
              onClick={swapStartDest}
              disabled={!destSystem}
              title="互换起点与目的地"
              aria-label="互换起点与目的地"
              className="px-1.5 py-0.5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] hover:bg-[var(--bg-hover)] hover:border-[var(--primary)]/60 text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
            >
              ⇄
            </button>

            <SystemPickerDropdown
              label="目的地"
              system={destSystem}
              placeholder="不限方向"
              clearable
              onSelect={setDestSystem}
              onClear={() => setDestSystem(null)}
            />

            {/* 船型预设 */}
            <div className="flex items-center gap-1">
              {SHIP_PRESETS.map((preset) => {
                const active = shipCap === preset.cap;
                return (
                  <button
                    key={preset.label}
                    type="button"
                    onClick={() => setShipCap(preset.cap)}
                    className={`px-1.5 py-0.5 rounded-[2px] border text-[10px] cursor-pointer ${
                      active
                        ? "border-[var(--accent-cyan)] bg-[var(--accent-cyan)]/15 text-[var(--accent-cyan)] font-semibold"
                        : "border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                    }`}
                  >
                    {preset.label}
                  </button>
                );
              })}
            </div>

            <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
              <span>舱容m³</span>
              <input
                type="number"
                value={shipCap}
                onChange={(e) => setShipCap(Math.max(100, Number(e.target.value) || 62500))}
                className="w-20 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
              />
            </label>
            <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
              <span>抵押上限M</span>
              <input
                type="number"
                value={Math.round(maxCol / 1_000_000)}
                onChange={(e) => setMaxCol(Math.max(10, Number(e.target.value) || 1500) * 1_000_000)}
                className="w-16 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
              />
            </label>
          </div>
        </div>

        {/* 主干线提示条（仅当设置了目的地时显示） */}
        {destSystem && (
          <div className="flex items-center justify-between gap-2 flex-wrap px-2 py-1 rounded-[2px] border border-[var(--accent-cyan)]/40 bg-[var(--accent-cyan)]/8 text-[11px]">
            <div className="flex items-center gap-2 flex-wrap">
              <RhineBadge tone="cyan">主干线</RhineBadge>
              <span>
                主干线 <b>{corridor?.start_system_name ?? startSystem.name}</b> →{" "}
                <b>{corridor?.dest_system_name ?? destSystem.name}</b>：
                {ROUTE_MODE_LABEL[corridor?.route_mode ?? routeMode]}{" "}
                <b className="tabular-nums">{corridor?.corridor_jumps ?? "—"}</b> 跳
                {typeof corridor?.highsec_jumps === "number" && (
                  <span className="text-[var(--text-secondary)]">
                    （纯高安 <span className="tabular-nums">{corridor.highsec_jumps}</span> 跳）
                  </span>
                )}
                {" · "}以下列出允许绕路 ≤ <b className="tabular-nums">{maxDetourJumps}</b> 跳的顺路快递
              </span>
            </div>
            <div className="flex items-center gap-2">
              <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
                <span>绕路≤</span>
                <input
                  type="number"
                  min={0}
                  max={30}
                  value={maxDetourJumps}
                  onChange={(e) => setMaxDetourJumps(Math.max(0, Number(e.target.value) || 0))}
                  className="w-11 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
                />
                <span>跳</span>
              </label>
              <label className="inline-flex items-center gap-1 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={corridorOnly}
                  onChange={(e) => setCorridorOnly(e.target.checked)}
                  className="accent-[var(--primary)]"
                />
                <span>仅看沿途顺路</span>
              </label>
            </div>
          </div>
        )}

        {/* 第二行：三档路线模式 + 规避管理 + 筛选排序 + 智能派单/设置 + 规划所选 */}
        <div className="flex items-center justify-between gap-2 flex-wrap border-t border-[var(--border)]/50 pt-1.5">
          <div className="flex items-center gap-2 flex-wrap">
            <div className="inline-flex rounded-[2px] border border-[var(--border)] overflow-hidden">
              {ROUTE_MODES.map((m) => {
                const active = routeMode === m.value;
                return (
                  <button
                    key={m.value}
                    type="button"
                    onClick={() => setRouteMode(m.value)}
                    className={`px-2 py-0.5 text-[10px] cursor-pointer transition-colors ${
                      active
                        ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                        : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                    }`}
                  >
                    {m.label}
                  </button>
                );
              })}
            </div>
            {routeMode === "safe_shortcut" && (
              <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
                <span>近道击杀≤</span>
                <input
                  type="number"
                  min={0}
                  max={50}
                  value={shortcutMaxKills}
                  onChange={(e) => setShortcutMaxKills(Math.max(0, Number(e.target.value) || 0))}
                  className="w-11 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
                />
              </label>
            )}

            <button
              type="button"
              onClick={() => setManagerOpen(true)}
              className="px-2 py-0.5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] hover:bg-[var(--bg-hover)] text-[10px] cursor-pointer"
            >
              规避/白名单管理 (黑{avoidList.length}/白{whitelistList.length})
            </button>

            <label className="inline-flex items-center gap-1 cursor-pointer">
              <input
                type="checkbox"
                checked={npcOnly}
                onChange={(e) => setNpcOnly(e.target.checked)}
                className="accent-[var(--primary)]"
              />
              <span>仅NPC站</span>
            </label>
            <label className="inline-flex items-center gap-1 cursor-pointer">
              <input
                type="checkbox"
                checked={avoidGank}
                onChange={(e) => setAvoidGank(e.target.checked)}
                className="accent-[var(--primary)]"
              />
              <span>避高损(≥5)</span>
            </label>
          </div>

          <div className="flex items-center gap-1.5 flex-wrap">
            <RhineSelect
              size="compact"
              ariaLabel="排序方式"
              value={sortBy}
              onChange={setSortBy}
              options={SORT_OPTIONS}
              className="min-w-[116px]"
            />
            <RhineSearchField
              value={keyword}
              onChange={setKeyword}
              onSubmit={() => void loadScan()}
              placeholder="搜星系/空间站/合同ID"
              className="w-[150px]"
            />

            <div ref={dispatchMenuRef} className="relative inline-flex items-center gap-1">
              <RhineButton
                size="compact"
                variant="primary"
                onClick={() => void runSmartDispatch()}
                disabled={recommending}
              >
                {recommending ? "派单计算中…" : "一键智能派单"}
              </RhineButton>
              <RhineButton
                size="compact"
                onClick={() => setDispatchMenuOpen((v) => !v)}
                aria-expanded={dispatchMenuOpen}
                aria-label="派单设置"
              >
                ⚙ 派单设置
              </RhineButton>

              {dispatchMenuOpen && (
                <div className="absolute right-0 top-full mt-1 z-50 w-[280px] p-2.5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-elevated)] shadow-2xl space-y-2 text-[11px]">
                  <div className="flex items-center justify-between border-b border-[var(--border)]/70 pb-1">
                    <span className="font-semibold text-[var(--text-primary)]">智能派单参数</span>
                    <button
                      type="button"
                      onClick={() => {
                        setDispatchPrefs(DEFAULT_DISPATCH_PREFS);
                        setMaxDetourJumps(3);
                      }}
                      className="text-[10px] text-[var(--text-secondary)] hover:text-[var(--primary)] cursor-pointer"
                    >
                      重置默认
                    </button>
                  </div>

                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[var(--text-secondary)] shrink-0">派单策略</span>
                    <RhineSelect
                      size="compact"
                      ariaLabel="派单策略"
                      value={dispatchPrefs.strategy}
                      onChange={(val) =>
                        setDispatchPrefs((prev) => ({ ...prev, strategy: val as DispatchStrategy }))
                      }
                      options={STRATEGY_OPTIONS}
                      className="w-[148px]"
                    />
                  </div>

                  <label className="flex items-center justify-between gap-2">
                    <span className="text-[var(--text-secondary)]">单链最多拼单数</span>
                    <input
                      type="number"
                      min={1}
                      max={10}
                      value={dispatchPrefs.maxContracts}
                      onChange={(e) =>
                        setDispatchPrefs((prev) => ({
                          ...prev,
                          maxContracts: Math.min(10, Math.max(1, Number(e.target.value) || 1)),
                        }))
                      }
                      className="w-20 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums text-[var(--text-primary)]"
                    />
                  </label>

                  <label className="flex items-center justify-between gap-2">
                    <span className="text-[var(--text-secondary)]">总跳数上限 (0=不限)</span>
                    <input
                      type="number"
                      min={0}
                      max={200}
                      value={dispatchPrefs.maxTotalJumps}
                      onChange={(e) =>
                        setDispatchPrefs((prev) => ({
                          ...prev,
                          maxTotalJumps: Math.max(0, Number(e.target.value) || 0),
                        }))
                      }
                      className="w-20 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums text-[var(--text-primary)]"
                    />
                  </label>

                  <label className="flex items-center justify-between gap-2">
                    <span className="text-[var(--text-secondary)]">单笔最低报酬 (M ISK)</span>
                    <input
                      type="number"
                      min={0}
                      step={0.5}
                      value={dispatchPrefs.minRewardM}
                      onChange={(e) =>
                        setDispatchPrefs((prev) => ({
                          ...prev,
                          minRewardM: Math.max(0, Number(e.target.value) || 0),
                        }))
                      }
                      className="w-20 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums text-[var(--text-primary)]"
                    />
                  </label>

                  <label className="flex items-center justify-between gap-2">
                    <span className="text-[var(--text-secondary)]">最大允许绕路跳数</span>
                    <input
                      type="number"
                      min={0}
                      max={30}
                      value={maxDetourJumps}
                      onChange={(e) => setMaxDetourJumps(Math.max(0, Number(e.target.value) || 0))}
                      className="w-20 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums text-[var(--text-primary)]"
                    />
                  </label>

                  <div className="pt-1 border-t border-[var(--border)]/60 flex justify-end gap-1.5">
                    <RhineButton size="compact" onClick={() => setDispatchMenuOpen(false)}>
                      关闭
                    </RhineButton>
                    <RhineButton
                      size="compact"
                      variant="primary"
                      onClick={() => void runSmartDispatch()}
                      disabled={recommending}
                    >
                      立即派单
                    </RhineButton>
                  </div>
                </div>
              )}
            </div>

            <RhineButton
              size="compact"
              onClick={() => void planRoute()}
              disabled={planning || selectedIds.length === 0}
            >
              规划所选 ({selectedIds.length}/10)
            </RhineButton>
          </div>
        </div>
      </div>

      {/* 推荐方案卡片条 */}
      {chains.length > 0 && (
        <div className="flex items-stretch gap-2 overflow-x-auto pb-0.5 shrink-0">
          {chains.map((chain) => {
            const isActive = activeChainId === chain.chain_id;
            const shortcutSaved = chain.shortcut_saved_jumps ?? 0;
            return (
              <button
                key={chain.chain_id}
                type="button"
                onClick={() => selectChain(chain)}
                className={`min-w-[240px] max-w-[300px] text-left p-2 rounded-[2px] border cursor-pointer transition-colors shrink-0 ${
                  isActive
                    ? "border-[var(--primary)] bg-[var(--primary)]/12 ring-1 ring-[var(--primary)]/40"
                    : "border-[var(--border)] bg-[var(--bg-surface)] hover:bg-[var(--bg-hover)]"
                }`}
              >
                <div className="flex items-center justify-between gap-1 mb-1">
                  <div className="flex items-center gap-1 flex-wrap">
                    <RhineBadge tone={chain.chain_type === "roundtrip" ? "green" : "cyan"}>
                      {chain.chain_type === "roundtrip" ? "往返链" : "顺路链"}
                    </RhineBadge>
                    {chain.strategy_label && (
                      <RhineBadge tone="primary">{chain.strategy_label}</RhineBadge>
                    )}
                    <span className="text-[11px] font-semibold">{chain.contract_ids.length} 单</span>
                  </div>
                  {isActive ? (
                    <RhineBadge tone="green">已采用</RhineBadge>
                  ) : shortcutSaved > 0 ? (
                    <RhineBadge tone="green">省 {shortcutSaved} 跳</RhineBadge>
                  ) : null}
                </div>
                <div className="flex items-center justify-between text-[11px] tabular-nums">
                  <span className="text-[var(--accent-green)] font-semibold">
                    {fmtNum(chain.total_reward / 1_000_000, 2)}M
                  </span>
                  <span className="text-[var(--text-secondary)]">{chain.total_jumps} 跳</span>
                  <span className="text-[var(--accent-cyan)] font-semibold">
                    {fmtNum(chain.isk_per_jump, 0)}/跳
                  </span>
                </div>
                {chain.summary && (
                  <div className="mt-1 text-[10px] text-[var(--text-secondary)] leading-snug line-clamp-2">
                    {chain.summary}
                  </div>
                )}
                {!isActive && (
                  <div className="mt-1 text-[10px] text-[var(--primary)] font-medium">
                    点击采用此方案
                  </div>
                )}
                {chain.lowsec_systems && chain.lowsec_systems.length > 0 && (
                  <div className="mt-1 text-[10px] text-[var(--accent-yellow)] truncate">
                    ⚠ 含低安/00 ({chain.lowsec_systems.length})
                  </div>
                )}
              </button>
            );
          })}
        </div>
      )}

      {/* 主表 + 美团外卖式时间轴面板 */}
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
                {loading ? "正在读取本地快照…" : "暂无公开快递合同，请点击顶部「数据同步中心」同步公开合同"}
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
                          <span
                            className="text-[var(--accent-yellow)] ml-0.5"
                            title="途经低安/00或高危星系"
                          >
                            ⚠
                          </span>
                        )}
                      </div>
                      <div className="text-right font-semibold text-[var(--accent-cyan)]">
                        {fmtNum(row.isk_per_jump, 0)}
                      </div>
                      <div className="text-center">
                        {nearby ? (
                          <button
                            type="button"
                            onClick={() => addNearbyToPlan(row.contract_id)}
                            className="text-[10px] px-1.5 py-0.5 rounded-[2px] bg-[var(--accent-green)]/20 border border-[var(--accent-green)]/60 text-[var(--accent-green)] hover:bg-[var(--accent-green)]/30 cursor-pointer"
                          >
                            加入拼单
                          </button>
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
            <span>
              匹配 {totalMatched} 笔 · 读取耗时 {elapsedMs}ms · 起点 {startSystem.name}
              {destSystem ? ` → ${destSystem.name}` : ""}
            </span>
            {chainsElapsedMs > 0 && chains.length > 0 && (
              <span>智能派单耗时 {chainsElapsedMs}ms</span>
            )}
          </div>
        </div>

        {/* 右侧美团外卖骑手式时间轴面板 */}
        {plan && (
          <CourierTimelinePanel
            plan={plan}
            startSystemName={startSystem.name}
            shipCap={shipCap}
            maxCol={maxCol}
            charName={charName}
            onClose={() => {
              setPlan(null);
              setActiveChainId(null);
            }}
          />
        )}
      </div>

      {/* 规避黑名单 / 信任近道白名单二级弹窗 */}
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
