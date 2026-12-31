/**
 * 公开跑快递模块的类型定义、常量配置、船型与路线预设及本地持久化与请求参数构建工具。
 */

import type { ManagedSystem } from "./CourierSystemManagerModal";
import type { LowsecSystemInfo, RoutePlanResp, RouteStep } from "./CourierTimelinePanel";

export type RouteMode = "highsec" | "safe_shortcut" | "shortest";
export type DispatchStrategy = "balanced" | "corridor" | "roundtrip" | "quick";
export type CourierDirection = "all" | "outbound" | "inbound";

export interface DispatchPrefs {
  strategy: DispatchStrategy;
  maxContracts: number;
  maxTotalJumps: number;
  minRewardM: number;
}

export interface CourierPrefs {
  shipCap?: number;
  maxCol?: number;
  routeMode?: RouteMode;
  shortcutMaxKills?: number;
  npcOnly?: boolean;
  avoidGank?: boolean;
  destSystem?: ManagedSystem | null;
  returnToStart?: boolean;
  direction?: CourierDirection;
  maxDetourJumps?: number;
  corridorOnly?: boolean;
  sortBy?: string;
  dispatchPrefs?: Partial<DispatchPrefs>;
}

export interface ResolvedCourierPrefs {
  destSystem: ManagedSystem | null;
  returnToStart: boolean;
  direction: CourierDirection;
  npcOnly: boolean;
  routeMode: RouteMode;
  shortcutMaxKills: number;
  avoidGank: boolean;
  shipCap: number;
  maxCol: number;
  maxDetourJumps: number;
  corridorOnly: boolean;
  sortBy: string;
  dispatchPrefs: DispatchPrefs;
}

export interface CorridorInfo {
  start_system_id: number;
  start_system_name: string;
  dest_system_id: number;
  dest_system_name: string;
  route_mode?: RouteMode;
  base_jumps?: number | null;
  highsec_base_jumps?: number | null;
  corridor_jumps?: number | null;
  highsec_jumps?: number | null;
  shortcut_saved_jumps?: number | null;
  max_detour_jumps?: number;
}

