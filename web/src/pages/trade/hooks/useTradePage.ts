/** 市场贸易套利页的状态、请求、事件与派生数据。 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend, fmtNum } from "../../../lib/api";
import { fetchCached, STALE_TIME } from "../../../lib/queryClient";
import { isDesktopEnv, openToolWindow } from "../../../lib/desktop";
import { useShellStore } from "../../../stores/useShellStore";
import { buildTreeIndex, formatAgeText } from "../helpers";
import type {
  CartSummary,
  FlatTreeRow,
  MarketTreeNode,
  TopCategory,
  TradeRankResponse,
  TradeRow,
  TradeSide,
} from "../types";

export function useTradePage() {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);
  const askAi = useShellStore((s) => s.askAi);
  const cartTick = useShellStore((s) => s.eventVersion.trade_cart_changed || 0);
  const pricesTick = useShellStore((s) => s.eventVersion.prices_updated || 0);
  const prevCartTick = useRef(cartTick);
  const prevPricesTick = useRef(pricesTick);
  const genRef = useRef(0);

  const [srcRegion, setSrcRegion] = useState("Jita");
  const [dstRegion, setDstRegion] = useState("Amarr");
  const [fromSide, setFromSide] = useState<TradeSide>("sell");
  const [toSide, setToSide] = useState<TradeSide>("buy");

  const [treeNodes, setTreeNodes] = useState<MarketTreeNode[]>([]);
  const [topCategories, setTopCategories] = useState<TopCategory[]>([{ id: 0, name: "" }]);
  const [selectedTopCatId, setSelectedTopCatId] = useState(0);
  const [expandedIds, setExpandedIds] = useState<Set<number>>(() => new Set());
  const [selectedTreeId, setSelectedTreeId] = useState<number>(-1);
  const [selectedTreeName, setSelectedTreeName] = useState("");

  const [hideUnprofitable, setHideUnprofitable] = useState(true);
  const [minLiquidity, setMinLiquidity] = useState(1);
  const [minProfit, setMinProfit] = useState("");
  const [minMargin, setMinMargin] = useState("");
  const [changeDays, setChangeDays] = useState(7);
  const [keyword, setKeyword] = useState("");

  const [rawRows, setRawRows] = useState<TradeRow[]>([]);
  const [totalRaw, setTotalRaw] = useState(0);
  const [hasCalculated, setHasCalculated] = useState(false);
  const [dirtyHint, setDirtyHint] = useState("");
  const [hintText, setHintText] = useState("");
  const [fetchTimes, setFetchTimes] = useState<Record<string, string>>({});
  const [cartSummary, setCartSummary] = useState<CartSummary>({ count: 0, amount: 0, volume: 0, profit: 0 });
  const [loading, setLoading] = useState(false);
  const [adviceTarget, setAdviceTarget] = useState<{ typeId: number; name: string } | null>(null);

  const treeIndex = useMemo(() => buildTreeIndex(treeNodes), [treeNodes]);

  const loadMarketTree = useCallback(() => {
    void fetchCached(
      ["commerce", "trade-market-tree"],
      () =>
        apiGet<{ items?: MarketTreeNode[]; categories?: TopCategory[] }>(
          "/api/commerce/trade/market-tree"
        ),
      STALE_TIME.CATALOG
    )
      .then((res) => {
        setTreeNodes(Array.isArray(res.items) ? res.items : []);
        const cats = Array.isArray(res.categories) && res.categories.length > 0
          ? res.categories
          : [{ id: 0, name: "" }];
        setTopCategories(cats);
      })
      .catch((err) => {
        pushToast(t("trade.toast.loadCategoriesFailed"), String(err), "error");
      });
  }, [pushToast, t]);

  const loadCartSummary = useCallback((forceFresh = false) => {
    void fetchCached(
      ["commerce", "trade-cart"],
      () => apiGet<{ summary?: CartSummary }>("/api/commerce/trade/cart"),
      STALE_TIME.PLANS,
      forceFresh
    )
      .then((res) => {
        setCartSummary(res.summary ?? { count: 0, amount: 0, volume: 0, profit: 0 });
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    loadMarketTree();
    loadCartSummary();
  }, [loadMarketTree, loadCartSummary]);

  useEffect(() => {
    if (prevCartTick.current === cartTick) return;
    prevCartTick.current = cartTick;
    loadCartSummary(true);
  }, [cartTick, loadCartSummary]);

  useEffect(() => {
    if (prevPricesTick.current === pricesTick) return;
    prevPricesTick.current = pricesTick;
    if (hasCalculated) {
      setDirtyHint(t("trade.hint.pricesUpdated"));
    }
  }, [pricesTick, hasCalculated, t]);

  /** 作废当前结果，提示需手动点击「开始计算」。 */
  const invalidate = useCallback((reason = t("trade.hint.paramsChanged")) => {
    genRef.current += 1;
    setLoading(false);
    setRawRows([]);
    setTotalRaw(0);
    setHasCalculated(false);
    setDirtyHint(reason);
  }, [t]);

  /** 执行跨区价差排行计算（仅在点击「开始计算」或点选市场树节点时触发）。 */
  const runRank = useCallback(
    async (opts?: { treeId?: number; topCatId?: number }) => {
      const effectiveTreeId = opts?.treeId !== undefined ? opts.treeId : selectedTreeId;
      const effectiveTopCatId = opts?.topCatId !== undefined ? opts.topCatId : selectedTopCatId;

      const gen = ++genRef.current;
      setLoading(true);
      setHintText("");
      setDirtyHint("");

      try {
        const params = new URLSearchParams({
          src_region: srcRegion,
          dst_region: dstRegion,
          from_side: fromSide,
          to_side: toSide,
          hide_unprofitable: hideUnprofitable ? "true" : "false",
          min_liquidity: String(minLiquidity),
          change_days: String(Math.max(1, Math.min(90, Number(changeDays) || 7))),
          sort_by: "pm3",
          sort_desc: "true",
          limit: "2000",
        });

        const mp = Number(minProfit);
        if (minProfit.trim() && Number.isFinite(mp)) params.set("min_profit", String(mp));
        const mm = Number(minMargin);
        if (minMargin.trim() && Number.isFinite(mm)) params.set("min_margin", String(mm));
        if (keyword.trim()) params.set("q", keyword.trim());

        if (effectiveTreeId >= 0) {
          const gids = treeIndex.getSubtreeIds(effectiveTreeId);
          if (gids.length > 0) params.set("group_ids", gids.join(","));
        } else if (effectiveTopCatId > 0) {
          params.set("group_id", String(effectiveTopCatId));
        }

        const res = await apiGet<TradeRankResponse>(`/api/commerce/trade/rank?${params.toString()}`);

        if (gen !== genRef.current) return;
        setRawRows(Array.isArray(res.items) ? res.items : []);
        setTotalRaw(Number(res.total_raw ?? res.items?.length ?? 0));
        setFetchTimes(res.fetch_times ?? {});
        setHasCalculated(true);
      } catch (err) {
        if (gen !== genRef.current) return;
        setDirtyHint(t("trade.status.rankFailed", { error: String(err) }));
        setHintText(t("trade.hint.rankRetry"));
        pushToast(t("trade.toast.rankFailed"), String(err), "error");
      } finally {
        if (gen === genRef.current) setLoading(false);
      }
    },
    [
      srcRegion,
      dstRegion,
      fromSide,
      toSide,
      hideUnprofitable,
      minLiquidity,
      minProfit,
      minMargin,
      changeDays,
      keyword,
      selectedTreeId,
      selectedTopCatId,
      treeIndex,
      pushToast,
      t,
    ]
  );

  /** 切换方向：同时交换起点/终点星域与买卖方向，并作废旧结果。 */
  const handleSwapDirection = () => {
    const nextSrc = dstRegion;
    const nextDst = srcRegion;
    const nextFromSide = toSide;
    const nextToSide = fromSide;
    setSrcRegion(nextSrc);
    setDstRegion(nextDst);
    setFromSide(nextFromSide);
    setToSide(nextToSide);
    invalidate();
  };

  const handleSrcRegionChange = (value: string) => {
    setSrcRegion(value);
    invalidate();
  };

  const handleDstRegionChange = (value: string) => {
    setDstRegion(value);
    invalidate();
  };

  const handleFromSideChange = (value: TradeSide) => {
    setFromSide(value);
    invalidate();
  };

  const handleToSideChange = (value: TradeSide) => {
    setToSide(value);
    invalidate();
  };

  const handleAiBuild = () => {
    addAiContextPill({
      id: `trade:route:${srcRegion}:${dstRegion}`,
      label: t("trade.ai.routePill", { srcRegion, dstRegion }),
      type: "trade_route",
      data: {
        src_region: srcRegion,
        from_side: fromSide,
        dst_region: dstRegion,
        to_side: toSide,
        hide_unprofitable: hideUnprofitable,
        min_liquidity: minLiquidity,
        min_profit: minProfit,
        min_margin: minMargin,
        keyword,
      },
    });
    askAi(
      t("trade.ai.buildPrompt", {
        srcRegion,
        fromSide,
        dstRegion,
        toSide,
        minLiquidity,
        minProfit: minProfit ? t("trade.ai.promptMinProfit", { value: minProfit }) : "",
        minMargin: minMargin ? t("trade.ai.promptMinMargin", { value: minMargin }) : "",
        hideUnprofitable,
      })
    );
  };

  /** 本地二次筛选（切换只看赚钱的/对手盘/最小价差/毛利/关键词时零延迟响应）。 */
  const visibleRows = useMemo(() => {
    const q = keyword.trim().toLowerCase();
    const mp = minProfit.trim() ? Number(minProfit) : null;
    const mm = minMargin.trim() ? Number(minMargin) : null;

    return rawRows.filter((r) => {
      if (hideUnprofitable && Number(r.spread ?? 0) <= 0) return false;
      if (minLiquidity > 0 && Math.min(Number(r.va ?? 0), Number(r.vb ?? 0)) < minLiquidity) return false;
      if (mp !== null && Number.isFinite(mp) && Number(r.spread ?? 0) < mp) return false;
      if (mm !== null && Number.isFinite(mm) && Number(r.margin_pct ?? 0) < mm) return false;
      if (q) {
        const hay = `${r.z ?? ""} ${r.e ?? ""} ${r.name ?? ""} ${r.en_name ?? ""} ${r.id ?? r.type_id}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [rawRows, hideUnprofitable, minLiquidity, minProfit, minMargin, keyword]);

  const presentCategories = useMemo(() => {
    const s = new Set<string>();
    for (const r of rawRows) {
      if (r.category) s.add(r.category);
    }
    return s;
  }, [rawRows]);

  const visibleTreeRows = useMemo<FlatTreeRow[]>(() => {
    const out: FlatTreeRow[] = [];
    const hiddenDepths: number[] = [];
    const hasFilterSignal = hasCalculated && rawRows.length > 0 && presentCategories.size > 0;

    for (const n of treeIndex.ordered) {
      while (hiddenDepths.length > 0 && n.depth <= hiddenDepths[hiddenDepths.length - 1]!) {
        hiddenDepths.pop();
      }
      if (hiddenDepths.length > 0) continue;

      const expanded = expandedIds.has(n.id);
      const isEmpty = hasFilterSignal && !n.hasChildren && !presentCategories.has(n.name);
      out.push({
        id: n.id,
        parent: n.parent,
        name: n.name,
        depth: n.depth,
        hasChildren: n.hasChildren,
        expanded,
        empty: isEmpty,
      });

      if (n.hasChildren && !expanded) {
        hiddenDepths.push(n.depth);
      }
    }
    return out;
  }, [treeIndex.ordered, expandedIds, hasCalculated, rawRows.length, presentCategories]);

  const toggleTreeNode = (id: number) => {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const selectTreeNode = (node: FlatTreeRow) => {
    setSelectedTreeId(node.id);
    setSelectedTreeName(node.name);
    setSelectedTopCatId(0);
    if (hasCalculated) {
      void runRank({ treeId: node.id, topCatId: 0 });
    } else {
      setDirtyHint(t("trade.hint.selectCategory", { name: node.name }));
    }
  };

  const clearTreeSelection = () => {
    if (selectedTreeId < 0) return;
    setSelectedTreeId(-1);
    setSelectedTreeName("");
    if (hasCalculated) {
      void runRank({ treeId: -1 });
    }
  };

  const addToCart = useCallback(
    async (row: TradeRow) => {
      try {
        const res = await apiSend<{ ok: boolean; message?: string; summary?: CartSummary }>(
          "POST",
          "/api/commerce/trade/cart/items",
          {
            type_id: row.type_id ?? row.id,
            name: row.z || row.name,
            en_name: row.e || row.en_name || "",
            src_region: srcRegion,
            dst_region: dstRegion,
            from_mode: fromSide,
            to_mode: toSide,
            buy_price: row.pa,
            sell_price: row.pb,
            spread: row.spread,
            volume: row.v,
            qty: 1,
          }
        );
        if (res.summary) setCartSummary(res.summary);
        setHintText(res.message || t("trade.hint.addedToCart", { name: row.z || row.name }));
        pushToast(
          res.ok ? t("trade.toast.addedToCart") : t("trade.toast.notAddedToCart"),
          res.message || `${row.z || row.name} (${srcRegion} → ${dstRegion})`,
          res.ok ? "success" : "warning"
        );
      } catch (err) {
        pushToast(t("trade.toast.addToCartFailed"), String(err), "error");
      }
    },
    [srcRegion, dstRegion, fromSide, toSide, pushToast, t]
  );

  const addToWatchlist = useCallback(
    async (row: TradeRow) => {
      const tid = row.type_id ?? row.id;
      try {
        await apiSend("POST", "/api/pulse/watchlist", {
          type_id: tid,
          region: dstRegion,
          note: t("trade.watchlist.note", { srcRegion, dstRegion }),
        });
        pushToast(t("trade.toast.addedToWatchlist"), row.z || row.name || `#${tid}`, "success");
      } catch (err) {
        pushToast(t("trade.toast.addToWatchlistFailed"), String(err), "error");
      }
    },
    [srcRegion, dstRegion, pushToast, t]
  );

  const handleTopCatChange = (nextId: number) => {
    setSelectedTopCatId(nextId);
    if (selectedTreeId >= 0) {
      setSelectedTreeId(-1);
      setSelectedTreeName("");
    }
    invalidate();
  };

  const handleHideUnprofitableChange = (checked: boolean) => {
    setHideUnprofitable(checked);
    if (hasCalculated && !checked) {
      setDirtyHint(t("trade.hint.relaxedProfitable"));
    }
  };

  const handleMinLiquidityChange = (next: number) => {
    if (hasCalculated && next < minLiquidity) {
      setDirtyHint(t("trade.hint.relaxedLiquidity"));
    }
    setMinLiquidity(next);
  };

  const handleChangeDaysChange = (value: string) => {
    setChangeDays(Math.max(1, Math.min(90, Number(value) || 7)));
    if (hasCalculated) setDirtyHint(t("trade.hint.changeDays"));
  };

  const handleOpenAdvice = (row: TradeRow) => {
    const tid = row.type_id ?? row.id;
    const name = row.z || row.name || "";
    const displayName = name || t("trade.window.selectItem");
    if (isDesktopEnv()) {
      void openToolWindow(
        `market-advice:${tid || "search"}`,
        `/window/market-advice?typeId=${tid || ""}&itemName=${encodeURIComponent(name)}&region=${encodeURIComponent(dstRegion)}`,
        t("trade.window.adviceTitle", { name: displayName }),
        560,
        460,
        false
      );
    } else {
      setAdviceTarget({ typeId: tid, name });
    }
  };

  const handleOpenCart = () => {
    void openToolWindow("trade-cart", "/window/trade-cart", t("trade.window.cartTitle"), 820, 560, true);
  };

  const statusText = useMemo(() => {
    if (loading) return t("trade.status.calculating");
    if (dirtyHint) return dirtyHint;
    if (!hasCalculated) return t("trade.status.ready");
    const rowPart =
      visibleRows.length !== totalRaw
        ? t("trade.status.rowsFiltered", { rows: visibleRows.length, total: totalRaw })
        : t("trade.status.rows", { rows: visibleRows.length });
    const ageA = formatAgeText(fetchTimes[srcRegion]);
    const ageB = formatAgeText(fetchTimes[dstRegion]);
    return `${rowPart}  ·  ${srcRegion} ${ageA} / ${dstRegion} ${ageB}`;
  }, [loading, dirtyHint, hasCalculated, visibleRows.length, totalRaw, fetchTimes, srcRegion, dstRegion, t]);

  const cartSummaryText = useMemo(() => {
    if (!cartSummary.count) return t("trade.cart.empty");
    return t("trade.cart.summary", {
      items: cartSummary.count,
      amount: fmtNum(cartSummary.amount, 0),
      volume: fmtNum(cartSummary.volume, 2),
    });
  }, [cartSummary, t]);

  const emptyText = useMemo(() => {
    if (loading) return t("trade.status.calculating");
    if (dirtyHint) return dirtyHint;
    if (!hasCalculated) return t("trade.empty.noData");
    if (selectedTreeId >= 0) {
      return t("trade.empty.categoryNoMatch", { name: selectedTreeName });
    }
    return t("trade.empty.filterNoMatch");
  }, [loading, dirtyHint, hasCalculated, selectedTreeId, selectedTreeName, t]);

  const adviceDialogProps = {
    open: Boolean(adviceTarget),
    onOpenChange: (o: boolean) => {
      if (!o) setAdviceTarget(null);
    },
    onAskAi: (prompt: string) => askAi(prompt),
    typeId: adviceTarget?.typeId ?? 0,
    itemName: adviceTarget?.name ?? "",
    region: dstRegion,
  };

  return {
    srcRegion,
    dstRegion,
    fromSide,
    toSide,
    topCategories,
    selectedTopCatId,
    hideUnprofitable,
    minLiquidity,
    minProfit,
    setMinProfit,
    minMargin,
    setMinMargin,
    changeDays,
    keyword,
    setKeyword,
    hasCalculated,
    dirtyHint,
    hintText,
    selectedTreeId,
    loading,
    cartSummary,
    cartSummaryText,
    statusText,
    emptyText,
    adviceDialogProps,
    visibleRows,
    visibleTreeRows,
    handleSrcRegionChange,
    handleDstRegionChange,
    handleFromSideChange,
    handleToSideChange,
    handleSwapDirection,
    handleAiBuild,
    handleRunRank: () => {
      void runRank();
    },
    handleTopCatChange,
    handleHideUnprofitableChange,
    handleMinLiquidityChange,
    handleChangeDaysChange,
    toggleTreeNode,
    selectTreeNode,
    clearTreeSelection,
    addToCart,
    addToWatchlist,
    handleOpenAdvice,
    handleOpenCart,
  };
}
