/**
 * 全物品制造浏览器前端模块级缓存：市场树、角色列表、查询结果 LRU 与 UI 浏览状态记忆。
 */

import type { MfgCategoryOption, MfgResp, MfgTreeNode } from "../types";

const TREE_TTL_MS = 10 * 60 * 1000;
const CHARS_TTL_MS = 5 * 60 * 1000;
const RESULTS_TTL_MS = 5 * 60 * 1000;
const RESULTS_MAX_ENTRIES = 30;

interface CacheEntry<T> {
  ts: number;
  value: T;
}

export interface MfgMarketTreeCacheValue {
  nodes: MfgTreeNode[];
  categories: MfgCategoryOption[];
}

export interface MfgQueryCacheParams {
  q: string;
  group_id: number | null;
  category: string;
  stock_filter: string;
  sales_filter: string;
  min_margin: number | null;
  limit: number;
  fetch_all: boolean;
  hub: string;
  char_name: string;
  tax: number;
  bp_me: number;
  bp_te: number;
  price_type_mat: string;
  price_type_prod: string;
}

export interface MfgUiState {
  selectedTreeId: number | null;
  selectedTreeName: string;
  expandedIds: number[];
  scrollTop: number;
}

let treeCache: CacheEntry<MfgMarketTreeCacheValue> | null = null;
let charsCache: CacheEntry<string[]> | null = null;
const resultsLru = new Map<string, CacheEntry<MfgResp>>();

let uiState: MfgUiState = {
  selectedTreeId: null,
  selectedTreeName: "",
  expandedIds: [],
  scrollTop: 0,
};

function isFresh(entry: CacheEntry<unknown> | null | undefined, ttlMs: number): boolean {
  return Boolean(entry && Date.now() - entry.ts < ttlMs);
}

/** 构造覆盖全部影响结果参数的规范化稳定缓存 Key。 */
export function buildMfgQueryCacheKey(params: MfgQueryCacheParams): string {
  return JSON.stringify([
    params.q.trim(),
    params.group_id ?? null,
    params.category,
    params.stock_filter,
    params.sales_filter,
    params.min_margin !== null && Number.isFinite(params.min_margin) ? params.min_margin : null,
    params.limit,
    Boolean(params.fetch_all),
    params.hub,
    params.char_name,
    params.tax,
    params.bp_me,
    params.bp_te,
    params.price_type_mat,
    params.price_type_prod,
  ]);
}

/** 读取未过期的市场分类树缓存。 */
export function getCachedMfgTree(): MfgMarketTreeCacheValue | null {
  if (!isFresh(treeCache, TREE_TTL_MS)) {
    treeCache = null;
    return null;
  }
  return treeCache!.value;
}

/** 写入市场分类树缓存。 */
export function setCachedMfgTree(value: MfgMarketTreeCacheValue): void {
  treeCache = { ts: Date.now(), value };
}

/** 读取未过期的角色列表缓存。 */
export function getCachedMfgChars(): string[] | null {
  if (!isFresh(charsCache, CHARS_TTL_MS)) {
    charsCache = null;
    return null;
  }
  return charsCache!.value;
}

/** 写入角色列表缓存。 */
export function setCachedMfgChars(names: string[]): void {
  charsCache = { ts: Date.now(), value: [...names] };
}

/** 读取查询结果 LRU 缓存并刷新最近使用顺序；过期或未命中返回 null。 */
export function getCachedMfgResults(key: string): MfgResp | null {
  const entry = resultsLru.get(key);
  if (!entry) return null;
  if (!isFresh(entry, RESULTS_TTL_MS)) {
    resultsLru.delete(key);
    return null;
  }
  resultsLru.delete(key);
  resultsLru.set(key, entry);
  return entry.value;
}

/** 写入查询结果 LRU 缓存并在超过上限时淘汰最久未用条目。 */
export function setCachedMfgResults(key: string, value: MfgResp): void {
  if (resultsLru.has(key)) resultsLru.delete(key);
  resultsLru.set(key, { ts: Date.now(), value });
  while (resultsLru.size > RESULTS_MAX_ENTRIES) {
    const oldestKey = resultsLru.keys().next().value;
    if (oldestKey === undefined) break;
    resultsLru.delete(oldestKey);
  }
}

/** 读取上次记忆的树选择与滚动状态。 */
export function getMfgUiState(): MfgUiState {
  return { ...uiState, expandedIds: [...uiState.expandedIds] };
}

/** 更新记忆的树选择、展开节点或滚动位置。 */
export function patchMfgUiState(patch: Partial<MfgUiState>): void {
  uiState = { ...uiState, ...patch };
}

/**
 * 按作用域清理前端缓存。
 * @param scope all=清空树/角色/结果，results=仅清空结果，chars=清空角色与结果。
 */
export function invalidateMfgCache(scope: "all" | "results" | "chars" = "all"): void {
  if (scope === "results") {
    resultsLru.clear();
    return;
  }
  if (scope === "chars") {
    charsCache = null;
    resultsLru.clear();
    return;
  }
  treeCache = null;
  charsCache = null;
  resultsLru.clear();
}

/** 仅用于单元测试重置模块级缓存与 UI 记忆。 */
export function resetMfgCacheForTest(): void {
  invalidateMfgCache("all");
  uiState = {
    selectedTreeId: null,
    selectedTreeName: "",
    expandedIds: [],
    scrollTop: 0,
  };
}
