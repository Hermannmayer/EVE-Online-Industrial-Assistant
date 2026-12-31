/** 管理查询页的工作区状态、数据请求、事件刷新与用户操作。 */

import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { fetchCached, STALE_TIME } from "../../../lib/queryClient";
import { copyToClipboard, isDesktopEnv, openToolWindow } from "../../../lib/desktop";
import { useActiveSignal } from "../../../hooks/useActiveSignal";
import { useShellStore } from "../../../stores/useShellStore";
import { fmtExact, formatWalletDisplay, HISTORY_STORAGE_KEY, PENDING_QUERY_KEY } from "../format";
import type {
  DashboardRangeKey,
  DashboardResp,
  ItemDetailResp,
  LiveOrdersResp,
  MaterialsResp,
  RefineResp,
  SuggestItem,
} from "../types";
import { useQueryCharts } from "./useQueryCharts";
import { useQueryOrderActions } from "./useQueryOrderActions";

export function useQueryPage(active = true) {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);
  const askAi = useShellStore((s) => s.askAi);
  const activeNav = useShellStore((s) => s.activeNav);
  const activeJobs = useShellStore((s) => s.activeJobs);
  const isSyncBusy = Object.values(activeJobs).some((j) => j.status === "running" && j.kind === "data_sync");
  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const suppressSuggestValueRef = useRef<string | null>(null);
  const dashboardReqRef = useRef(0);
  const detailReqRef = useRef(0);
  const liveOrdersReqRef = useRef(0);
  const refineReqRef = useRef(0);
  const materialsReqRef = useRef(0);
  const suggestReqRef = useRef(0);

  const rawQueryEventTick = useShellStore(
    (s) =>
      (s.eventVersion.prices_updated || 0) +
      (s.eventVersion.plans_changed || 0) +
      (s.eventVersion.inventory_changed || 0) +
      (s.eventVersion.hangar_config_changed || 0) +
      (s.eventVersion.char_config_changed || 0) +
      (s.eventVersion.query_orders_updated || 0)
  );
  const rawPricesTick = useShellStore((s) => s.eventVersion.prices_updated || 0);
  const queryEventTick = useActiveSignal(rawQueryEventTick, active);
  const pricesTick = useActiveSignal(rawPricesTick, active);
  const prevQueryTick = useRef(queryEventTick);
  const prevPricesTick = useRef(pricesTick);

  const [queryText, setQueryText] = useState("");
  const [region, setRegion] = useState("Jita");
  const [suggestions, setSuggestions] = useState<SuggestItem[]>([]);
  const [showHistoryDropdown, setShowHistoryDropdown] = useState(false);
  const [searchHistory, setSearchHistory] = useState<SuggestItem[]>(() => {
    try {
      const raw = localStorage.getItem(HISTORY_STORAGE_KEY);
      return raw ? (JSON.parse(raw) as SuggestItem[]) : [];
    } catch {
      return [];
    }
  });

  const [showAllItems, setShowAllItems] = useState(false);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [statusText, setStatusText] = useState("");

  const [compareOpen, setCompareOpen] = useState(false);
  const [adviceOpen, setAdviceOpen] = useState(false);
  const [searchDialogOpen, setSearchDialogOpen] = useState(false);
  const [orderChangeOpen, setOrderChangeOpen] = useState(false);

  const [rangeKey, setRangeKey] = useState<DashboardRangeKey>("month");
  const [dashboard, setDashboard] = useState<DashboardResp | null>(null);
  const [hiddenSeries, setHiddenSeries] = useState<Record<string, boolean>>({});
  const [walletInput, setWalletInput] = useState("");
  const [orderStatusMsg, setOrderStatusMsg] = useState("");
  const [esiSyncBusy, setEsiSyncBusy] = useState(false);

  const [detail, setDetail] = useState<ItemDetailResp | null>(null);
  const [showHistoryChart, setShowHistoryChart] = useState(false);
  const [liveOrders, setLiveOrders] = useState<LiveOrdersResp | null>(null);
  const [liveOrdersBusy, setLiveOrdersBusy] = useState(false);

  const [refineChar, setRefineChar] = useState("");
  const [refineQty, setRefineQty] = useState(1);
  const [refineFacility, setRefineFacility] = useState(false);
  const [refineEffInput, setRefineEffInput] = useState("");
  const [refineData, setRefineData] = useState<RefineResp | null>(null);

  const [matQty, setMatQty] = useState(1);
  const [matMe, setMatMe] = useState(0);
  const [matHub, setMatHub] = useState("Jita");
  const [matData, setMatData] = useState<MaterialsResp | null>(null);

  useEffect(() => {
    return () => {
      dashboardReqRef.current += 1;
      detailReqRef.current += 1;
      liveOrdersReqRef.current += 1;
      refineReqRef.current += 1;
      materialsReqRef.current += 1;
      suggestReqRef.current += 1;
    };
  }, []);

  const loadDashboard = useCallback(
    async (rk: string = rangeKey) => {
      const reqId = ++dashboardReqRef.current;
      try {
        const res = await fetchCached(
          ["query", "dashboard", rk],
          () => apiGet<DashboardResp>(`/api/query/dashboard?range_key=${encodeURIComponent(rk)}`),
          STALE_TIME.PLANS
        );
        if (reqId !== dashboardReqRef.current) return;
        setDashboard(res);
        setWalletInput(res.wallet_balance ? formatWalletDisplay(res.wallet_balance) : "");
      } catch (err) {
        if (reqId !== dashboardReqRef.current) return;
        setStatusText(t("query.status.dashboardLoadFailed", { error: String(err) }));
      }
    },
    [rangeKey, t]
  );

  const loadItemDetail = useCallback(
    async (tid: number, hub: string) => {
      const reqId = ++detailReqRef.current;
      setBusy(true);
      try {
        const res = await fetchCached(
          ["query", "item", tid, hub],
          () => apiGet<ItemDetailResp>(`/api/query/item/${tid}?region=${encodeURIComponent(hub)}`),
          STALE_TIME.MARKET
        );
        if (reqId !== detailReqRef.current) return;
        setDetail(res);
        setStatusText(`${res.item.zh_name || res.item.en_name || tid} · ${hub}`);
      } catch (err) {
        if (reqId !== detailReqRef.current) return;
        pushToast(t("query.toasts.queryFailed"), String(err), "error");
        setStatusText(t("query.status.queryFailed", { error: String(err) }));
      } finally {
        if (reqId === detailReqRef.current) setBusy(false);
      }
    },
    [pushToast, t]
  );

  const loadLiveOrders = useCallback(async (tid: number, hub: string, force = false) => {
    const reqId = ++liveOrdersReqRef.current;
    setLiveOrdersBusy(true);
    try {
      const res = await fetchCached(
        ["query", "item-orders", tid, hub],
        () =>
          apiGet<LiveOrdersResp>(
            `/api/query/item/${tid}/orders?region=${encodeURIComponent(hub)}&force=${force ? "true" : "false"}`
          ),
        STALE_TIME.MARKET,
        force
      );
      if (reqId !== liveOrdersReqRef.current) return;
      setLiveOrders(res);
    } catch (err) {
      if (reqId !== liveOrdersReqRef.current) return;
      setLiveOrders({
        ok: false,
        type_id: tid,
        region: hub,
        source: "error",
        cached: false,
        status: t("query.status.ordersDegraded", { error: String(err) }),
        error: String(err),
        fetched_at: "",
        best_buy: 0,
        best_sell: 0,
        buy_orders: [],
        sell_orders: [],
      });
    } finally {
      if (reqId === liveOrdersReqRef.current) setLiveOrdersBusy(false);
    }
  }, [t]);

  const loadRefine = useCallback(
    async (tid: number, hub: string, charName: string, qty: number, facility: boolean, effText: string) => {
      const reqId = ++refineReqRef.current;
      const qs = new URLSearchParams({
        region: hub,
        char_name: charName,
        qty: String(Math.max(1, qty)),
        facility: facility ? "true" : "false",
      });
      const effNum = Number(effText.trim());
      if (effText.trim() !== "" && Number.isFinite(effNum) && effNum > 0) {
        qs.set("station_eff", String(effNum));
      }
      try {
        const res = await fetchCached(
          ["query", "item-refine", tid, qs.toString()],
          () => apiGet<RefineResp>(`/api/query/item/${tid}/refine?${qs.toString()}`),
          STALE_TIME.MARKET
        );
        if (reqId !== refineReqRef.current) return;
        setRefineData(res);
        if (!charName && res.char_name) setRefineChar(res.char_name);
      } catch {
        if (reqId !== refineReqRef.current) return;
        setRefineData(null);
      }
    },
    []
  );

  const loadMaterials = useCallback(async (tid: number, hub: string, qty: number, bpMe: number) => {
    const reqId = ++materialsReqRef.current;
    const qs = new URLSearchParams({
      region: hub,
      qty: String(Math.max(1, qty)),
      bp_me: String(Math.max(0, Math.min(10, bpMe))),
    });
    try {
      const res = await fetchCached(
        ["query", "item-materials", tid, qs.toString()],
        () => apiGet<MaterialsResp>(`/api/query/item/${tid}/materials?${qs.toString()}`),
        STALE_TIME.MARKET
      );
      if (reqId !== materialsReqRef.current) return;
      setMatData(res);
    } catch {
      if (reqId !== materialsReqRef.current) return;
      setMatData(null);
    }
  }, []);

  const selectItem = useCallback(
    (item: SuggestItem) => {
      const display = item.zh_name || item.name || item.en_name || `#${item.type_id}`;
      suppressSuggestValueRef.current = display;
      setSelectedId(item.type_id);
      setShowAllItems(false);
      setQueryText(display);
      suggestReqRef.current += 1;
      setSuggestions([]);
      setShowHistoryDropdown(false);
      searchInputRef.current?.blur();
      setRefineQty(1);
      setMatQty(1);
      setMatMe(0);
      setMatHub(region);
      setSearchHistory((prev) => {
        const next = [item, ...prev.filter((x) => x.type_id !== item.type_id)].slice(0, 12);
        try {
          localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(next));
        } catch {
          // ignore
        }
        return next;
      });
    },
    [region]
  );

  useEffect(() => {
    if (activeNav !== "query") return;
    try {
      const raw = sessionStorage.getItem(PENDING_QUERY_KEY);
      if (!raw) return;
      sessionStorage.removeItem(PENDING_QUERY_KEY);
      const tid = Number(raw);
      if (Number.isFinite(tid) && tid > 0) {
        selectItem({ type_id: tid, zh_name: "", en_name: "" });
      }
    } catch {
      // ignore
    }
  }, [activeNav, selectItem]);

  useEffect(() => {
    if (selectedId || showAllItems) return;
    void loadDashboard(rangeKey);
    if (activeNav !== "query") return;
    const timer = window.setInterval(() => {
      if (!document.hidden) void loadDashboard(rangeKey);
    }, 60000);
    return () => window.clearInterval(timer);
  }, [selectedId, showAllItems, rangeKey, activeNav, loadDashboard]);

  useEffect(() => {
    if (prevQueryTick.current === queryEventTick) return;
    prevQueryTick.current = queryEventTick;
    if (!selectedId && !showAllItems) {
      void loadDashboard(rangeKey);
    }
  }, [queryEventTick, selectedId, showAllItems, rangeKey, loadDashboard]);

  useEffect(() => {
    if (prevPricesTick.current === pricesTick) return;
    prevPricesTick.current = pricesTick;
    if (!selectedId) return;
    void loadItemDetail(selectedId, region);
    void loadMaterials(selectedId, matHub, matQty, matMe);
    void loadRefine(selectedId, region, refineChar, refineQty, refineFacility, refineEffInput);
  }, [pricesTick, selectedId, region, matHub, matQty, matMe, refineChar, refineQty, refineFacility, refineEffInput, loadItemDetail, loadMaterials, loadRefine]);

  useEffect(() => {
    if (!selectedId) return;
    void loadItemDetail(selectedId, region);
    void loadLiveOrders(selectedId, region, false);
  }, [selectedId, region, loadItemDetail, loadLiveOrders]);

  useEffect(() => {
    if (!selectedId) return;
    void loadRefine(selectedId, region, refineChar, refineQty, refineFacility, refineEffInput);
  }, [selectedId, region, refineChar, refineQty, refineFacility, refineEffInput, loadRefine]);

  useEffect(() => {
    if (!selectedId) return;
    void loadMaterials(selectedId, matHub, matQty, matMe);
  }, [selectedId, matHub, matQty, matMe, loadMaterials]);

  const handleQueryTextChange = (value: string) => {
    if (suppressSuggestValueRef.current !== null && value !== suppressSuggestValueRef.current) {
      suppressSuggestValueRef.current = null;
    }
    setQueryText(value);
  };

  const handleDebouncedQueryChange = async (q: string) => {
    if (suppressSuggestValueRef.current !== null && q === suppressSuggestValueRef.current) {
      return;
    }
    if (!q.trim()) {
      suggestReqRef.current += 1;
      setSuggestions((prev) => (prev.length === 0 ? prev : []));
      return;
    }
    const reqId = ++suggestReqRef.current;
    try {
      const list = await apiGet<SuggestItem[]>(`/api/query/suggest?q=${encodeURIComponent(q)}&limit=30`);
      if (reqId !== suggestReqRef.current) return;
      setSuggestions(list || []);
    } catch {
      if (reqId !== suggestReqRef.current) return;
      setSuggestions((prev) => (prev.length === 0 ? prev : []));
    }
  };

  const handleSearchFocus = () => setShowHistoryDropdown(true);
  const handleSearchBlur = () => window.setTimeout(() => setShowHistoryDropdown(false), 180);
  const handleSubmitSearch = () => {
    if (suggestions.length > 0) selectItem(suggestions[0]);
  };

  const handleAllItems = () => {
    suggestReqRef.current += 1;
    if (isDesktopEnv()) {
      void openToolWindow("all-items", "/window/all-items", t("query.allItems.title"), 1180, 720, true);
      return;
    }
    setShowAllItems((v) => !v);
    setQueryText("");
    setSuggestions([]);
  };

  const handleClear = () => {
    detailReqRef.current += 1;
    liveOrdersReqRef.current += 1;
    refineReqRef.current += 1;
    materialsReqRef.current += 1;
    suggestReqRef.current += 1;
    setBusy(false);
    setLiveOrdersBusy(false);
    if (showAllItems) {
      setShowAllItems(false);
    } else {
      setQueryText("");
      setSuggestions([]);
      setSelectedId(null);
      setDetail(null);
      setLiveOrders(null);
      setRefineData(null);
      setMatData(null);
    }
  };

  const handleOpenCompare = () => {
    if (isDesktopEnv()) {
      void openToolWindow(
        "compare",
        `/window/compare?items=${selectedId || ""}&mode=manufacturing&hub=${encodeURIComponent(region)}`,
        t("query.windows.compare"),
        1000,
        620,
        false
      );
    } else {
      setCompareOpen(true);
    }
  };

  const handleOpenAdvice = () => {
    if (isDesktopEnv()) {
      const itemName = detail?.item.zh_name || detail?.item.en_name || "";
      void openToolWindow(
        `market-advice:${selectedId || "search"}`,
        `/window/market-advice?typeId=${selectedId || ""}&itemName=${encodeURIComponent(itemName)}&region=${encodeURIComponent(region)}`,
        t("query.windows.adviceTitle", {
          name: itemName || t("query.windows.selectItem"),
        }),
        560,
        460,
        false
      );
    } else {
      setAdviceOpen(true);
    }
  };

  const handleAskAi = () => {
    const itemName = detail?.item.zh_name || detail?.item.en_name || String(selectedId ?? "");
    if (selectedId) {
      addAiContextPill({
        id: `item:${selectedId}:${region}`,
        label: `${itemName} (${region})`,
        type: "item",
        data: {
          type_id: selectedId,
          region,
          name: itemName,
        },
      });
    }
    askAi(
      t("query.ai.analyzeItem", {
        name: itemName,
        id: selectedId,
        region,
      })
    );
  };

  const handleRegionChange = (value: string) => {
    setRegion(value);
    if (!selectedId) setMatHub(value);
  };

  const handleAllItemsRegionChange = (value: string) => setRegion(value);
  const handleStatusChange = (text: string) => setStatusText(text);
  const handleOpenSearchDialog = () => setSearchDialogOpen(true);
  const handleSelectSearchResult = (typeId: number, name: string) => {
    selectItem({ type_id: typeId, zh_name: name, en_name: "" });
  };
  const handleOpenOrderChange = () => setOrderChangeOpen(true);
  const handleAskAiPrompt = (prompt: string) => askAi(prompt);

  const handleOrderChangeApplied = (summary: string) => {
    setOrderStatusMsg(summary);
    pushToast(t("query.toasts.orderCheckApplied"), summary, "success");
    void loadDashboard(rangeKey);
  };
  const handleOrderChangeError = (msg: string) => pushToast(t("query.toasts.orderCheckFailed"), msg, "error");

  const handleToggleHistoryChart = () => setShowHistoryChart((v) => !v);
  const handleBackToBoard = useCallback(() => {
    detailReqRef.current += 1;
    liveOrdersReqRef.current += 1;
    refineReqRef.current += 1;
    materialsReqRef.current += 1;
    suggestReqRef.current += 1;
    setBusy(false);
    setLiveOrdersBusy(false);
    setShowAllItems(false);
    setSelectedId(null);
    setDetail(null);
    setLiveOrders(null);
    setRefineData(null);
    setMatData(null);
    setSuggestions([]);
  }, []);

  useEffect(() => {
    const onGoDashboard = () => {
      handleBackToBoard();
    };
    window.addEventListener("eve:go-dashboard", onGoDashboard);
    return () => window.removeEventListener("eve:go-dashboard", onGoDashboard);
  }, [handleBackToBoard]);

  const handleOpenMarketInGame = useCallback(async () => {
    if (!selectedId) return;
    try {
      const res = await apiSend<{ ok?: boolean; message?: string; error?: string }>(
        "POST",
        "/api/query/open-market-in-game",
        { type_id: selectedId }
      );
      if (res?.ok === false) {
        pushToast(t("query.toasts.openMarketFailed"), res.error || res.message || t("query.toasts.requestFailed"), "error");
        return;
      }
      pushToast(
        t("query.toasts.openMarketSent"),
        res?.message || t("query.toasts.openMarketSentMsg", { id: selectedId }),
        "success"
      );
    } catch (err) {
      pushToast(t("query.toasts.openMarketFailed"), String(err), "error");
    }
  }, [selectedId, pushToast, t]);
  const handleRefreshLiveOrders = () => {
    if (selectedId) void loadLiveOrders(selectedId, region, true);
  };
  const handleCopyBestSell = () => {
    if (!liveOrders?.best_sell) return;
    void copyToClipboard(String(liveOrders.best_sell));
    pushToast(t("query.toasts.copiedBestSell"), fmtExact(liveOrders.best_sell), "info");
  };
  const handleCopyBestBuy = () => {
    if (!liveOrders?.best_buy) return;
    void copyToClipboard(String(liveOrders.best_buy));
    pushToast(t("query.toasts.copiedBestBuy"), fmtExact(liveOrders.best_buy), "info");
  };
  const handleRefreshDashboard = () => {
    void loadDashboard(rangeKey);
  };
  const handleToggleSeries = (key: string) => {
    setHiddenSeries((prev) => ({ ...prev, [key]: !prev[key] }));
  };
  const handleRangeChange = (key: DashboardRangeKey) => setRangeKey(key);

  const handleRefineCharChange = (value: string) => setRefineChar(value);
  const handleRefineQtyChange = (raw: string) => setRefineQty(Math.max(1, Number(raw) || 1));
  const handleRefineFacilityChange = (value: string) => setRefineFacility(value === "player");
  const handleRefineEffInputChange = (value: string) => setRefineEffInput(value);
  const handleMatQtyChange = (raw: string) => setMatQty(Math.max(1, Number(raw) || 1));
  const handleMatMeChange = (raw: string) => setMatMe(Math.max(0, Math.min(10, Number(raw) || 0)));
  const handleMatHubChange = (value: string) => setMatHub(value);

  const {
    handleToggleCorpWallet,
    handleRecordWallet,
    handlePasteWalletJournal,
    handleAddToWatchlist,
    handleWalletInputChange,
    handleWalletBlur,
    handleSyncEsi,
    handleRefreshPrices,
    handleDiagnoseOrders,
  } = useQueryOrderActions({
    rangeKey,
    selectedId,
    region,
    detail,
    dashboard,
    isSyncBusy,
    esiSyncBusy,
    walletInput,
    setOrderStatusMsg,
    setWalletInput,
    setEsiSyncBusy,
    loadDashboard,
  });

  const { assetChartOption, historyChartOption } = useQueryCharts(dashboard, hiddenSeries, detail);
  const dropdownList = suggestions.length > 0 ? suggestions : showHistoryDropdown && !queryText.trim() ? searchHistory : [];

  return {
    isSyncBusy,
    askAi,
    searchInputRef,
    queryText,
    region,
    suggestions,
    dropdownList,
    showAllItems,
    selectedId,
    busy,
    statusText,
    compareOpen,
    adviceOpen,
    searchDialogOpen,
    orderChangeOpen,
    rangeKey,
    dashboard,
    hiddenSeries,
    walletInput,
    orderStatusMsg,
    esiSyncBusy,
    detail,
    showHistoryChart,
    liveOrders,
    liveOrdersBusy,
    refineChar,
    refineQty,
    refineFacility,
    refineEffInput,
    refineData,
    matQty,
    matMe,
    matHub,
    matData,
    assetChartOption,
    historyChartOption,
    setCompareOpen,
    setAdviceOpen,
    setSearchDialogOpen,
    setOrderChangeOpen,
    selectItem,
    handleAllItems,
    handleQueryTextChange,
    handleDebouncedQueryChange,
    handleSearchFocus,
    handleSearchBlur,
    handleSubmitSearch,
    handleClear,
    handleOpenCompare,
    handleOpenAdvice,
    handleAskAi,
    handleRegionChange,
    handleAllItemsRegionChange,
    handleStatusChange,
    handleOpenSearchDialog,
    handleSelectSearchResult,
    handleOpenOrderChange,
    handleAskAiPrompt,
    handleOrderChangeApplied,
    handleOrderChangeError,
    handleToggleHistoryChart,
    handleBackToBoard,
    handleOpenMarketInGame,
    handleRefreshLiveOrders,
    handleCopyBestSell,
    handleCopyBestBuy,
    handleRefreshDashboard,
    handleToggleSeries,
    handleRangeChange,
    handleRefineCharChange,
    handleRefineQtyChange,
    handleRefineFacilityChange,
    handleRefineEffInputChange,
    handleMatQtyChange,
    handleMatMeChange,
    handleMatHubChange,
    handleToggleCorpWallet,
    handleRecordWallet,
    handlePasteWalletJournal,
    handleAddToWatchlist,
    handleWalletInputChange,
    handleWalletBlur,
    handleSyncEsi,
    handleRefreshPrices,
    handleDiagnoseOrders,
  };
}
