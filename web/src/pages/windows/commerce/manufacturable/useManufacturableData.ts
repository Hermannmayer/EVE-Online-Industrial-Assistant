/** 可制造物品浏览器的查询状态、缓存联动、分类树展开与批量勾选 Hook。 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { apiGet, apiSend } from "../../../../lib/api";
import { fetchCached, STALE_TIME } from "../../../../lib/queryClient";
import i18n from "../../../../i18n";
import { useShellStore } from "../../../../stores/useShellStore";
import {
  DEFAULT_CATEGORIES,
  DEFAULT_SALES_FILTERS,
  DEFAULT_STOCK_FILTERS,
  MFG_SETTINGS_KEY,
  loadMfgPrefs,
} from "../mfgModel";
import {
  buildMfgQueryCacheKey,
  getCachedMfgChars,
  getCachedMfgResults,
  getCachedMfgTree,
  getMfgUiState,
  invalidateMfgCache,
  patchMfgUiState,
  setCachedMfgChars,
  setCachedMfgResults,
  setCachedMfgTree,
} from "./mfgCache";
import type {
  MfgCategoryOption,
  MfgResp,
  MfgRow,
  MfgTreeNode,
  MfgTreeRow,
} from "../types";

/** 集中管理可制造物品列表的筛选条件、并发安全请求、缓存与分类树展平状态。 */
export function useManufacturableData() {
  const pushToast = useShellStore((s) => s.pushToast);
  const hydrate = useShellStore((s) => s.hydrate);
  const mfgEventTick = useShellStore(
    (s) =>
      (s.eventVersion.prices_updated || 0) +
      (s.eventVersion.inventory_changed || 0) +
      (s.eventVersion.char_config_changed || 0) +
      (s.eventVersion.hangar_config_changed || 0) +
      (s.eventVersion.plans_changed || 0)
  );
  const priceFreshness = useShellStore((s) => s.priceFreshness);
  const settingsTick = useShellStore((s) => s.eventVersion.settings_changed || 0);
  const prevMfgTick = useRef(mfgEventTick);
  const prevPriceFreshness = useRef(priceFreshness);
  const prevSettingsTick = useRef(settingsTick);
  const reqGenRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);
  const skipNextAutoFetchRef = useRef(false);

  const initUi = useMemo(() => getMfgUiState(), []);
  const cachedTree = useMemo(() => getCachedMfgTree(), []);
  const cachedChars = useMemo(() => getCachedMfgChars(), []);
  const initPrefs = useMemo(() => loadMfgPrefs(), []);

  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [category, setCategory] = useState(String(initPrefs.category ?? "all"));
  const [stockFilter, setStockFilter] = useState(String(initPrefs.stockFilter ?? "all"));
  const [salesFilter, setSalesFilter] = useState(String(initPrefs.salesFilter ?? "all"));
  const [minMarginText, setMinMarginText] = useState(String(initPrefs.minMarginText ?? ""));
  const [limit, setLimit] = useState(() => {
    const raw = Number(initPrefs.limit);
    return raw === 0 || raw === 500 || raw === 2000 ? raw : 500;
  });

  const [hub, setHub] = useState(String(initPrefs.hub ?? "Jita"));
  const [charName, setCharName] = useState(String(initPrefs.charName ?? (cachedChars?.[0] ?? "")));
  const [tax, setTax] = useState(Number(initPrefs.tax ?? 0) || 0);
  const [bpMe] = useState(Number(initPrefs.bpMe ?? 0) || 0);
  const [bpTe] = useState(Number(initPrefs.bpTe ?? 0) || 0);
  const [priceTypeMat, setPriceTypeMat] = useState<"tiered" | "sell" | "buy">("tiered");
  const [charNames, setCharNames] = useState<string[]>(cachedChars ?? []);
  const [charsReady, setCharsReady] = useState(Boolean(cachedChars));

  const [treeNodes, setTreeNodes] = useState<MfgTreeNode[]>(cachedTree?.nodes ?? []);
  const [categories, setCategories] = useState<MfgCategoryOption[]>(
    cachedTree?.categories?.length ? cachedTree.categories : DEFAULT_CATEGORIES
  );
  const [stockFilters, setStockFilters] = useState(DEFAULT_STOCK_FILTERS);
  const [salesFilters, setSalesFilters] = useState(DEFAULT_SALES_FILTERS);
  const [expandedIds, setExpandedIds] = useState<Set<number>>(() => new Set(initUi.expandedIds));
  const [selectedTreeId, setSelectedTreeId] = useState<number | null>(initUi.selectedTreeId);
  const [selectedTreeName, setSelectedTreeName] = useState(initUi.selectedTreeName);

  const [rows, setRows] = useState<MfgRow[]>([]);
  const [selectedIds, setSelectedIds] = useState<Set<number>>(() => new Set());
  const selectedIdsRef = useRef<Set<number>>(selectedIds);
  selectedIdsRef.current = selectedIds;
  const [totalMatched, setTotalMatched] = useState(0);
  const [historyMissing, setHistoryMissing] = useState(false);
  const [historyStale, setHistoryStale] = useState(false);
  const [loading, setLoading] = useState(false);
  const [dataSource, setDataSource] = useState<"cache" | "live" | null>(null);

  useEffect(() => {
    try {
      localStorage.setItem(
        MFG_SETTINGS_KEY,
        JSON.stringify({ category, stockFilter, salesFilter, minMarginText, limit, hub, charName, tax, bpMe, bpTe })
      );
    } catch {
      // ignore
    }
  }, [category, stockFilter, salesFilter, minMarginText, limit, hub, charName, tax, bpMe, bpTe]);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedSearch(search), 200);
    return () => window.clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    patchMfgUiState({
      selectedTreeId,
      selectedTreeName,
      expandedIds: Array.from(expandedIds),
    });
  }, [selectedTreeId, selectedTreeName, expandedIds]);

  useEffect(() => {
    let active = true;
    const hitTree = getCachedMfgTree();
    if (!hitTree) {
      void fetchCached(
        ["query", "market-tree", "manufacturable"],
        () => apiGet<{ nodes?: MfgTreeNode[]; categories?: MfgCategoryOption[] }>("/api/query/market-tree?manufacturable_only=true"),
        STALE_TIME.CATALOG
      )
        .then((res) => {
          if (!active) return;
          const nodes = Array.isArray(res.nodes) ? res.nodes : [];
          const cats =
            Array.isArray(res.categories) && res.categories.length > 0 ? res.categories : DEFAULT_CATEGORIES;
          setTreeNodes(nodes);
          setCategories(cats);
          setCachedMfgTree({ nodes, categories: cats });
        })
        .catch(() => {});
    }

    const hitChars = getCachedMfgChars();
    if (hitChars) {
      setCharNames(hitChars);
      setCharName((prev) => prev || hitChars[0] || "main");
      setCharsReady(true);
    } else {
      void fetchCached(
        ["system", "characters"],
        () => apiGet<{ names?: string[] }>("/api/system/characters"),
        STALE_TIME.CATALOG
      )
        .then((res) => {
          if (!active) return;
          const list = Array.isArray(res.names) && res.names.length > 0 ? res.names : ["main"];
          setCachedMfgChars(list);
          setCharNames(list);
          setCharName((prev) => prev || list[0]!);
          setCharsReady(true);
        })
        .catch(() => {
          if (!active) return;
          setCharNames(["main"]);
          setCharName((prev) => prev || "main");
          setCharsReady(true);
        });
    }

    return () => {
      active = false;
    };
  }, []);

  useEffect(() => () => abortRef.current?.abort(), []);

  const applyManufacturableResponse = useCallback((res: MfgResp, source: "cache" | "live") => {
    const nextRows = Array.isArray(res.items) ? res.items : [];
    setRows(nextRows);
    setSelectedIds((prev) => {
      if (prev.size === 0) return prev;
      const valid = new Set(nextRows.map((it) => it.type_id));
      const filtered = new Set<number>();
      prev.forEach((id) => {
        if (valid.has(id)) filtered.add(id);
      });
      return filtered.size === prev.size ? prev : filtered;
    });
    setTotalMatched(Number(res.total_matched ?? nextRows.length));
    setHistoryMissing(Boolean(res.history_missing));
    setHistoryStale(Boolean(res.history_stale));
    setDataSource(res.cached ? "cache" : source);
    if (Array.isArray(res.categories) && res.categories.length > 0) setCategories(res.categories);
    if (Array.isArray(res.stock_filters) && res.stock_filters.length > 0) setStockFilters(res.stock_filters);
    if (Array.isArray(res.sales_filters) && res.sales_filters.length > 0) setSalesFilters(res.sales_filters);
  }, []);

  const loadManufacturable = useCallback(
    async (opts?: { forceRefresh?: boolean; queryOverride?: string }) => {
      const forceRefresh = Boolean(opts?.forceRefresh);
      const qText = (opts?.queryOverride !== undefined ? opts.queryOverride : debouncedSearch).trim();
      const parsedMargin = minMarginText.trim() !== "" ? Number(minMarginText) : null;
      const minMarginVal = parsedMargin !== null && Number.isFinite(parsedMargin) ? parsedMargin : null;
      const cacheKey = buildMfgQueryCacheKey({
        q: qText,
        group_id: selectedTreeId,
        category,
        stock_filter: stockFilter,
        sales_filter: salesFilter,
        min_margin: minMarginVal,
        limit,
        fetch_all: limit === 0,
        hub,
        char_name: charName,
        tax,
        bp_me: bpMe,
        bp_te: bpTe,
        price_type_mat: priceTypeMat,
        price_type_prod: "sell",
      });

      if (!forceRefresh) {
        const hit = getCachedMfgResults(cacheKey);
        if (hit) {
          abortRef.current?.abort();
          reqGenRef.current += 1;
          applyManufacturableResponse(hit, "cache");
          setLoading(false);
          return;
        }
      }

      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      const gen = ++reqGenRef.current;
      setLoading(true);
      try {
        const res = await apiSend<MfgResp>(
          "POST",
          "/api/query/manufacturable",
          {
            q: qText,
            group_id: selectedTreeId,
            category,
            stock_filter: stockFilter,
            sales_filter: salesFilter,
            min_margin: minMarginVal,
            limit: limit > 0 ? limit : 2000,
            fetch_all: limit === 0,
            force_refresh: forceRefresh,
            score_params: {
              hub,
              char_name: charName,
              tax,
              bp_me: bpMe,
              bp_te: bpTe,
              price_type_mat: priceTypeMat,
              price_type_prod: "sell",
            },
          },
          { signal: controller.signal }
        );
        if (gen !== reqGenRef.current || controller.signal.aborted) return;
        setCachedMfgResults(cacheKey, res);
        applyManufacturableResponse(res, "live");
      } catch (err) {
        if (gen !== reqGenRef.current || controller.signal.aborted) return;
        pushToast(i18n.t("windows.commerce.mfg.toast.loadFailed"), String(err), "error");
      } finally {
        if (gen === reqGenRef.current) setLoading(false);
      }
    },
    [
      debouncedSearch,
      selectedTreeId,
      category,
      stockFilter,
      salesFilter,
      minMarginText,
      limit,
      hub,
      charName,
      tax,
      bpMe,
      bpTe,
      priceTypeMat,
      pushToast,
      applyManufacturableResponse,
    ]
  );

  useEffect(() => {
    if (!charsReady) return;
    if (skipNextAutoFetchRef.current) {
      skipNextAutoFetchRef.current = false;
      return;
    }
    void loadManufacturable();
  }, [charsReady, loadManufacturable]);

  useEffect(() => {
    if (prevMfgTick.current === mfgEventTick) return;
    prevMfgTick.current = mfgEventTick;
    invalidateMfgCache("all");
    void loadManufacturable({ forceRefresh: true });
  }, [mfgEventTick, loadManufacturable]);

  useEffect(() => {
    if (prevPriceFreshness.current === priceFreshness) return;
    prevPriceFreshness.current = priceFreshness;
    invalidateMfgCache("results");
  }, [priceFreshness]);

  useEffect(() => {
    if (prevSettingsTick.current === settingsTick) return;
    prevSettingsTick.current = settingsTick;
    invalidateMfgCache("chars");
    void hydrate();
  }, [settingsTick, hydrate]);

  const visibleTreeRows = useMemo(() => {
    const out: MfgTreeRow[] = [];
    const hiddenDepths: number[] = [];

    for (let i = 0; i < treeNodes.length; i += 1) {
      const n = treeNodes[i]!;
      const depth = Number(n.depth ?? 0);
      while (hiddenDepths.length > 0 && depth <= hiddenDepths[hiddenDepths.length - 1]!) {
        hiddenDepths.pop();
      }
      if (hiddenDepths.length > 0) continue;

      const nextDepth = i + 1 < treeNodes.length ? Number(treeNodes[i + 1]!.depth ?? 0) : -1;
      const hasChildren = n.hasChildren ?? nextDepth > depth;
      const expanded = expandedIds.has(n.id);
      const count = n.counts ? Number(n.counts[category] ?? 0) : 1;
      const empty = n.counts ? count === 0 : false;

      out.push({
        id: n.id,
        name: String(n.name ?? n.n ?? n.id),
        depth,
        hasChildren,
        expanded,
        empty,
        count,
      });

      if (hasChildren && !expanded) hiddenDepths.push(depth);
    }
    return out;
  }, [treeNodes, expandedIds, category]);

  const toggleSelectRow = useCallback((typeId: number) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(typeId)) next.delete(typeId);
      else next.add(typeId);
      return next;
    });
  }, []);

  const allSelected = useMemo(
    () => rows.length > 0 && rows.every((r) => selectedIds.has(r.type_id)),
    [rows, selectedIds]
  );
  const someSelected = useMemo(
    () => rows.some((r) => selectedIds.has(r.type_id)),
    [rows, selectedIds]
  );
  const allSelectedRef = useRef(allSelected);
  allSelectedRef.current = allSelected;
  const someSelectedRef = useRef(someSelected);
  someSelectedRef.current = someSelected;

  const toggleSelectAll = useCallback(() => {
    setSelectedIds((prev) => {
      if (rows.length === 0) return prev;
      const every = rows.every((r) => prev.has(r.type_id));
      return every ? new Set() : new Set(rows.map((r) => r.type_id));
    });
  }, [rows]);

  const submitSearch = useCallback(
    (val?: string) => {
      const nextQ = val ?? search;
      if (nextQ !== debouncedSearch) {
        skipNextAutoFetchRef.current = true;
        setDebouncedSearch(nextQ);
      }
      void loadManufacturable({ queryOverride: nextQ });
    },
    [search, debouncedSearch, loadManufacturable]
  );

  return {
    search,
    setSearch,
    submitSearch,
    category,
    setCategory,
    stockFilter,
    setStockFilter,
    salesFilter,
    setSalesFilter,
    minMarginText,
    setMinMarginText,
    limit,
    setLimit,
    hub,
    setHub,
    charName,
    setCharName,
    tax,
    setTax,
    bpMe,
    bpTe,
    priceTypeMat,
    setPriceTypeMat,
    charNames,
    categories,
    stockFilters,
    salesFilters,
    visibleTreeRows,
    setExpandedIds,
    selectedTreeId,
    setSelectedTreeId,
    selectedTreeName,
    setSelectedTreeName,
    rows,
    selectedIds,
    setSelectedIds,
    selectedIdsRef,
    allSelectedRef,
    someSelectedRef,
    toggleSelectRow,
    toggleSelectAll,
    totalMatched,
    historyMissing,
    historyStale,
    loading,
    dataSource,
    loadManufacturable,
    pushToast,
  };
}
