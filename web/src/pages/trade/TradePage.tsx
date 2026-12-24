/**
 * 市场贸易套利页 TradePage：1:1 复刻 ui_qml TradePage，含左侧 170px market_tree、手动计算生命周期、12 列排行表与购物车联动。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtNum } from "../../lib/api";
import { copyToClipboard, isDesktopEnv, openToolWindow } from "../../lib/desktop";
import { TRADE_HUBS } from "../../theme/tokens";
import { RhineButton, RhineInput, RhineSearchField } from "../../components/ui/RhineControls";
import { RhineDataTable } from "../../components/table/RhineDataTable";
import { useShellStore } from "../../stores/useShellStore";
import { MarketAdviceDialog } from "../../components/dialogs/ExtendedDialogs";

interface MarketTreeNode {
  id: number;
  parent_id: number | null;
  name: string;
}

interface TopCategory {
  id: number;
  name: string;
}

interface FlatTreeRow {
  id: number;
  parent: number | null;
  name: string;
  depth: number;
  hasChildren: boolean;
  expanded: boolean;
  empty: boolean;
}

interface TradeRow {
  id: number;
  type_id: number;
  icon_url: string;
  z: string;
  e: string;
  name: string;
  en_name: string;
  category: string;
  pa: number;
  pb: number;
  spread: number;
  margin_pct: number;
  v: number;
  pm3: number | null;
  chg: number | null;
  chg_days: number;
  vola: number | null;
  volb: number | null;
  va: number;
  vb: number;
}

interface CartSummary {
  count: number;
  amount: number;
  volume: number;
  profit: number;
}

const DASH = "—";
const LIQUIDITY_OPTIONS = [
  { value: 0, label: "不限" },
  { value: 1, label: "两侧 ≥ 1" },
  { value: 10, label: "两侧 ≥ 10" },
  { value: 100, label: "两侧 ≥ 100" },
] as const;

const SIDE_OPTIONS = [
  { value: "sell" as const, label: "卖单" },
  { value: "buy" as const, label: "买单" },
];

/** 格式化 B 侧挂单变化（正数表示挂单减少，即有人吃单）。 */
function formatOrderChange(perDay: number | null | undefined): string {
  if (perDay === null || perDay === undefined || Number.isNaN(Number(perDay))) return DASH;
  const n = Number(perDay);
  if (n === 0) return "0/天";
  const arrow = n > 0 ? "↓" : "↑";
  return `${arrow}${Math.abs(n).toLocaleString("zh-CN", { maximumFractionDigits: 0 })}/天`;
}

/** 将 UTC 时间戳字符串 `YYYY-MM-DD HH:MM:SS` 转为相对时间描述。 */
function formatAgeText(ts: string | null | undefined): string {
  if (!ts) return "无价格";
  const parsed = Date.parse(ts.includes("T") ? ts : `${ts.replace(" ", "T")}Z`);
  if (Number.isNaN(parsed)) return String(ts);
  const minutes = (Date.now() - parsed) / 60000;
  if (minutes < 2) return "刚刚";
  if (minutes < 120) return `${Math.round(minutes)} 分钟前`;
  const hours = minutes / 60;
  if (hours < 48) return `${Math.round(hours)} 小时前`;
  return `${Math.round(hours / 24)} 天前`;
}