export interface CourierContractRow {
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

export interface CourierChain {
  chain_id: string;
  chain_type: "roundtrip" | "oneway";
  contract_ids: number[];
  contracts: CourierContractRow[];
  approach_jumps: number;
  total_jumps: number;
  naive_jumps?: number;
  saved_jumps?: number;
  highsec_total_jumps?: number | null;
  shortcut_saved_jumps?: number | null;
  total_reward: number;
  isk_per_jump: number;
  peak_volume_m3: number;
  peak_collateral_isk: number;
  volume_utilization?: number;
  collateral_utilization?: number;
  collateral_bottleneck?: boolean;
  route_label?: string;
  end_system_name?: string;
  high_risk_systems?: { system_id: number; name: string; ship_kills: number }[];
  lowsec_systems: LowsecSystemInfo[];
  steps: RouteStep[];
  solver_mode: string;
  strategy_label?: string;
  summary?: string;
}

export interface NearbyAddition {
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

export interface SystemSearchItem {
  solar_system_id: number;
  name: string;
  region_name: string;
  security: number;
  ship_kills: number;
  pod_kills: number;
}

export const STORAGE_AVOID_KEY = "eve_courier_avoid_systems_v1";
export const STORAGE_WHITELIST_KEY = "eve_courier_whitelist_systems_v1";
export const STORAGE_START_KEY = "eve_courier_start_system_v1";
export const STORAGE_PREFS_KEY = "eve_courier_prefs_v1";
export const DEFAULT_START_SYSTEM: ManagedSystem = { system_id: 30000142, name: "Jita", security: 0.9 };

export const DEFAULT_DISPATCH_PREFS: DispatchPrefs = {
  strategy: "balanced",
  maxContracts: 12,
  maxTotalJumps: 0,
  minRewardM: 0,
};

export const SHIP_PRESETS: { labelKey: string; cap: number; col: number }[] = [
  { labelKey: "contract.courierx.shipSmuggler", cap: 10_000, col: 1_000_000_000 },
  { labelKey: "contract.courierx.shipDst", cap: 62_500, col: 1_500_000_000 },
  { labelKey: "contract.courierx.shipFreighterTank", cap: 350_000, col: 2_500_000_000 },
  { labelKey: "contract.courierx.shipFreighterExp", cap: 850_000, col: 3_000_000_000 },
];

export const ROUTE_MODES: { value: RouteMode; label: string }[] = [
  { value: "highsec", label: "contract.courierOpts.routeHighsec" },
  { value: "safe_shortcut", label: "contract.courierOpts.routeShortcut" },
  { value: "shortest", label: "contract.courierOpts.routeShortest" },
];

export const STRATEGY_OPTIONS: { value: DispatchStrategy; label: string }[] = [
  { value: "balanced", label: "contract.courierOpts.strategyBalanced" },
  { value: "corridor", label: "contract.courierOpts.strategyCorridor" },
  { value: "roundtrip", label: "contract.courierOpts.strategyRoundtrip" },
  { value: "quick", label: "contract.courierOpts.strategyQuick" },
];

export const ROUTE_MODE_LABEL: Record<RouteMode, string> = {
  highsec: "contract.courierOpts.routeHighsec",
  safe_shortcut: "contract.courierOpts.routeShortcut",
  shortest: "contract.courierOpts.routeShortest",
};

export const SORT_OPTIONS = [
  { value: "isk_per_jump", label: "contract.courierOpts.sortIskPerJump" },
  { value: "total_isk_per_jump", label: "contract.courierOpts.sortTotalIskPerJump" },
  { value: "approach_jumps", label: "contract.courierOpts.sortApproach" },
  { value: "detour_jumps", label: "contract.courierOpts.sortDetour" },
  { value: "isk_per_detour_jump", label: "contract.courierOpts.sortIskPerDetour" },
  { value: "reward", label: "contract.courierOpts.sortReward" },
  { value: "isk_per_m3_jump", label: "contract.courierOpts.sortIskPerM3Jump" },
  { value: "jumps", label: "contract.courierOpts.sortJumpsAsc" },
];

/**
 * 校验未知值是否符合 ManagedSystem 结构。
 */
export function isManagedSystem(value: unknown): value is ManagedSystem {
  if (!value || typeof value !== "object") return false;
  const item = value as Record<string, unknown>;
  return (
    typeof item.system_id === "number" &&
    typeof item.name === "string" &&
    typeof item.security === "number"
  );
}

/**
 * 从 localStorage 读取受管星系列表，解析失败时返回空数组。
 */
export function loadManagedList(key: string): ManagedSystem[] {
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

/**
 * 从 localStorage 读取起点星系，无效或缺失时回退至默认 Jita。
 */
export function loadStartSystem(): ManagedSystem {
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

/**
 * 从 localStorage 读取跑快递筛选与派单偏好。
 */
export function loadCourierPrefs(): CourierPrefs {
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

/**
 * 将缓存偏好解析并归一化为带有默认边界的完整初始状态。
 */
export function resolveCourierPrefs(rawPrefs: CourierPrefs = loadCourierPrefs()): ResolvedCourierPrefs {
  const p = rawPrefs.dispatchPrefs;
  const strategy: DispatchStrategy =
    p?.strategy === "corridor" || p?.strategy === "roundtrip" || p?.strategy === "quick"
      ? p.strategy
      : DEFAULT_DISPATCH_PREFS.strategy;
  return {
    destSystem: isManagedSystem(rawPrefs.destSystem) ? rawPrefs.destSystem : null,
    returnToStart: typeof rawPrefs.returnToStart === "boolean" ? rawPrefs.returnToStart : false,
    direction:
      rawPrefs.direction === "outbound" || rawPrefs.direction === "inbound"
        ? rawPrefs.direction
        : "all",
    npcOnly: typeof rawPrefs.npcOnly === "boolean" ? rawPrefs.npcOnly : true,
    routeMode:
      rawPrefs.routeMode === "safe_shortcut" || rawPrefs.routeMode === "shortest"
        ? rawPrefs.routeMode
        : "highsec",
    shortcutMaxKills:
      typeof rawPrefs.shortcutMaxKills === "number" ? rawPrefs.shortcutMaxKills : 1,
    avoidGank: typeof rawPrefs.avoidGank === "boolean" ? rawPrefs.avoidGank : true,
    shipCap:
      typeof rawPrefs.shipCap === "number" && rawPrefs.shipCap >= 100
        ? rawPrefs.shipCap
        : 62_500,
    maxCol:
      typeof rawPrefs.maxCol === "number" && rawPrefs.maxCol >= 10_000_000
        ? rawPrefs.maxCol
        : 1_500_000_000,
    maxDetourJumps:
      typeof rawPrefs.maxDetourJumps === "number" && rawPrefs.maxDetourJumps >= 0
        ? rawPrefs.maxDetourJumps
        : 3,
    corridorOnly:
      typeof rawPrefs.corridorOnly === "boolean" ? rawPrefs.corridorOnly : false,
    sortBy:
      typeof rawPrefs.sortBy === "string" && rawPrefs.sortBy
        ? rawPrefs.sortBy
        : "total_isk_per_jump",
    dispatchPrefs: {
      strategy,
      maxContracts:
        typeof p?.maxContracts === "number"
          ? Math.min(20, Math.max(1, Math.round(p.maxContracts)))
          : DEFAULT_DISPATCH_PREFS.maxContracts,
      maxTotalJumps:
        typeof p?.maxTotalJumps === "number"
          ? Math.max(0, Math.round(p.maxTotalJumps))
          : DEFAULT_DISPATCH_PREFS.maxTotalJumps,
      minRewardM:
        typeof p?.minRewardM === "number"
          ? Math.max(0, p.minRewardM)
          : DEFAULT_DISPATCH_PREFS.minRewardM,
    },
  };
}

/**
 * 将对象序列化写入 localStorage，静默忽略存储配额异常。
 */
export function saveToStorage(key: string, value: unknown): void {
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // 忽略 localStorage 配额异常
  }
}

/**
 * 根据星系安全等级返回徽标色调。
 */
export function getSecurityTone(security: number): "green" | "yellow" | "red" {
  if (security >= 0.45) return "green";
  if (security > 0.0) return "yellow";
  return "red";
}

/**
 * 构建公开快递扫描接口的查询参数。
 */
export function buildCourierScanParams(opts: {
  npcOnly: boolean;
  routeMode: RouteMode;
  avoidGank: boolean;
  shortcutMaxKills: number;
  startSystemId: number;
  shipCap: number;
  maxCol: number;
  sortBy: string;
  destSystemId: number | null;
  direction?: CourierDirection;
  maxDetourJumps: number;
  maxApproachJumps?: number | null;
  minHoursLeft?: number | null;
  corridorOnly: boolean;
  regionId: number;
  regionIds?: number[];
  avoidIds: number[];
  whitelistIds: number[];
  keyword: string;
}): URLSearchParams {
  const params = new URLSearchParams({
    npc_only: String(opts.npcOnly),
    route_mode: opts.routeMode,
    avoid_gank_systems: String(opts.avoidGank),
    shortcut_max_kills: String(opts.shortcutMaxKills),
    start_system_id: String(opts.startSystemId),
    max_volume_m3: String(opts.shipCap),
    max_collateral_isk: String(opts.maxCol),
    sort_by: opts.sortBy,
    limit: "500",
  });
  if (opts.direction && opts.direction !== "all") {
    params.set("direction", opts.direction);
  }
  if (opts.maxApproachJumps !== undefined && opts.maxApproachJumps !== null && opts.maxApproachJumps >= 0) {
    params.set("max_approach_jumps", String(opts.maxApproachJumps));
  }
  if (opts.minHoursLeft !== undefined && opts.minHoursLeft !== null && opts.minHoursLeft > 0) {
    params.set("min_hours_left", String(opts.minHoursLeft));
  }
  if (opts.destSystemId !== null) {
    params.set("dest_system_id", String(opts.destSystemId));
    params.set("max_detour_jumps", String(opts.maxDetourJumps));
    if (opts.corridorOnly) params.set("corridor_only", "true");
  }
  if (opts.regionIds && opts.regionIds.length > 0) {
    params.set("region_ids", opts.regionIds.join(","));
  } else if (opts.regionId > 0) {
    params.set("region_id", String(opts.regionId));
  }
  if (opts.avoidIds.length > 0) params.set("avoid_systems", opts.avoidIds.join(","));
  if (opts.whitelistIds.length > 0) params.set("safe_whitelist", opts.whitelistIds.join(","));
  if (opts.keyword.trim()) params.set("q", opts.keyword.trim());
  return params;
}

/**
 * 构建路线规划与推荐链接口共用的约束载荷。
 */
export function buildRouteConstraintPayload(opts: {
  startSystemId: number;
  destSystemId: number | null;
  shipCap: number;
  maxCol: number;
  routeMode: RouteMode;
  avoidGank: boolean;
  avoidIds: number[];
  whitelistIds: number[];
  shortcutMaxKills: number;
}) {
  return {
    start_system_id: opts.startSystemId,
    dest_system_id: opts.destSystemId,
    ship_capacity_m3: opts.shipCap,
    max_collateral_isk: opts.maxCol,
    route_mode: opts.routeMode,
    avoid_gank_systems: opts.avoidGank,
    avoid_systems: opts.avoidIds,
    safe_whitelist: opts.whitelistIds,
    shortcut_max_kills: opts.shortcutMaxKills,
  };
}

/**
 * 将智能派单返回的推荐链转换为右侧时间轴面板所需的路线规划对象。
 */
export function chainToRoutePlan(
  chain: CourierChain,
  routeMode: RouteMode,
  elapsedMs: number
): RoutePlanResp {
  return {
    steps: chain.steps || [],
    total_jumps: chain.total_jumps,
    naive_jumps: chain.naive_jumps ?? chain.total_jumps,
    saved_jumps: chain.saved_jumps ?? 0,
    highsec_total_jumps: chain.highsec_total_jumps,
    shortcut_saved_jumps: chain.shortcut_saved_jumps,
    route_mode: routeMode,
    total_reward: chain.total_reward,
    isk_per_jump: chain.isk_per_jump,
    peak_volume_m3: chain.peak_volume_m3,
    peak_collateral_isk: chain.peak_collateral_isk,
    volume_utilization: chain.volume_utilization,
    collateral_utilization: chain.collateral_utilization,
    collateral_bottleneck: chain.collateral_bottleneck,
    route_label: chain.route_label,
    high_risk_systems: chain.high_risk_systems ?? [],
    lowsec_systems: chain.lowsec_systems || [],
    solver_mode: chain.solver_mode,
    elapsed_ms: elapsedMs,
    chain_type: chain.chain_type,
  };
}
