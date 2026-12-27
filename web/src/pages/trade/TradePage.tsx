/**
 * TradePage — 跨区跑商实战工作台：
 * - 自运 / 外包快递双模式与白话交易方式（立即套现 / 主流铺货 / 挂单蹲收）
 * - 主筛选行 + 可折叠「更多筛选」（净利率 / 日成交额 / 日单数 / 日成交量 / 积压天数 / 单趟净利 / 单件体积 / 操纵单过滤）
 * - 全列点击表头升/降序排序 + 终点卖单积压诊断 + 清仓速度色标
 * - 单链路直连后端「交易购物车」（按当前航线与模式隔离同步，不再有本地重复配载）
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { apiGet, apiSend, fmtEvePrice, fmtNum } from "../../lib/api";
import { TRADE_HUBS } from "../../theme/tokens";
import { MarketTreeDrawer } from "../../components/commerce/MarketTreeDrawer";
import { MetaGroupFilter } from "../../components/commerce/MetaGroupFilter";
import { RhineBadge, RhineButton, RhineSearchField } from "../../components/ui/RhineControls";
import { ItemIcon } from "../../components/ui/RhineIcon";
import { useShellStore } from "../../stores/useShellStore";
import type { CartRow } from "../windows/commerce/types";

interface HaulingItem {
  type_id: number;
  zh_name: string;
  en_name: string;
  name: string;
  icon_url: string;
  unit_volume: number;
  src_price: number;
  dst_price: number;
  dst_7d_avg: number;
  price_deviation_pct: number;
  src_avail_vol: number;
  dst_avail_vol: number;
  dst_daily_vol: number;
  dst_daily_orders: number;
  dst_daily_isk: number;
  dst_backlog_days: number;
  dst_fill_ease: "fast" | "medium" | "slow";
  unit_net_profit: number;
  net_margin_pct: number;
  suggested_qty: number;
  cargo_m3: number;
  total_cost_isk: number;
  trip_net_profit: number;
  jumps: number;
  isk_per_jump: number;
  isk_per_m3_jump: number;
  est_days_to_sell: number;
  turnover_score: number;
  risk_flags: string[];
}

interface HighRiskSystem {
  system_id: number;
  name: string;
  security: number;
  ship_kills: number;
  pod_kills: number;
}

interface DepthVerifyResult {
  type_id: number;
  max_executable_qty: number;
  weighted_buy_price: number;
  weighted_sell_price: number;
  verified_unit_profit: number;
  verified_net_profit: number;
  verified_isk_per_jump: number;
  warnings: string[];
}

const SHIP_PRESETS = [
  { id: "br", label: "偷运舰 (10k m³ / 15亿)", cap: 10000, col: 1_500_000_000 },
  { id: "dst", label: "深空运输 (62.5k m³ / 15亿)", cap: 62500, col: 1_500_000_000 },
  { id: "t1", label: "常规工业 (25k m³ / 2亿)", cap: 25000, col: 200_000_000 },
  { id: "freighter", label: "货舰 (850k m³ / 30亿)", cap: 850000, col: 3_000_000_000 },
] as const;

const STRATEGY_OPTIONS = [
  { id: "instant_flip", label: "立即套现", tip: "起点直买 → 终点砸买单（0天秒回款）" },
  { id: "hub_seeding", label: "主流铺货", tip: "起点直买 → 终点挂卖单（推荐主力）" },
  { id: "slow_buy", label: "挂单蹲收", tip: "起点挂买单 → 终点挂卖单（利润最高）" },
] as const;

function fmtCompactIsk(v: number): string {
  const abs = Math.abs(v);
  if (abs >= 1_000_000_000) return `${(v / 1_000_000_000).toFixed(2)}B`;
  if (abs >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) return `${(v / 1_000).toFixed(0)}K`;
  return String(Math.round(v));
}

function normCartType(raw?: string): string {
  if (raw === "hauling_order") return "hauling_order";
  if (raw === "station_buy" || raw === "buy_order") return "station_buy";
  if (raw === "station_sell" || raw === "sell_order") return "station_sell";
  return "hauling_buy";
}

export interface TradePageProps {
  active?: boolean;
}

export const TradePage: React.FC<TradePageProps> = ({ active = true }) => {
  const pushToast = useShellStore((s) => s.pushToast);
  const cartTick = useShellStore((s) => s.eventVersion.trade_cart_changed || 0);

  const [srcRegion, setSrcRegion] = useState("Jita");
  const [dstRegion, setDstRegion] = useState("Amarr");
  const [strategy, setStrategy] = useState<"instant_flip" | "hub_seeding" | "slow_buy">("hub_seeding");
  const [transportMode, setTransportMode] = useState<"self" | "courier">("self");
  const [shipPreset, setShipPreset] = useState<string>("dst");
  const [shipCap, setShipCap] = useState(62500);
  const [maxCol, setMaxCol] = useState(1_500_000_000);
  const [budgetIsk, setBudgetIsk] = useState(1_000_000_000);
  const [singleBudgetPct, setSingleBudgetPct] = useState(25);
  const [courierPerM3, setCourierPerM3] = useState(1000);
  const [courierPerJump, setCourierPerJump] = useState(0);
  const [courierColPct, setCourierColPct] = useState(1.0);
  const [courierPreset, setCourierPreset] = useState<"public" | "per_jump" | "freighter" | "custom">("public");

  const [moreOpen, setMoreOpen] = useState(false);
  const [avoidLowsec, setAvoidLowsec] = useState(true);
  const [avoidGank, setAvoidGank] = useState(true);
  const [filterAnomalies, setFilterAnomalies] = useState(true);
  const [maxPriceDeviationPct, setMaxPriceDeviationPct] = useState(35);
  const [dstHistoryCoverage, setDstHistoryCoverage] = useState<number | null>(null);
  const [syncingHistory, setSyncingHistory] = useState(false);
  const [minNetMarginPct, setMinNetMarginPct] = useState(0);
  const [maxSellDays, setMaxSellDays] = useState<number>(7);
  const [minDailyIsk, setMinDailyIsk] = useState<number>(10_000_000);
  const [minDailyOrders, setMinDailyOrders] = useState<number>(3);
  const [minDstDailyVol, setMinDstDailyVol] = useState<number>(0);
  const [maxBacklogDays, setMaxBacklogDays] = useState<number>(0);
  const [minTripProfit, setMinTripProfit] = useState<number>(0);
  const [maxUnitVolume, setMaxUnitVolume] = useState<number>(0);
  const [metaGroups, setMetaGroups] = useState<number[]>([]);
  const [selectedGroupId, setSelectedGroupId] = useState<number | null>(null);
  const [selectedGroupName, setSelectedGroupName] = useState<string>("");
  const [treeOpen, setTreeOpen] = useState(false);
  const [keyword, setKeyword] = useState("");
  const [sortBy, setSortBy] = useState("turnover_score");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");

  const [jumps, setJumps] = useState(0);
  const [highRisk, setHighRisk] = useState<HighRiskSystem[]>([]);
  const [rows, setRows] = useState<HaulingItem[]>([]);
  const [totalMatched, setTotalMatched] = useState(0);
  const [elapsedMs, setElapsedMs] = useState(0);
  const [loading, setLoading] = useState(false);
  const [selectedRow, setSelectedRow] = useState<HaulingItem | null>(null);
  const [verifyData, setVerifyData] = useState<DepthVerifyResult | null>(null);
  const [verifying, setVerifying] = useState(false);

  const [allCartItems, setAllCartItems] = useState<CartRow[]>([]);

  const abortRef = useRef<AbortController | null>(null);
  const verifyReqIdRef = useRef(0);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const currentListType = strategy === "slow_buy" ? "hauling_order" : "hauling_buy";

  const virtualizer = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => 46,
    overscan: 12,
  });

  useEffect(() => {
    if (active) virtualizer.measure();
  }, [active, virtualizer]);

  const loadCart = useCallback(async () => {
    try {
      const res = await apiGet<{ items?: CartRow[] }>("/api/commerce/trade/cart");
      setAllCartItems(res.items || []);
    } catch {
      // ignore transient cart load failure
    }
  }, []);

  useEffect(() => {
    if (!active) return;
    void loadCart();
  }, [active, cartTick, loadCart]);

  const scopeCartItems = useMemo(
    () =>
      allCartItems.filter(
        (it) =>
          normCartType(it.list_type) === currentListType &&
          it.from_hub === srcRegion &&
          it.to_hub === dstRegion
      ),
    [allCartItems, currentListType, srcRegion, dstRegion]
  );

  const scopeCartByTypeId = useMemo(() => {
    const map = new Map<number, CartRow>();
    for (const it of scopeCartItems) map.set(it.type_id, it);
    return map;
  }, [scopeCartItems]);

  const scopeSummary = useMemo(() => {
    let cargo = 0;
    let cost = 0;
    let profit = 0;
    for (const it of scopeCartItems) {
      if (it.checked || it.purchased) continue;
      cargo += it.volume * it.qty;
      cost += (it.cost_basis || it.price_a) * it.qty;
      profit += (it.net_profit ?? it.spread) * it.qty;
    }
    return { count: scopeCartItems.length, cargo, cost, profit };
  }, [scopeCartItems]);

  const loadScan = useCallback(async () => {
    if (abortRef.current) abortRef.current.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setLoading(true);
    const params = new URLSearchParams({
      src_region: srcRegion,
      dst_region: dstRegion,
      strategy,
      ship_capacity_m3: String(shipCap),
      max_collateral_isk: String(maxCol),
      budget_isk: String(budgetIsk),
      max_single_item_budget_pct: String(singleBudgetPct),
      max_sell_days: String(maxSellDays),
      min_daily_isk: String(minDailyIsk),
      min_dst_daily_orders: String(minDailyOrders),
      min_dst_daily_vol: String(minDstDailyVol),
      max_backlog_days: String(maxBacklogDays),
      min_trip_profit: String(minTripProfit),
      max_unit_volume: String(maxUnitVolume),
      min_net_margin_pct: String(minNetMarginPct),
      filter_anomalies: String(filterAnomalies),
      max_price_deviation_pct: String(maxPriceDeviationPct),
      courier_isk_per_m3: transportMode === "courier" ? String(courierPerM3) : "0",
      courier_isk_per_jump: transportMode === "courier" ? String(courierPerJump) : "0",
      courier_collateral_pct: transportMode === "courier" ? String(courierColPct) : "0",
      avoid_lowsec: String(avoidLowsec),
      avoid_gank_systems: String(avoidGank),
      sort_by: sortBy,
      sort_dir: sortDir,
      limit: "500",
    });
    if (metaGroups.length > 0) params.set("meta_groups", metaGroups.join(","));
    if (selectedGroupId) params.set("group_ids", String(selectedGroupId));
    if (keyword.trim()) params.set("q", keyword.trim());

    try {
      const res = await apiGet<{
        jumps: number;
        high_risk_systems: HighRiskSystem[];
        dst_history_coverage?: number;
        total_matched: number;
        elapsed_ms: number;
        items: HaulingItem[];
      }>(`/api/commerce/hauling/scan?${params.toString()}`, { signal: ctrl.signal });
      if (ctrl.signal.aborted) return;
      setJumps(res.jumps || 0);
      setHighRisk(res.high_risk_systems || []);
      setDstHistoryCoverage(typeof res.dst_history_coverage === "number" ? res.dst_history_coverage : null);
      setRows(res.items || []);
      setTotalMatched(res.total_matched || 0);
      setElapsedMs(res.elapsed_ms || 0);
    } catch (err) {
      if (!ctrl.signal.aborted) pushToast("跑商扫描失败", String(err), "error");
    } finally {
      if (!ctrl.signal.aborted) setLoading(false);
    }
  }, [
    srcRegion,
    dstRegion,
    strategy,
    transportMode,
    shipCap,
    maxCol,
    budgetIsk,
    singleBudgetPct,
    courierPerM3,
    courierPerJump,
    courierColPct,
    maxSellDays,
    minDailyIsk,
    minDailyOrders,
    minDstDailyVol,
    maxBacklogDays,
    minTripProfit,
    maxUnitVolume,
    minNetMarginPct,
    filterAnomalies,
    maxPriceDeviationPct,
    avoidLowsec,
    avoidGank,
    metaGroups,
    selectedGroupId,
    keyword,
    sortBy,
    sortDir,
    pushToast,
  ]);

  useEffect(() => {
    const t = window.setTimeout(() => void loadScan(), 200);
    return () => window.clearTimeout(t);
  }, [loadScan]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
      verifyReqIdRef.current += 1;
    };
  }, []);

  const resetFilters = () => {
    setMetaGroups([]);
    setSelectedGroupId(null);
    setSelectedGroupName("");
    setMinNetMarginPct(0);
    setMaxSellDays(7);
    setMinDailyIsk(10_000_000);
    setMinDailyOrders(3);
    setMinDstDailyVol(0);
    setMaxBacklogDays(0);
    setMinTripProfit(0);
    setMaxUnitVolume(0);
    setFilterAnomalies(true);
    setMaxPriceDeviationPct(35);
    setAvoidLowsec(true);
    setAvoidGank(true);
    setSingleBudgetPct(25);
    setKeyword("");
  };

  const triggerHistorySync = async () => {
    if (syncingHistory) return;
    setSyncingHistory(true);
    try {
      await apiSend("POST", "/api/system/data-sync/history?force=true");
      pushToast("已启动历史同步", "正在从 EVE Ref 补齐五大贸易中心近 30 天历史行情，完成后请点刷新", "success");
    } catch (err) {
      pushToast("启动历史同步失败", String(err), "error");
    } finally {
      setSyncingHistory(false);
    }
  };

  const moreActiveCount =
    (minDstDailyVol > 0 ? 1 : 0) +
    (maxBacklogDays > 0 ? 1 : 0) +
    (minTripProfit > 0 ? 1 : 0) +
    (maxUnitVolume > 0 ? 1 : 0) +
    (singleBudgetPct !== 25 ? 1 : 0) +
    (maxPriceDeviationPct !== 35 ? 1 : 0);

  const toggleSort = (col: string) => {
    if (sortBy === col) {
      setSortDir((d) => (d === "desc" ? "asc" : "desc"));
    } else {
      setSortBy(col);
      setSortDir(col === "est_days_to_sell" || col === "dst_backlog_days" ? "asc" : "desc");
    }
  };

  const sortArrow = (col: string) => (sortBy === col ? (sortDir === "desc" ? " ▼" : " ▲") : "");

  const headerBtn = (col: string, label: string, align: "left" | "right" | "center" = "right") => (
    <button
      type="button"
      onClick={() => toggleSort(col)}
      className={`cursor-pointer select-none hover:text-[var(--text-bright)] transition-colors ${
        sortBy === col ? "text-[var(--primary)] font-bold" : ""
      } ${align === "right" ? "text-right w-full" : align === "center" ? "text-center w-full" : "text-left w-full"}`}
    >
      {label}
      {sortArrow(col)}
    </button>
  );

  const handleSelectRow = async (row: HaulingItem) => {
    const reqId = ++verifyReqIdRef.current;
    setSelectedRow(row);
    setVerifyData(null);
    setVerifying(true);
    try {
      const res = await apiSend<{ items: DepthVerifyResult[] }>("POST", "/api/commerce/hauling/verify-depth", {
        src_region: srcRegion,
        dst_region: dstRegion,
        strategy,
        target_qty: Math.max(1, row.suggested_qty),
        type_ids: [row.type_id],
      });
      if (reqId !== verifyReqIdRef.current) return;
      setVerifyData(res.items?.[0] || null);
    } catch {
      if (reqId !== verifyReqIdRef.current) return;
      setVerifyData(null);
    } finally {
      if (reqId === verifyReqIdRef.current) setVerifying(false);
    }
  };

  const toggleCartItem = async (row: HaulingItem, verified?: DepthVerifyResult | null) => {
    const existing = scopeCartByTypeId.get(row.type_id);
    if (existing) {
      try {
        const res = await apiSend<{ items?: CartRow[] }>(
          "DELETE",
          `/api/commerce/trade/cart/items?group_index=${existing.group_index}&row_index=${existing.row_index}`
        );
        setAllCartItems(res.items || []);
        pushToast("已移出购物车", row.name, "info");
      } catch (err) {
        pushToast("移出失败", String(err), "error");
      }
      return;
    }

    const qty = verified && verified.max_executable_qty > 0 ? verified.max_executable_qty : row.suggested_qty;
    try {
      const res = await apiSend<{ items?: CartRow[] }>("POST", "/api/commerce/trade/cart/items", {
        type_id: row.type_id,
        name: row.zh_name || row.name,
        en_name: row.en_name,
        src_region: srcRegion,
        dst_region: dstRegion,
        from_mode: strategy === "slow_buy" ? "buy" : "sell",
        to_mode: strategy === "instant_flip" ? "buy" : "sell",
        buy_price: verified?.weighted_buy_price || row.src_price,
        sell_price: verified?.weighted_sell_price || row.dst_price,
        spread: verified?.verified_unit_profit || row.unit_net_profit,
        net_profit: verified?.verified_unit_profit || row.unit_net_profit,
        volume: row.unit_volume,
        qty,
        list_type: currentListType,
        target_price: verified?.weighted_buy_price || row.src_price,
        cost_basis: verified?.weighted_buy_price || row.src_price,
        breakeven_price: row.dst_price,
        jumps: row.jumps,
      });
      setAllCartItems(res.items || []);
      pushToast("已加入交易购物车", `${row.name} × ${qty}`, "success");
    } catch (err) {
      pushToast("加入失败", String(err), "error");
    }
  };

  const autoFillCart = async () => {
    const capBudget = Math.min(budgetIsk, maxCol);
    const singleCap = capBudget * (singleBudgetPct / 100);
    let usedVol = 0;
    let usedCost = 0;
    const picked: Record<string, unknown>[] = [];
    for (const row of rows) {
      if (picked.length >= 20) break;
      if (row.unit_volume <= 0 || row.src_price <= 0) continue;
      const remVol = shipCap - usedVol;
      const remCost = capBudget - usedCost;
      if (remVol <= 0 || remCost <= 0) break;
      const maxByVol = Math.floor(remVol / row.unit_volume);
      const maxByBudget = Math.floor(Math.min(remCost, singleCap) / row.src_price);
      const qty = Math.min(row.suggested_qty, maxByVol, maxByBudget);
      if (qty <= 0) continue;
      picked.push({
        type_id: row.type_id,
        name: row.zh_name || row.name,
        en_name: row.en_name,
        from_mode: strategy === "slow_buy" ? "buy" : "sell",
        to_mode: strategy === "instant_flip" ? "buy" : "sell",
        buy_price: row.src_price,
        sell_price: row.dst_price,
        spread: row.unit_net_profit,
        net_profit: row.unit_net_profit,
        volume: row.unit_volume,
        qty,
        target_price: row.src_price,
        cost_basis: row.src_price,
        breakeven_price: row.dst_price,
        jumps: row.jumps,
      });
      usedVol += qty * row.unit_volume;
      usedCost += qty * row.src_price;
    }
    try {
      const res = await apiSend<{ items?: CartRow[]; added_count?: number }>("POST", "/api/commerce/trade/cart/items/batch", {
        list_type: currentListType,
        src_region: srcRegion,
        dst_region: dstRegion,
        items: picked,
      });
      setAllCartItems(res.items || []);
      pushToast("已自动拼船写入购物车", `${srcRegion} → ${dstRegion} · 共 ${res.added_count ?? picked.length} 种`, "success");
    } catch (err) {
      pushToast("自动拼船失败", String(err), "error");
    }
  };

  const clearScopeCart = async () => {
    try {
      const qs = new URLSearchParams({
        list_type: currentListType,
        from_hub: srcRegion,
        to_hub: dstRegion,
      });
      const res = await apiSend<{ items?: CartRow[] }>("DELETE", `/api/commerce/trade/cart/scope?${qs.toString()}`);
      setAllCartItems(res.items || []);
      pushToast("已清空本航线购物车", `${srcRegion} → ${dstRegion}`, "info");
    } catch (err) {
      pushToast("清空失败", String(err), "error");
    }
  };

  const currentStrat = STRATEGY_OPTIONS.find((x) => x.id === strategy) || STRATEGY_OPTIONS[1];

  return (
    <div className="flex flex-col w-full h-full min-h-0 bg-[var(--page-bg)] text-[var(--text-primary)]">
      {/* 第 1 层：航线、运力模式、白话策略 */}
      <div className="flex items-center justify-between gap-2 px-3 py-2 border-b border-[var(--border)] bg-[var(--bg-surface)] flex-wrap shrink-0">
        <div className="flex items-center gap-2 flex-wrap">
          <div className="inline-flex border border-[var(--border)] rounded-[2px] overflow-hidden">
            <button
              type="button"
              onClick={() => setTransportMode("self")}
              className={`px-2 py-1 text-[11px] cursor-pointer ${
                transportMode === "self"
                  ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                  : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)]"
              }`}
            >
              自己开船
            </button>
            <button
              type="button"
              onClick={() => setTransportMode("courier")}
              className={`px-2 py-1 text-[11px] cursor-pointer ${
                transportMode === "courier"
                  ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                  : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)]"
              }`}
            >
              外包快递
            </button>
          </div>

          {transportMode === "self" && (
            <select
              value={shipPreset}
              onChange={(e) => {
                const p = SHIP_PRESETS.find((x) => x.id === e.target.value);
                if (p) {
                  setShipPreset(p.id);
                  setShipCap(p.cap);
                  setMaxCol(p.col);
                }
              }}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
            >
              {SHIP_PRESETS.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label}
                </option>
              ))}
            </select>
          )}

          {/* 航线起终点 */}
          <div className="inline-flex items-center gap-1">
            <select
              value={srcRegion}
              onChange={(e) => setSrcRegion(e.target.value)}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
            >
              {TRADE_HUBS.map((h) => (
                <option key={h.name} value={h.name}>
                  {h.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={() => {
                setSrcRegion(dstRegion);
                setDstRegion(srcRegion);
              }}
              title="一键换向查回程"
              className="px-1.5 py-0.5 border border-[var(--border)] rounded-[2px] text-[11px] hover:bg-[var(--row-hover-bg)] cursor-pointer"
            >
              ⇄
            </button>
            <select
              value={dstRegion}
              onChange={(e) => setDstRegion(e.target.value)}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
            >
              {TRADE_HUBS.map((h) => (
                <option key={h.name} value={h.name}>
                  {h.label}
                </option>
              ))}
            </select>
          </div>

          <RhineBadge tone="cyan">{jumps} 跳</RhineBadge>
          {highRisk.length > 0 && (
            <RhineBadge tone="red">高危: {highRisk.map((s) => s.name).join(", ")}</RhineBadge>
          )}

          <div className="inline-flex border border-[var(--border)] rounded-[2px] overflow-hidden">
            {STRATEGY_OPTIONS.map((opt) => (
              <button
                key={opt.id}
                type="button"
                title={opt.tip}
                onClick={() => setStrategy(opt.id)}
                className={`px-2 py-1 text-[11px] cursor-pointer ${
                  strategy === opt.id
                    ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                    : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
          <span className="text-[11px] text-[var(--text-secondary)]">{currentStrat.tip}</span>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <RhineButton size="compact" onClick={() => void autoFillCart()} disabled={rows.length === 0}>
            一键拼满一船
          </RhineButton>
        </div>
      </div>

      {/* 外包快递独立费用设置面板 */}
      {transportMode === "courier" && (
        <div className="flex items-center justify-between gap-3 px-3 py-2 border-b border-[var(--primary)]/40 bg-[var(--primary)]/8 flex-wrap shrink-0 text-[11px]">
          <div className="flex items-center gap-3 flex-wrap">
            <span className="font-semibold text-[var(--primary)]">外包快递费用设置</span>
            <select
              value={courierPreset}
              onChange={(e) => {
                const v = e.target.value as "public" | "per_jump" | "freighter" | "custom";
                setCourierPreset(v);
                if (v === "public") {
                  setCourierPerM3(1000);
                  setCourierPerJump(0);
                  setCourierColPct(1.0);
                  setShipCap(62500);
                  setMaxCol(1_500_000_000);
                } else if (v === "per_jump") {
                  setCourierPerM3(0);
                  setCourierPerJump(1_000_000);
                  setCourierColPct(1.0);
                  setShipCap(62500);
                  setMaxCol(1_500_000_000);
                } else if (v === "freighter") {
                  setCourierPerM3(500);
                  setCourierPerJump(0);
                  setCourierColPct(0.5);
                  setShipCap(850000);
                  setMaxCol(3_000_000_000);
                }
              }}
              className="bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] px-2 py-0.5 text-[11px] text-[var(--text-primary)]"
            >
              <option value="public">公开快递 (1,000 ISK/m³ · 1%抵押)</option>
              <option value="per_jump">高安按跳 (1M/跳 · 1%抵押)</option>
              <option value="freighter">大宗货舰 (500 ISK/m³ · 0.5%抵押)</option>
              <option value="custom">自定义</option>
            </select>
            <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
              <span>每 m³ 运费</span>
              <input
                type="number"
                min={0}
                value={courierPerM3}
                onChange={(e) => {
                  setCourierPreset("custom");
                  setCourierPerM3(Math.max(0, Number(e.target.value) || 0));
                }}
                className="w-16 text-right bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
              />
              <span>ISK</span>
            </label>
            <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
              <span>每跳基础费</span>
              <input
                type="number"
                min={0}
                value={Math.round(courierPerJump / 1_000)}
                onChange={(e) => {
                  setCourierPreset("custom");
                  setCourierPerJump(Math.max(0, Number(e.target.value) || 0) * 1_000);
                }}
                className="w-16 text-right bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
              />
              <span>K</span>
            </label>
            <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
              <span>抵押费率</span>
              <input
                type="number"
                min={0}
                max={10}
                step={0.1}
                value={courierColPct}
                onChange={(e) => {
                  setCourierPreset("custom");
                  setCourierColPct(Math.max(0, Math.min(10, Number(e.target.value) || 0)));
                }}
                className="w-12 text-right bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
              />
              <span>%</span>
            </label>
            <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
              <span>单包上限</span>
              <input
                type="number"
                min={100}
                value={shipCap}
                onChange={(e) => {
                  setCourierPreset("custom");
                  setShipCap(Math.max(100, Number(e.target.value) || 62500));
                }}
                className="w-20 text-right bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
              />
              <span>m³</span>
            </label>
            <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
              <span>抵押上限</span>
              <input
                type="number"
                min={1}
                value={Math.round(maxCol / 100_000_000)}
                onChange={(e) => {
                  setCourierPreset("custom");
                  setMaxCol(Math.max(1, Number(e.target.value) || 15) * 100_000_000);
                }}
                className="w-14 text-right bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
              />
              <span>亿</span>
            </label>
          </div>
          <span className="text-[var(--text-secondary)]">
            当前航线 {jumps} 跳，列表净利已自动扣除快递运费
          </span>
        </div>
      )}

      {/* 第 2 层：主筛选行 */}
      <div className="flex items-center justify-between gap-2 px-3 py-1.5 border-b border-[var(--border)]/60 flex-wrap shrink-0">
        <div className="flex items-center gap-2 flex-wrap">
          <RhineButton size="compact" onClick={() => setTreeOpen((v) => !v)}>
            {treeOpen ? "收起分类树" : "分类树"}
          </RhineButton>
          {selectedGroupId !== null && (
            <button
              type="button"
              onClick={() => {
                setSelectedGroupId(null);
                setSelectedGroupName("");
              }}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[2px] border border-[var(--primary)]/60 bg-[var(--primary)]/12 text-[11px] text-[var(--primary)] cursor-pointer hover:bg-[var(--primary)]/20"
              title="点击清除分类筛选"
            >
              <span>分类: {selectedGroupName || `#${selectedGroupId}`}</span>
              <span>×</span>
            </button>
          )}
          <MetaGroupFilter selectedIds={metaGroups} onChange={setMetaGroups} />

          <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
            <span>净利率</span>
            <select
              value={minNetMarginPct}
              onChange={(e) => setMinNetMarginPct(Number(e.target.value))}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 text-[11px] text-[var(--text-primary)]"
            >
              <option value={0}>不限</option>
              <option value={5}>≥5%</option>
              <option value={10}>≥10%</option>
              <option value={15}>≥15%</option>
              <option value={25}>≥25%</option>
            </select>
          </label>

          {strategy !== "instant_flip" && (
            <>
              <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
                <span>清仓</span>
                <select
                  value={maxSellDays}
                  onChange={(e) => setMaxSellDays(Number(e.target.value))}
                  className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 text-[11px] text-[var(--text-primary)]"
                >
                  <option value={3}>≤3天</option>
                  <option value={7}>≤7天</option>
                  <option value={14}>≤14天</option>
                  <option value={0}>不限</option>
                </select>
              </label>

              <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
                <span>日成交额</span>
                <select
                  value={minDailyIsk}
                  onChange={(e) => setMinDailyIsk(Number(e.target.value))}
                  className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 text-[11px] text-[var(--text-primary)]"
                >
                  <option value={0}>不限</option>
                  <option value={10_000_000}>≥10M</option>
                  <option value={50_000_000}>≥50M</option>
                  <option value={200_000_000}>≥200M</option>
                </select>
              </label>

              <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
                <span>日单数</span>
                <select
                  value={minDailyOrders}
                  onChange={(e) => setMinDailyOrders(Number(e.target.value))}
                  className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 text-[11px] text-[var(--text-primary)]"
                >
                  <option value={0}>不限</option>
                  <option value={3}>≥3</option>
                  <option value={10}>≥10</option>
                  <option value={25}>≥25</option>
                </select>
              </label>
            </>
          )}

          <label
            className="inline-flex items-center gap-1 text-[11px] cursor-pointer"
            title={`防操纵规则（满足任一即剔除）：\n1. 终点卖一价高于近 7/30 日历史均价 > ${maxPriceDeviationPct}%（防止扫空卖单挂天价钓鱼）\n2. 按终点历史均价计算卖出净利 ≤ 0（现价是临时虚高，回归均价即亏损）\n可在「更多筛选」调整偏离阈值`}
          >
            <input type="checkbox" checked={filterAnomalies} onChange={(e) => setFilterAnomalies(e.target.checked)} />
            <span>过滤操纵单</span>
            <span className="inline-flex items-center justify-center w-3.5 h-3.5 rounded-full border border-[var(--border)] text-[9px] text-[var(--text-secondary)]">
              ?
            </span>
          </label>

          <RhineButton size="compact" onClick={() => setMoreOpen((v) => !v)}>
            {moreOpen ? "收起筛选" : `更多筛选${moreActiveCount > 0 ? ` (${moreActiveCount})` : ""}`}
          </RhineButton>
        </div>

        <div className="flex items-center gap-2">
          <span className="text-[11px] text-[var(--text-secondary)] tabular-nums">
            命中 {totalMatched} 项 · {elapsedMs}ms
          </span>
          <RhineSearchField
            value={keyword}
            onChange={setKeyword}
            onSubmit={() => void loadScan()}
            placeholder="搜索物品名/type_id"
            className="w-[170px]"
          />
          <RhineButton
            size="compact"
            icon="arrows-clockwise"
            title="刷新列表"
            disabled={loading}
            onClick={() => void loadScan()}
          />
        </div>
      </div>

      {/* 可折叠：更多筛选 */}
      {moreOpen && (
        <div className="flex items-center gap-3 px-3 py-1.5 border-b border-[var(--border)]/60 bg-[var(--bg-surface)]/70 flex-wrap shrink-0 text-[11px] text-[var(--text-secondary)]">
          <label className="inline-flex items-center gap-1">
            <span>最低日成交量(件)</span>
            <input
              type="number"
              min={0}
              value={minDstDailyVol}
              onChange={(e) => setMinDstDailyVol(Math.max(0, Number(e.target.value) || 0))}
              className="w-20 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <label className="inline-flex items-center gap-1">
            <span>最大积压</span>
            <select
              value={maxBacklogDays}
              onChange={(e) => setMaxBacklogDays(Number(e.target.value))}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 text-[11px] text-[var(--text-primary)]"
            >
              <option value={0}>不限</option>
              <option value={7}>≤7天</option>
              <option value={15}>≤15天</option>
              <option value={30}>≤30天</option>
            </select>
          </label>
          <label className="inline-flex items-center gap-1">
            <span>最低单趟净利(M)</span>
            <input
              type="number"
              min={0}
              step={1}
              value={minTripProfit > 0 ? minTripProfit / 1_000_000 : ""}
              placeholder="不限"
              onChange={(e) => setMinTripProfit(Math.max(0, Number(e.target.value) || 0) * 1_000_000)}
              className="w-16 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <label className="inline-flex items-center gap-1">
            <span>单件体积≤(m³)</span>
            <input
              type="number"
              min={0}
              value={maxUnitVolume > 0 ? maxUnitVolume : ""}
              placeholder="不限"
              onChange={(e) => setMaxUnitVolume(Math.max(0, Number(e.target.value) || 0))}
              className="w-16 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <label className="inline-flex items-center gap-1">
            <span>预算(M)</span>
            <input
              type="number"
              value={Math.round(budgetIsk / 1_000_000)}
              onChange={(e) => setBudgetIsk(Math.max(10, Number(e.target.value) || 100) * 1_000_000)}
              className="w-16 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <label className="inline-flex items-center gap-1" title="防止一船资金全压死在单一货品上">
            <span>单品≤(%)</span>
            <input
              type="number"
              min={5}
              max={100}
              value={singleBudgetPct}
              onChange={(e) => setSingleBudgetPct(Math.max(5, Math.min(100, Number(e.target.value) || 25)))}
              className="w-12 text-center bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <label className="inline-flex items-center gap-1 cursor-pointer">
            <input type="checkbox" checked={avoidLowsec} onChange={(e) => setAvoidLowsec(e.target.checked)} />
            <span>仅高安</span>
          </label>
          <label className="inline-flex items-center gap-1 cursor-pointer">
            <input type="checkbox" checked={avoidGank} onChange={(e) => setAvoidGank(e.target.checked)} />
            <span>避开高损</span>
          </label>
          <label className="inline-flex items-center gap-1" title="终点卖一价高于历史均价超过该百分比即判定为操纵钓鱼单">
            <span>操纵偏离≤(%)</span>
            <input
              type="number"
              min={5}
              max={500}
              value={maxPriceDeviationPct}
              onChange={(e) => setMaxPriceDeviationPct(Math.max(5, Math.min(500, Number(e.target.value) || 35)))}
              className="w-14 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <RhineButton size="compact" onClick={resetFilters}>
            重置筛选
          </RhineButton>
        </div>
      )}

      {strategy !== "instant_flip" && dstHistoryCoverage !== null && dstHistoryCoverage < 500 && (
        <div className="flex items-center justify-between gap-2 px-3 py-1.5 border-b border-[var(--accent-yellow)]/50 bg-[var(--accent-yellow)]/10 text-[11px] text-[var(--accent-yellow)] shrink-0">
          <span>
            当前目的地（{dstRegion}）本地历史行情仅覆盖 {dstHistoryCoverage} 种物品，可能漏掉大量铺货机会（一份 EVE Ref 归档自带五大中心 30 天历史）。
          </span>
          <RhineButton size="compact" variant="primary" disabled={syncingHistory} onClick={() => void triggerHistorySync()}>
            {syncingHistory ? "同步中…" : "一键同步五大中心历史行情"}
          </RhineButton>
        </div>
      )}

      {/* 主体：分类树 + 可排序 7 列表 + 实盘验真抽屉 */}
      <div className="flex-1 min-h-0 flex gap-2 p-2">
        <MarketTreeDrawer
          open={treeOpen}
          selectedGroupId={selectedGroupId}
          onSelect={(id, name) => {
            setSelectedGroupId(id);
            setSelectedGroupName(name || "");
          }}
          onClose={() => setTreeOpen(false)}
        />

        <div className="flex-1 min-w-0 flex flex-col border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-hidden">
          <div className="grid grid-cols-[minmax(170px,1.9fr)_1.1fr_0.85fr_1fr_1.15fr_1.35fr_0.85fr_0.9fr] items-center px-3 py-1.5 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[11px] text-[var(--text-secondary)] font-semibold shrink-0">
            <div>{headerBtn("turnover_score", "物品（按周转推荐）", "left")}</div>
            <div>{headerBtn("dst_price", "起 / 终点价")}</div>
            <div>{headerBtn("net_margin_pct", "净利率")}</div>
            <div>{headerBtn("cargo_m3", "装船 / m³")}</div>
            <div>{headerBtn("trip_net_profit", "单趟净利 / 跳")}</div>
            <div>{headerBtn("dst_daily_orders", "终点收卖诊断", "center")}</div>
            <div>{headerBtn("est_days_to_sell", "清仓")}</div>
            <div className="text-center">购物车</div>
          </div>

          <div ref={scrollRef} className="flex-1 min-h-0 overflow-auto">
            {rows.length === 0 ? (
              <div className="p-8 text-center text-[12px] text-[var(--text-secondary)]">
                {loading
                  ? "正在扫描航线套利机会…"
                  : "暂无符合条件的跑商品种（可尝试放宽清仓天数、降低日额门槛或重置筛选）"}
              </div>
            ) : (
              <div style={{ height: `${virtualizer.getTotalSize()}px`, position: "relative", width: "100%" }}>
                {virtualizer.getVirtualItems().map((vi) => {
                  const row = rows[vi.index]!;
                  const activeRow = selectedRow?.type_id === row.type_id;
                  const inCart = scopeCartByTypeId.has(row.type_id);
                  const isSpike = row.risk_flags?.includes("price_spike");
                  const isBacklog = row.risk_flags?.includes("high_backlog");
                  const dayTone =
                    row.est_days_to_sell === 0 || row.est_days_to_sell <= 3
                      ? "text-[var(--accent-green)] font-semibold"
                      : row.est_days_to_sell <= 7
                      ? "text-[var(--text-primary)]"
                      : row.est_days_to_sell <= 14
                      ? "text-[var(--accent-yellow)]"
                      : "text-[var(--accent-red)]";

                  return (
                    <div
                      key={row.type_id}
                      style={{
                        position: "absolute",
                        top: 0,
                        left: 0,
                        width: "100%",
                        height: `${vi.size}px`,
                        transform: `translateY(${vi.start}px)`,
                      }}
                      onClick={() => void handleSelectRow(row)}
                      className={`grid grid-cols-[minmax(170px,1.9fr)_1.1fr_0.85fr_1fr_1.15fr_1.35fr_0.85fr_0.9fr] items-center px-3 text-[12px] border-b border-[var(--border)]/35 cursor-pointer tabular-nums ${
                        activeRow
                          ? "bg-[var(--row-selected-bg)]"
                          : inCart
                          ? "bg-[var(--primary)]/8 hover:bg-[var(--row-hover-bg)]"
                          : "hover:bg-[var(--row-hover-bg)]"
                      }`}
                    >
                      <div className="flex items-center gap-2 min-w-0 pr-2">
                        <ItemIcon typeId={row.type_id} url={row.icon_url} size={22} />
                        <div className="min-w-0">
                          <div className="flex items-center gap-1 min-w-0">
                            <span className="truncate font-medium">{row.name}</span>
                            {isSpike && <RhineBadge tone="red">虚高</RhineBadge>}
                            {isBacklog && <RhineBadge tone="yellow">积压</RhineBadge>}
                          </div>
                          <div className="text-[10px] text-[var(--text-secondary)] truncate">{row.en_name}</div>
                        </div>
                      </div>
                      <div className="text-right leading-tight text-[11px]">
                        <div>{fmtCompactIsk(row.src_price)}</div>
                        <div
                          className="text-[var(--accent-green)]"
                          title={row.dst_7d_avg > 0 ? `7日均价 ${fmtNum(row.dst_7d_avg, 2)} (偏离 ${row.price_deviation_pct > 0 ? "+" : ""}${row.price_deviation_pct}%)` : undefined}
                        >
                          {fmtCompactIsk(row.dst_price)}
                        </div>
                      </div>
                      <div className="text-right text-[11px]">
                        <div className="font-medium">{row.net_margin_pct.toFixed(1)}%</div>
                        <div className="text-[10px] text-[var(--text-secondary)]">{fmtCompactIsk(row.unit_net_profit)}/件</div>
                      </div>
                      <div className="text-right leading-tight text-[11px]">
                        <div>{fmtNum(row.suggested_qty, 0)}</div>
                        <div className="text-[var(--text-secondary)]">{fmtNum(row.cargo_m3, 1)} m³</div>
                      </div>
                      <div className="text-right leading-tight">
                        <div className="font-semibold text-[var(--accent-green)] text-[11px]">
                          {fmtCompactIsk(row.trip_net_profit)}
                        </div>
                        <div className="text-[10px] text-[var(--accent-cyan)]">
                          {fmtCompactIsk(row.isk_per_jump)}/跳
                        </div>
                      </div>
                      <div className="text-center leading-tight text-[10px]">
                        {strategy === "instant_flip" ? (
                          <div className="text-[var(--accent-green)]">买单量 {fmtNum(row.dst_avail_vol, 0)}</div>
                        ) : (
                          <>
                            <div className="text-[var(--text-primary)]">
                              日均 {fmtNum(row.dst_daily_orders, 0)} 单 · {fmtCompactIsk(row.dst_daily_isk)}
                            </div>
                            <div className={row.dst_backlog_days > 30 ? "text-[var(--accent-yellow)]" : "text-[var(--text-secondary)]"}>
                              终点积压 {row.dst_backlog_days} 天
                            </div>
                          </>
                        )}
                      </div>
                      <div className={`text-right text-[11px] ${dayTone}`}>
                        {row.est_days_to_sell === 0 ? "秒结" : `${row.est_days_to_sell} 天`}
                      </div>
                      <div className="text-center" onClick={(e) => e.stopPropagation()}>
                        <RhineButton
                          size="compact"
                          variant={inCart ? "primary" : "default"}
                          onClick={() => void toggleCartItem(row)}
                        >
                          {inCart ? "已加入" : "+购物车"}
                        </RhineButton>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        {/* 右侧实盘深度撮合验真抽屉 */}
        {selectedRow && (
          <div className="w-[310px] shrink-0 h-full flex flex-col border border-[var(--border)] bg-[var(--bg-surface)] rounded-[2px] overflow-hidden">
            <div className="flex items-center justify-between px-3 py-2 border-b border-[var(--border)]">
              <div className="min-w-0">
                <div className="text-[12px] font-semibold truncate">{selectedRow.name}</div>
                <div className="text-[10px] text-[var(--text-secondary)] truncate">实盘深度撮合验真</div>
              </div>
              <button
                type="button"
                onClick={() => setSelectedRow(null)}
                className="text-[11px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                关闭
              </button>
            </div>
            <div className="p-3 flex-1 overflow-auto space-y-2 text-[12px] tabular-nums">
              {selectedRow.dst_7d_avg > 0 && (
                <div className="p-2 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)]/60 text-[11px] space-y-1">
                  <div className="flex justify-between">
                    <span className="text-[var(--text-secondary)]">终点 7 日均价</span>
                    <span>{fmtEvePrice(selectedRow.dst_7d_avg)}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-[var(--text-secondary)]">现价偏离度</span>
                    <span className={selectedRow.price_deviation_pct > 25 ? "text-[var(--accent-yellow)] font-semibold" : ""}>
                      {selectedRow.price_deviation_pct > 0 ? "+" : ""}{selectedRow.price_deviation_pct}%
                    </span>
                  </div>
                </div>
              )}
              {verifying ? (
                <div className="text-center py-6 text-[var(--text-secondary)]">正在并发验真起终点订单簿…</div>
              ) : verifyData ? (
                <>
                  <div className="flex justify-between">
                    <span className="text-[var(--text-secondary)]">可成交最大量</span>
                    <span className="font-semibold">{fmtNum(verifyData.max_executable_qty, 0)}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-[var(--text-secondary)]">加权买入价</span>
                    <span>{fmtEvePrice(verifyData.weighted_buy_price)}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-[var(--text-secondary)]">加权卖出价</span>
                    <span>{fmtEvePrice(verifyData.weighted_sell_price)}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-[var(--text-secondary)]">实盘净利</span>
                    <span className={verifyData.verified_net_profit > 0 ? "text-[var(--accent-green)] font-semibold" : "text-[var(--accent-red)] font-semibold"}>
                      {fmtNum(verifyData.verified_net_profit, 0)}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-[var(--text-secondary)]">实盘 ISK/跳</span>
                    <span className="text-[var(--accent-cyan)] font-semibold">
                      {fmtNum(verifyData.verified_isk_per_jump, 0)}
                    </span>
                  </div>
                  {verifyData.warnings.length > 0 && (
                    <div className="p-2 rounded-[2px] border border-[var(--accent-yellow)]/50 bg-[var(--accent-yellow)]/10 text-[11px] text-[var(--accent-yellow)]">
                      提示：{verifyData.warnings.join(" / ")}
                    </div>
                  )}
                  <RhineButton
                    variant="primary"
                    className="w-full"
                    onClick={() => void toggleCartItem(selectedRow, verifyData)}
                  >
                    {scopeCartByTypeId.has(selectedRow.type_id) ? "从交易购物车移除" : "按实盘数量加入购物车"}
                  </RhineButton>
                </>
              ) : (
                <div className="text-center py-6 text-[var(--text-secondary)]">暂无深度数据</div>
              )}
            </div>
          </div>
        )}
      </div>

      {/* 底部：纯轻量当前航线进度条（唯一购物车入口在右上角，验真与 Multibuy 在购物车内完成） */}
      <div className="shrink-0 flex items-center justify-between gap-2 px-3 py-1.5 border-t border-[var(--border)] bg-[var(--bg-surface)] flex-wrap text-[12px] tabular-nums">
        <div className="flex items-center gap-3 flex-wrap">
          <span className="font-semibold text-[var(--text-bright)]">
            {srcRegion}→{dstRegion} ({currentListType === "hauling_order" ? "挂单蹲收" : "直买扫货"})：已加 {scopeSummary.count} 种
          </span>
          <span className="text-[var(--text-secondary)]">
            货柜 <span className={scopeSummary.cargo > shipCap ? "text-[var(--accent-red)] font-semibold" : "text-[var(--text-primary)]"}>{fmtNum(scopeSummary.cargo, 0)}</span> / {fmtNum(shipCap, 0)} m³
          </span>
          <span className="text-[var(--text-secondary)]">
            本金 <span className={scopeSummary.cost > Math.min(budgetIsk, maxCol) ? "text-[var(--accent-red)] font-semibold" : "text-[var(--text-primary)]"}>{fmtCompactIsk(scopeSummary.cost)}</span> / {fmtCompactIsk(Math.min(budgetIsk, maxCol))}
          </span>
          <span className="text-[var(--text-secondary)]">
            预计净利 <span className="text-[var(--accent-green)] font-semibold">+{fmtCompactIsk(scopeSummary.profit)}</span>
          </span>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {scopeCartItems.length > 0 && (
            <RhineButton size="compact" variant="danger" onClick={() => void clearScopeCart()}>
              清空本航线
            </RhineButton>
          )}
        </div>
      </div>
    </div>
  );
};