/** 按深度优先构建扁平市场树，并返回子树 ID 查询方法。 */
function buildTreeIndex(nodes: MarketTreeNode[]) {
  const childrenMap = new Map<number | null, MarketTreeNode[]>();
  const nodeMap = new Map<number, MarketTreeNode>();
  for (const n of nodes) {
    nodeMap.set(n.id, n);
    const list = childrenMap.get(n.parent_id) ?? [];
    list.push(n);
    childrenMap.set(n.parent_id, list);
  }
  for (const list of childrenMap.values()) {
    list.sort((a, b) => a.name.localeCompare(b.name, "zh-CN"));
  }

  const ordered: { id: number; parent: number | null; name: string; depth: number; hasChildren: boolean }[] = [];
  const walk = (parentId: number | null, depth: number) => {
    const children = childrenMap.get(parentId) ?? [];
    for (const child of children) {
      const hasChildren = (childrenMap.get(child.id)?.length ?? 0) > 0;
      ordered.push({ id: child.id, parent: child.parent_id, name: child.name, depth, hasChildren });
      if (hasChildren) walk(child.id, depth + 1);
    }
  };
  walk(null, 0);

  const getSubtreeIds = (rootId: number): number[] => {
    const out: number[] = [];
    const stack = [rootId];
    while (stack.length > 0) {
      const cur = stack.pop()!;
      out.push(cur);
      const kids = childrenMap.get(cur);
      if (kids) {
        for (const k of kids) stack.push(k.id);
      }
    }
    return out;
  };

  return { ordered, nodeMap, getSubtreeIds };
}

