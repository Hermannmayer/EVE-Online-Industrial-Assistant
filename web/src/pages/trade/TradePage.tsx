/**
 * TradePage — 跨区跑商实战工作台：
 * - 自运 / 外包快递双模式与白话交易方式（立即套现 / 主流铺货 / 挂单蹲收）
 * - 主筛选行 + 可折叠「更多筛选」（净利率 / 日成交额 / 日单数 / 日成交量 / 积压天数 / 单趟净利 / 单件体积 / 操纵单过滤）
 * - 全列点击表头升/降序排序 + 终点卖单积压诊断 + 清仓速度色标
 * - 单链路直连后端「交易购物车」（按当前航线与模式隔离同步，不再有本地重复配载）
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { apiGet, apiSend, fmtNum } from "../../lib/api";
import { fetchCached, STALE_TIME } from "../../lib/queryClient";
import i18n from "../../i18n";
import { RhineButton } from "../../components/ui/RhineControls";
import { useInventoryAwareness } from "../../hooks/useInventoryAwareness";
import { useShellStore } from "../../stores/useShellStore";
import type { CartRow } from "../windows/commerce/types";
import {
  INITIAL_FILTER_STATE,
  RESETTABLE_FILTER_DEFAULTS,
  TradeFilterPanels,
  type HighRiskSystem,
  type TradeFilterState,
} from "./TradeFilterPanels";
import {
  TradeResultsPane,
  fmtCompactIsk,
  type DepthVerifyResult,
  type HaulingItem,
} from "./TradeResultsPane";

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
  const awareness = useInventoryAwareness();
  const [hideExposed, setHideExposed] = useState(false);

  const [filters, setFilters] = useState<TradeFilterState>(INITIAL_FILTER_STATE);
  const [moreOpen, setMoreOpen] = useState(false);
  const [treeOpen, setTreeOpen] = useState(false);
  const [dstHistoryCoverage, setDstHistoryCoverage] = useState<number | null>(null);
  const [routeUnreachable, setRouteUnreachable] = useState(false);
  const [syncingHistory, setSyncingHistory] = useState(false);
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

  const patchFilters = useCallback((patch: Partial<TradeFilterState>) => {
    setFilters((prev) => ({ ...prev, ...patch }));
  }, []);

  const { srcRegion, dstRegion, strategy, shipCap, maxCol, budgetIsk, singleBudgetPct } = filters;
  const currentListType = strategy === "slow_buy" ? "hauling_order" : "hauling_buy";

  const loadCart = useCallback(async (forceFresh = false) => {
    try {
      const res = await fetchCached(
        ["commerce", "trade-cart"],
        () => apiGet<{ items?: CartRow[] }>("/api/commerce/trade/cart"),
        STALE_TIME.PLANS,
        forceFresh
      );
      setAllCartItems(res.items || []);
    } catch {
      // ignore transient cart load failure
    }
  }, []);

  useEffect(() => {
    if (!active) return;
    void loadCart(cartTick > 0);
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
      src_region: filters.srcRegion,
      dst_region: filters.dstRegion,
      strategy: filters.strategy,
      ship_capacity_m3: String(filters.shipCap),
      max_collateral_isk: String(filters.maxCol),
      budget_isk: String(filters.budgetIsk),
      max_single_item_budget_pct: String(filters.singleBudgetPct),
      max_sell_days: String(filters.maxSellDays),
      min_daily_isk: String(filters.minDailyIsk),
      min_dst_daily_orders: String(filters.minDailyOrders),
      min_dst_daily_vol: String(filters.minDstDailyVol),
      max_backlog_days: String(filters.maxBacklogDays),
      min_trip_profit: String(filters.minTripProfit),
      max_unit_volume: String(filters.maxUnitVolume),
      min_net_margin_pct: String(filters.minNetMarginPct),
      filter_anomalies: String(filters.filterAnomalies),
      max_price_deviation_pct: String(filters.maxPriceDeviationPct),
      courier_isk_per_m3: filters.transportMode === "courier" ? String(filters.courierPerM3) : "0",
      courier_isk_per_jump: filters.transportMode === "courier" ? String(filters.courierPerJump) : "0",
      courier_collateral_pct: filters.transportMode === "courier" ? String(filters.courierColPct) : "0",
      avoid_lowsec: String(filters.avoidLowsec),
      avoid_gank_systems: String(filters.avoidGank),
      sort_by: sortBy,
      sort_dir: sortDir,
      limit: "500",
    });
    if (filters.metaGroups.length > 0) params.set("meta_groups", filters.metaGroups.join(","));
    if (filters.selectedGroupId) params.set("group_ids", String(filters.selectedGroupId));
    if (filters.keyword.trim()) params.set("q", filters.keyword.trim());

    try {
      const res = await apiGet<{
        jumps: number;
        route_unreachable?: boolean;
        high_risk_systems: HighRiskSystem[];
        dst_history_coverage?: number;
        total_matched: number;
        elapsed_ms: number;
        items: HaulingItem[];
      }>(`/api/commerce/hauling/scan?${params.toString()}`, { signal: ctrl.signal });
      if (ctrl.signal.aborted) return;
      setJumps(res.jumps || 0);
      setRouteUnreachable(Boolean(res.route_unreachable));
      setHighRisk(res.high_risk_systems || []);
      setDstHistoryCoverage(typeof res.dst_history_coverage === "number" ? res.dst_history_coverage : null);
      setRows(res.items || []);
      setTotalMatched(res.total_matched || 0);
      setElapsedMs(res.elapsed_ms || 0);
    } catch (err) {
      if (!ctrl.signal.aborted) pushToast(i18n.t("trade.haulingPage.scanFailed"), String(err), "error");
    } finally {
      if (!ctrl.signal.aborted) setLoading(false);
    }
  }, [filters, sortBy, sortDir, pushToast]);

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

  const resetFilters = () => patchFilters(RESETTABLE_FILTER_DEFAULTS);

  const triggerHistorySync = async () => {
    if (syncingHistory) return;
    setSyncingHistory(true);
    try {
      await apiSend("POST", "/api/system/data-sync/history?force=true");
      pushToast(
        i18n.t("trade.haulingPage.historySyncStartedTitle"),
        i18n.t("trade.haulingPage.historySyncStartedMsg"),
        "success"
      );
    } catch (err) {
      pushToast(i18n.t("trade.haulingPage.historySyncFailed"), String(err), "error");
    } finally {
      setSyncingHistory(false);
    }
  };

  const moreActiveCount =
    (filters.minDstDailyVol > 0 ? 1 : 0) +
    (filters.maxBacklogDays > 0 ? 1 : 0) +
    (filters.minTripProfit > 0 ? 1 : 0) +
    (filters.maxUnitVolume > 0 ? 1 : 0) +
    (filters.singleBudgetPct !== 25 ? 1 : 0) +
    (filters.maxPriceDeviationPct !== 35 ? 1 : 0);

  const toggleSort = (col: string) => {
    if (sortBy === col) {
      setSortDir((d) => (d === "desc" ? "asc" : "desc"));
    } else {
      setSortBy(col);
      setSortDir(col === "est_days_to_sell" || col === "dst_backlog_days" ? "asc" : "desc");
    }
  };

  const handleSelectRow = async (row: HaulingItem) => {
    const reqId = ++verifyReqIdRef.current;
    setSelectedRow(row);
    setVerifyData(null);
    setVerifying(true);
    try {
      const res = await apiSend<{ route_unreachable?: boolean; items: DepthVerifyResult[] }>(
        "POST",
        "/api/commerce/hauling/verify-depth",
        {
          src_region: srcRegion,
          dst_region: dstRegion,
          strategy,
          target_qty: Math.max(1, row.suggested_qty),
          type_ids: [row.type_id],
          avoid_lowsec: filters.avoidLowsec,
          avoid_gank_systems: filters.avoidGank,
        }
      );
      if (reqId !== verifyReqIdRef.current) return;
      const first = res.items?.[0] || null;
      setVerifyData(first ? { ...first, route_unreachable: Boolean(res.route_unreachable) } : null);
    } catch {
      if (reqId !== verifyReqIdRef.current) return;
      setVerifyData(null);
    } finally {
      if (reqId === verifyReqIdRef.current) setVerifying(false);
    }
  };

  const cartBusyRef = useRef(false);

  const toggleCartItem = async (row: HaulingItem, verified?: DepthVerifyResult | null) => {
    if (cartBusyRef.current) return;
    cartBusyRef.current = true;
    try {
    const existing = scopeCartByTypeId.get(row.type_id);
    if (existing) {
      try {
        const res = await apiSend<{ items?: CartRow[] }>(
          "DELETE",
          `/api/commerce/trade/cart/items?group_index=${existing.group_index}&row_index=${existing.row_index}`
        );
        setAllCartItems(res.items || []);
        pushToast(i18n.t("trade.haulingPage.removedFromCart"), row.name, "info");
      } catch (err) {
        pushToast(i18n.t("trade.haulingPage.removeFailed"), String(err), "error");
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
      pushToast(i18n.t("trade.haulingPage.addedToCart"), `${row.name} × ${qty}`, "success");
    } catch (err) {
      pushToast(i18n.t("trade.haulingPage.addFailed"), String(err), "error");
    }
    } finally {
      cartBusyRef.current = false;
    }
  };

  const autoFillCart = async () => {
    if (cartBusyRef.current) return;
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
    if (picked.length === 0) {
      pushToast(i18n.t("common.actions.autoFillEmptyTitle"), i18n.t("common.actions.autoFillEmptyMessage"), "info");
      return;
    }
    cartBusyRef.current = true;
    try {
      const res = await apiSend<{ items?: CartRow[]; added_count?: number }>("POST", "/api/commerce/trade/cart/items/batch", {
        list_type: currentListType,
        src_region: srcRegion,
        dst_region: dstRegion,
        items: picked,
      });
      setAllCartItems(res.items || []);
      pushToast(
        i18n.t("trade.haulingPage.autoFilledTitle"),
        i18n.t("trade.haulingPage.autoFilledMsg", {
          from: srcRegion,
          to: dstRegion,
          count: res.added_count ?? picked.length,
        }),
        "success"
      );
    } catch (err) {
      pushToast(i18n.t("trade.haulingPage.autoFillFailed"), String(err), "error");
    } finally {
      cartBusyRef.current = false;
    }
  };

  const clearScopeCart = async () => {
    if (cartBusyRef.current) return;
    cartBusyRef.current = true;
    try {
      const qs = new URLSearchParams({
        list_type: currentListType,
        from_hub: srcRegion,
        to_hub: dstRegion,
      });
      const res = await apiSend<{ items?: CartRow[] }>("DELETE", `/api/commerce/trade/cart/scope?${qs.toString()}`);
      setAllCartItems(res.items || []);
      pushToast(i18n.t("trade.haulingPage.routeCleared"), `${srcRegion} → ${dstRegion}`, "info");
    } catch (err) {
      pushToast(i18n.t("trade.haulingPage.clearFailed"), String(err), "error");
    } finally {
      cartBusyRef.current = false;
    }
  };

  const displayRows = useMemo(
    () => (hideExposed ? rows.filter((r) => !awareness.hasExposure(r.type_id)) : rows),
    [hideExposed, rows, awareness]
  );

  return (
    <div className="flex flex-col w-full h-full min-h-0 bg-[var(--page-bg)] text-[var(--text-primary)]">
      <TradeFilterPanels
        filters={filters}
        onPatch={patchFilters}
        jumps={jumps}
        highRisk={highRisk}
        hasRows={rows.length > 0}
        onAutoFillCart={() => void autoFillCart()}
        treeOpen={treeOpen}
        onToggleTree={() => setTreeOpen((v) => !v)}
        moreOpen={moreOpen}
        onToggleMore={() => setMoreOpen((v) => !v)}
        moreActiveCount={moreActiveCount}
        totalMatched={totalMatched}
        elapsedMs={elapsedMs}
        loading={loading}
        onRefresh={() => void loadScan()}
        onResetFilters={resetFilters}
      />

      {strategy !== "instant_flip" && !routeUnreachable && dstHistoryCoverage !== null && dstHistoryCoverage < 500 && (
        <div className="flex items-center justify-between gap-2 px-3 py-1.5 border-b border-[var(--accent-yellow)]/50 bg-[var(--accent-yellow)]/10 text-[11px] text-[var(--accent-yellow)] shrink-0">
          <span>
            {i18n.t("trade.haulingPage.lowHistoryBanner", { hub: dstRegion, count: dstHistoryCoverage })}
          </span>
          <RhineButton size="compact" variant="primary" disabled={syncingHistory} onClick={() => void triggerHistorySync()}>
            {syncingHistory
              ? i18n.t("trade.haulingPage.syncingHistory")
              : i18n.t("trade.haulingPage.syncHistoryBtn")}
          </RhineButton>
        </div>
      )}

      <TradeResultsPane
        active={active}
        strategy={strategy}
        rows={displayRows}
        awarenessMap={awareness.awarenessMap}
        loading={loading}
        treeOpen={treeOpen}
        selectedGroupId={filters.selectedGroupId}
        onSelectGroup={(id, name) => patchFilters({ selectedGroupId: id, selectedGroupName: name || "" })}
        onCloseTree={() => setTreeOpen(false)}
        sortBy={sortBy}
        sortDir={sortDir}
        onToggleSort={toggleSort}
        selectedRow={selectedRow}
        onSelectRow={(row) => void handleSelectRow(row)}
        onCloseSelectedRow={() => {
          verifyReqIdRef.current += 1;
          setVerifying(false);
          setSelectedRow(null);
        }}
        verifyData={verifyData}
        verifying={verifying}
        scopeCartByTypeId={scopeCartByTypeId}
        onToggleCartItem={(row, verified) => void toggleCartItem(row, verified)}
      />

      <div className="shrink-0 flex items-center justify-between gap-2 px-3 py-1.5 border-t border-[var(--border)] bg-[var(--bg-surface)] flex-wrap text-[12px] tabular-nums">
        <div className="flex items-center gap-3 flex-wrap">
          <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)] cursor-pointer select-none whitespace-nowrap">
            <input
              type="checkbox"
              checked={hideExposed}
              onChange={(e) => setHideExposed(e.target.checked)}
              className="accent-[var(--primary)]"
            />
            <span>{i18n.t("common.awareness.hideExposed")}</span>
          </label>
          <span className="font-semibold text-[var(--text-bright)]">
            {i18n.t("trade.haulingPage.scopeSummaryPrefix", {
              from: srcRegion,
              to: dstRegion,
              mode:
                currentListType === "hauling_order"
                  ? i18n.t("trade.haulingPage.scopeOrder")
                  : i18n.t("trade.haulingPage.scopeBuy"),
              count: scopeSummary.count,
            })}
          </span>
          <span className="text-[var(--text-secondary)]">
            {i18n.t("trade.haulingPage.cargoPrefix")}{" "}
            <span className={scopeSummary.cargo > shipCap ? "text-[var(--accent-red)] font-semibold" : "text-[var(--text-primary)]"}>{fmtNum(scopeSummary.cargo, 0)}</span> / {fmtNum(shipCap, 0)} m³
          </span>
          <span className="text-[var(--text-secondary)]">
            {i18n.t("trade.haulingPage.capitalPrefix")}{" "}
            <span className={scopeSummary.cost > Math.min(budgetIsk, maxCol) ? "text-[var(--accent-red)] font-semibold" : "text-[var(--text-primary)]"}>{fmtCompactIsk(scopeSummary.cost)}</span> / {fmtCompactIsk(Math.min(budgetIsk, maxCol))}
          </span>
          <span className="text-[var(--text-secondary)]">
            {i18n.t("trade.haulingPage.estNetProfitPrefix")}{" "}
            <span className="text-[var(--accent-green)] font-semibold">+{fmtCompactIsk(scopeSummary.profit)}</span>
          </span>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {scopeCartItems.length > 0 && (
            <RhineButton size="compact" variant="danger" onClick={() => void clearScopeCart()}>
              {i18n.t("trade.haulingPage.clearRoute")}
            </RhineButton>
          )}
        </div>
      </div>
    </div>
  );
};
