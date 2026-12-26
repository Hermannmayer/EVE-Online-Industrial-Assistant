/** 市场贸易套利页的状态、请求、事件与派生数据。 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { apiGet, apiSend, fmtNum } from "../../../lib/api";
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
  const [topCategories, setTopCategories] = useState<TopCategory[]>([{ id: 0, name: "全部品类" }]);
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
    void apiGet<{ items?: MarketTreeNode[]; categories?: TopCategory[] }>("/api/commerce/trade/market-tree")
      .then((res) => {
        setTreeNodes(Array.isArray(res.items) ? res.items : []);
        const cats = Array.isArray(res.categories) && res.categories.length > 0
          ? res.categories
          : [{ id: 0, name: "全部品类" }];
        setTopCategories(cats);
      })
      .catch((err) => {
        pushToast("读取市场分类失败", String(err), "error");
      });
  }, [pushToast]);

  const loadCartSummary = useCallback(() => {
    void apiGet<{ summary?: CartSummary }>("/api/commerce/trade/cart")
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
    loadCartSummary();
  }, [cartTick, loadCartSummary]);

  useEffect(() => {
    if (prevPricesTick.current === pricesTick) return;
    prevPricesTick.current = pricesTick;
    if (hasCalculated) {
      setDirtyHint("行情已更新，点「开始计算」重新计算最新价差");
    }
  }, [pricesTick, hasCalculated]);

  /** 作废当前结果，提示需手动点击「开始计算」。 */
  const invalidate = useCallback((reason = "参数已改，点「开始计算」重新算") => {
    genRef.current += 1;
    setLoading(false);
    setRawRows([]);
    setTotalRaw(0);
    setHasCalculated(false);
    setDirtyHint(reason);
  }, []);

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
        setDirtyHint(`排行失败: ${String(err)}`);
        setHintText("请稍后重试；若正在更新价格，请等待更新完成");
        pushToast("计算价差失败", String(err), "error");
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
      label: `航线：${srcRegion}→${dstRegion}`,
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
      `请调用 trade.batch_plan 为航线 ${srcRegion}（${fromSide}）→ ${dstRegion}（${toSide}）做智能配载选品（筛选条件：最低流动性 ${minLiquidity}，${
        minProfit ? `最低利润 ${minProfit}，` : ""
      }${minMargin ? `最低利润率 ${minMargin}%，` : ""}隐藏亏损=${hideUnprofitable}），兼顾资金周转与货舱体积并输出 trade_cart_apply 提案。`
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
      setDirtyHint(`已选分类「${node.name}」，点「开始计算」查看排行`);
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
        setHintText(res.message || `已加入购物车：${row.z || row.name}`);
        pushToast(
          res.ok ? "已加入购物车" : "未加入购物车",
          res.message || `${row.z || row.name} (${srcRegion} → ${dstRegion})`,
          res.ok ? "success" : "warning"
        );
      } catch (err) {
        pushToast("加入购物车失败", String(err), "error");
      }
    },
    [srcRegion, dstRegion, fromSide, toSide, pushToast]
  );

  const addToWatchlist = useCallback(
    async (row: TradeRow) => {
      const tid = row.type_id ?? row.id;
      try {
        await apiSend("POST", "/api/pulse/watchlist", {
          type_id: tid,
          region: dstRegion,
          note: `贸易套利 ${srcRegion}→${dstRegion}`,
        });
        pushToast("已加入关注列表", row.z || row.name || `#${tid}`, "success");
      } catch (err) {
        pushToast("加入关注失败", String(err), "error");
      }
    },
    [srcRegion, dstRegion, pushToast]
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
      setDirtyHint("已放宽「只看赚钱的」，点「开始计算」可获取更多条目");
    }
  };

  const handleMinLiquidityChange = (next: number) => {
    if (hasCalculated && next < minLiquidity) {
      setDirtyHint("已放宽对手盘门槛，点「开始计算」可获取更多条目");
    }
    setMinLiquidity(next);
  };

  const handleChangeDaysChange = (value: string) => {
    setChangeDays(Math.max(1, Math.min(90, Number(value) || 7)));
    if (hasCalculated) setDirtyHint("变化天数已改，点「开始计算」重新算");
  };

  const handleOpenAdvice = (row: TradeRow) => {
    const tid = row.type_id ?? row.id;
    const name = row.z || row.name || "";
    if (isDesktopEnv()) {
      void openToolWindow(
        `market-advice:${tid || "search"}`,
        `/window/market-advice?typeId=${tid || ""}&itemName=${encodeURIComponent(name)}&region=${encodeURIComponent(dstRegion)}`,
        `挂单建议 — ${name || "选择物品"}`,
        560,
        460,
        false
      );
    } else {
      setAdviceTarget({ typeId: tid, name });
    }
  };

  const handleOpenCart = () => {
    void openToolWindow("trade-cart", "/window/trade-cart", "贸易购物车 (置顶)", 820, 560, true);
  };

  const statusText = useMemo(() => {
    if (loading) return "正在计算排行...";
    if (dirtyHint) return dirtyHint;
    if (!hasCalculated) return "选好两个贸易中心，点「开始计算」";
    const rowPart =
      visibleRows.length !== totalRaw
        ? `${visibleRows.length} / ${totalRaw} 行（已筛选）`
        : `${visibleRows.length} 行`;
    const ageA = formatAgeText(fetchTimes[srcRegion]);
    const ageB = formatAgeText(fetchTimes[dstRegion]);
    return `${rowPart}  ·  ${srcRegion} ${ageA} / ${dstRegion} ${ageB}`;
  }, [loading, dirtyHint, hasCalculated, visibleRows.length, totalRaw, fetchTimes, srcRegion, dstRegion]);

  const cartSummaryText = useMemo(() => {
    if (!cartSummary.count) return "购物车为空";
    return `购物车 ${cartSummary.count} 项 · 金额 ${fmtNum(cartSummary.amount, 0)} · 体积 ${fmtNum(cartSummary.volume, 2)} m³`;
  }, [cartSummary]);

  const emptyText = useMemo(() => {
    if (loading) return "正在计算排行...";
    if (dirtyHint) return dirtyHint;
    if (!hasCalculated) return "还没有数据 — 选好两个贸易中心，点「开始计算」";
    if (selectedTreeId >= 0) {
      return `「${selectedTreeName}」下没有符合条件的物品 — 换分类或放宽「筛选项」`;
    }
    return "当前筛选下没有符合条件的物品 — 放宽「筛选项」，或点「开始计算」重算";
  }, [loading, dirtyHint, hasCalculated, selectedTreeId, selectedTreeName]);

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