export const TradePage: React.FC = () => {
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
  const [fromSide, setFromSide] = useState<"sell" | "buy">("sell");
  const [toSide, setToSide] = useState<"sell" | "buy">("buy");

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

        const res = await apiGet<{
          items?: TradeRow[];
          total_raw?: number;
          fetch_times?: Record<string, string>;
        }>(`/api/commerce/trade/rank?${params.toString()}`);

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

  /** 精确 12 列（1:1 对齐 ui_qml/models/trade_rank_model.py::COLUMNS）。 */
  const columns = useMemo<ColumnDef<TradeRow, unknown>[]>(
    () => [
      {
        header: "",
        id: "icon",
        size: 36,
        enableSorting: false,
        enableHiding: false,
        meta: { align: "center" },
        cell: (c) => {
          const r = c.row.original;
          return r.icon_url ? (
            <img
              src={r.icon_url}
              alt=""
              width={20}
              height={20}
              loading="lazy"
              className="w-5 h-5 object-contain mx-auto"
              onError={(e) => {
                (e.currentTarget as HTMLImageElement).style.visibility = "hidden";
              }}
            />
          ) : null;
        },
      },
      {
        header: "中文名称",
        id: "z",
        accessorFn: (r) => r.z || r.name || String(r.id),
        size: 170,
        meta: { align: "left", stretch: true },
        cell: (c) => <span className="truncate">{String(c.getValue() || DASH)}</span>,
      },
      {
        header: "英文名称",
        id: "e",
        accessorFn: (r) => r.e || r.en_name || "",
        size: 190,
        meta: { align: "left" },
        cell: (c) => <span className="text-[var(--text-secondary)] truncate">{String(c.getValue() || "")}</span>,
      },
      {
        header: "起点价格",
        id: "pa",
        accessorKey: "pa",
        size: 112,
        meta: {
          align: "right",
          numeric: true,
          tooltip: (r) => `起点(${srcRegion} ${fromSide === "sell" ? "卖单" : "买单"}) 挂单量: ${fmtNum(r.va)}`,
        },
        cell: (c) => {
          const v = Number(c.getValue() ?? 0);
          return v ? fmtNum(v, 2) : DASH;
        },
      },
      {
        header: "终点价格",
        id: "pb",
        accessorKey: "pb",
        size: 112,
        meta: {
          align: "right",
          numeric: true,
          tooltip: (r) => `终点(${dstRegion} ${toSide === "sell" ? "卖单" : "买单"}) 挂单量: ${fmtNum(r.vb)}`,
        },
        cell: (c) => {
          const v = Number(c.getValue() ?? 0);
          return v ? fmtNum(v, 2) : DASH;
        },
      },
      {
        header: "价差",
        id: "spread",
        accessorKey: "spread",
        size: 108,
        meta: {
          align: "right",
          numeric: true,
          tooltip: (r) => `价差: ${fmtNum(r.spread, 2)} ISK · 毛利率: ${Number(r.margin_pct ?? 0).toFixed(2)}%`,
        },
        cell: (c) => {
          const v = Number(c.getValue() ?? 0);
          return fmtNum(v, 2);
        },
      },
      {
        header: "每单位体积",
        id: "v",
        accessorKey: "v",
        size: 92,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const v = Number(c.getValue() ?? 0);
          return v ? fmtNum(v, 2) : DASH;
        },
      },
      {
        header: "每方利润",
        id: "pm3",
        accessorKey: "pm3",
        size: 110,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const raw = c.getValue();
          if (raw === null || raw === undefined || Number.isNaN(Number(raw))) {
            return <span className="text-[var(--text-secondary)]">{DASH}</span>;
          }
          const v = Number(raw);
          const cls = v > 0 ? "text-[var(--accent-green)]" : v < 0 ? "text-[var(--accent-red)]" : "";
          return <span className={cls}>{fmtNum(v, 2)}</span>;
        },
      },
      {
        header: "B侧挂单变化",
        id: "chg",
        accessorKey: "chg",
        size: 118,
        meta: {
          align: "right",
          numeric: true,
          tooltip: (r) => (r.chg_days ? `基于近 ${r.chg_days} 天挂单快照变化` : "暂无挂单历史变化"),
        },
        cell: (c) => {
          const raw = c.getValue();
          if (raw === null || raw === undefined || Number.isNaN(Number(raw))) {
            return <span className="text-[var(--text-secondary)]">{DASH}</span>;
          }
          const v = Number(raw);
          const cls = v > 0 ? "text-[var(--accent-green)]" : v < 0 ? "text-[var(--accent-red)]" : "";
          return <span className={cls}>{formatOrderChange(v)}</span>;
        },
      },
      {
        header: "起点日成交量",
        id: "vola",
        accessorKey: "vola",
        size: 104,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const raw = c.getValue();
          return raw === null || raw === undefined ? (
            <span className="text-[var(--text-secondary)]">{DASH}</span>
          ) : (
            fmtNum(Number(raw), 0)
          );
        },
      },
      {
        header: "终点日成交量",
        id: "volb",
        accessorKey: "volb",
        size: 104,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const raw = c.getValue();
          return raw === null || raw === undefined ? (
            <span className="text-[var(--text-secondary)]">{DASH}</span>
          ) : (
            fmtNum(Number(raw), 0)
          );
        },
      },
      {
        header: "",
        id: "action",
        size: 92,
        enableSorting: false,
        enableHiding: false,
        meta: { align: "center" },
        cell: (c) => (
          <RhineButton
            size="compact"
            onClick={(e) => {
              e.stopPropagation();
              void addToCart(c.row.original);
            }}
          >
            加入购物车
          </RhineButton>
        ),
      },
    ],
    [srcRegion, dstRegion, fromSide, toSide, addToCart]
  );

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

  return (
    <div className="flex flex-col w-full h-full min-h-0 bg-[var(--page-bg)]">
      {/* 1. 页面工具栏 */}
      <div className="flex items-center justify-between gap-2 px-2 py-2 shrink-0 flex-wrap">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-[12px] text-[var(--text-primary)]">从</span>
          <select
            aria-label="起点贸易中心"
            value={srcRegion}
            onChange={(e) => {
              setSrcRegion(e.target.value);
              invalidate();
            }}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] min-w-[116px]"
          >
            {TRADE_HUBS.map((h) => (
              <option key={h.name} value={h.name}>
                {h.label}
              </option>
            ))}
          </select>
          <select
            aria-label="起点买卖方向"
            value={fromSide}
            onChange={(e) => {
              setFromSide(e.target.value as "sell" | "buy");
              invalidate();
            }}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] w-[76px]"
          >
            {SIDE_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
          <span className="text-[12px] text-[var(--text-primary)]">到</span>
          <select
            aria-label="终点贸易中心"
            value={dstRegion}
            onChange={(e) => {
              setDstRegion(e.target.value);
              invalidate();
            }}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] min-w-[116px]"
          >
            {TRADE_HUBS.map((h) => (
              <option key={h.name} value={h.name}>
                {h.label}
              </option>
            ))}
          </select>
          <select
            aria-label="终点买卖方向"
            value={toSide}
            onChange={(e) => {
              setToSide(e.target.value as "sell" | "buy");
              invalidate();
            }}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] w-[76px]"
          >
            {SIDE_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
          <RhineButton size="compact" onClick={handleSwapDirection} title="同时交换星域与买卖方向">
            ⇄ 切换方向
          </RhineButton>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <RhineButton
            icon="star"
            onClick={() => {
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
            }}
          >
            AI 智能配载选品
          </RhineButton>
          <RhineButton variant="primary" disabled={loading} onClick={() => void runRank()}>
            {loading ? "计算中…" : "开始计算"}
          </RhineButton>
        </div>
      </div>

      {/* 2. 筛选项行 */}
      <div className="flex items-center gap-2 px-2 pb-1 shrink-0 flex-wrap text-[12px]">
        <span className="text-[var(--text-primary)]">筛选项：</span>
        <select
          aria-label="顶级市场品类"
          value={selectedTopCatId}
          onChange={(e) => {
            const nextId = Number(e.target.value);
            setSelectedTopCatId(nextId);
            if (selectedTreeId >= 0) {
              setSelectedTreeId(-1);
              setSelectedTreeName("");
            }
            invalidate();
          }}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] w-[150px]"
        >
          {topCategories.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>

        <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={hideUnprofitable}
            onChange={(e) => {
              const checked = e.target.checked;
              setHideUnprofitable(checked);
              if (hasCalculated && !checked) {
                setDirtyHint("已放宽「只看赚钱的」，点「开始计算」可获取更多条目");
              }
            }}
            className="accent-[var(--primary)]"
          />
          <span>只看赚钱的</span>
        </label>

        <select
          aria-label="对手盘挂单量下限"
          value={minLiquidity}
          onChange={(e) => {
            const next = Number(e.target.value);
            if (hasCalculated && next < minLiquidity) {
              setDirtyHint("已放宽对手盘门槛，点「开始计算」可获取更多条目");
            }
            setMinLiquidity(next);
          }}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] w-[124px]"
        >
          {LIQUIDITY_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>

        <RhineInput
          label="最小价差"
          type="number"
          value={minProfit}
          onChange={(e) => setMinProfit(e.target.value)}
          placeholder="不限"
          className="w-20"
        />
        <RhineInput
          label="最小毛利%"
          type="number"
          value={minMargin}
          onChange={(e) => setMinMargin(e.target.value)}
          placeholder="不限"
          className="w-16"
        />
        <RhineInput
          label="变化天数"
          type="number"
          min={1}
          max={90}
          value={changeDays}
          onChange={(e) => {
            setChangeDays(Math.max(1, Math.min(90, Number(e.target.value) || 7)));
            if (hasCalculated) setDirtyHint("变化天数已改，点「开始计算」重新算");
          }}
          className="w-14"
        />
        <RhineSearchField
          value={keyword}
          onChange={setKeyword}
          onSubmit={() => void runRank()}
          placeholder="搜索物品..."
          className="w-36"
        />
        <span className="text-[11px] text-[var(--text-secondary)]">（对手盘：两侧在所选价位的挂单量）</span>
      </div>

      {hintText && (
        <div className="px-3 pb-1 text-[11px] text-[var(--text-secondary)] truncate shrink-0">
          {hintText}
        </div>
      )}

      {/* 3. 主工作区：左 170px 市场分类树 + 右 12 列排行表 */}
      <div className="flex-1 min-h-0 flex gap-2 px-2 pb-2">
        <aside className="w-[170px] shrink-0 h-full bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] flex flex-col min-h-0">
          <div className="flex items-center justify-between px-2 py-1 border-b border-[var(--border)] shrink-0">
            <span className="text-[11px] text-[var(--text-primary)] truncate">市场分类</span>
            <button
              type="button"
              onClick={clearTreeSelection}
              className={`text-[11px] cursor-pointer ${
                selectedTreeId >= 0 ? "text-[var(--primary)] hover:underline" : "text-[var(--text-secondary)]"
              }`}
            >
              全部
            </button>
          </div>
          <div className="flex-1 min-h-0 overflow-y-auto py-0.5">
            {visibleTreeRows.length === 0 ? (
              <div className="p-2 text-[11px] text-[var(--text-secondary)] text-center">无分类节点</div>
            ) : (
              visibleTreeRows.map((node) => {
                const selected = selectedTreeId === node.id;
                return (
                  <div
                    key={node.id}
                    className={`flex items-center h-[22px] pr-1.5 text-[11px] cursor-pointer select-none transition-colors ${
                      selected
                        ? "bg-[var(--row-selected-bg)] text-[var(--text-bright)] border-l-2 border-[var(--primary)]"
                        : node.empty
                        ? "text-[var(--text-secondary)]/65 hover:bg-[var(--row-hover-bg)]"
                        : "text-[var(--text-primary)] hover:bg-[var(--row-hover-bg)]"
                    }`}
                  >
                    <button
                      type="button"
                      className="w-4 h-full flex items-center justify-center shrink-0 text-[var(--text-secondary)] cursor-pointer"
                      onClick={(e) => {
                        e.stopPropagation();
                        if (node.hasChildren) toggleTreeNode(node.id);
                      }}
                    >
                      {node.hasChildren ? (node.expanded ? "▾" : "▸") : ""}
                    </button>
                    <div
                      className="flex-1 truncate"
                      style={{ paddingLeft: node.depth * 10 }}
                      title={node.name}
                      onClick={() => selectTreeNode(node)}
                    >
                      {node.name}
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </aside>

        <div className="flex-1 min-w-0 min-h-0 border border-[var(--border)] rounded-[2px] overflow-hidden bg-[var(--bg-surface)]">
          <RhineDataTable
            data={visibleRows}
            columns={columns}
            persistKey="trade_rank_v3"
            rowHeight={26}
            initialSorting={[{ id: "pm3", desc: true }]}
            getRowId={(r) => String(r.id ?? r.type_id)}
            emptyText={emptyText}
            onRowDoubleClick={(row) => void addToCart(row)}
            getContextMenu={(row) => [
              { label: "加入贸易购物车", onClick: () => void addToCart(row) },
              { label: "加入关注列表", onClick: () => void addToWatchlist(row) },
              {
                label: "挂单建议 (1-tick)",
                onClick: () => {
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
                },
              },
              { separator: true, label: "" },
              { label: "复制物品名称", onClick: () => void copyToClipboard(row.z || row.name) },
              { label: "复制英文名称", onClick: () => void copyToClipboard(row.e || row.en_name || "") },
              { label: "复制 Type ID", onClick: () => void copyToClipboard(String(row.type_id ?? row.id)) },
            ]}
          />
        </div>
      </div>

      {/* 4. 页面状态栏 */}
      <div className="h-[28px] shrink-0 px-3 bg-[var(--bg-surface)] border-t border-[var(--border)] flex items-center justify-between gap-2 text-[11px]">
        <span className={`truncate ${dirtyHint ? "text-[var(--accent-yellow)]" : "text-[var(--text-secondary)]"}`}>
          {statusText}
        </span>
        <span className="text-[var(--text-primary)] tabular-nums shrink-0">{cartSummaryText}</span>
      </div>

      {/* 5. 页面功能按钮栏 */}
      <div className="flex items-center justify-end gap-2 px-2 py-1.5 shrink-0 bg-[var(--page-bg)]">
        <RhineButton
          icon="sailboat"
          onClick={() => void openToolWindow("trade-cart", "/window/trade-cart", "贸易购物车 (置顶)", 820, 560, true)}
        >
          购物车{cartSummary.count > 0 ? ` (${cartSummary.count})` : ""}
        </RhineButton>
      </div>

      <MarketAdviceDialog {...adviceDialogProps} />
    </div>
  );
};
