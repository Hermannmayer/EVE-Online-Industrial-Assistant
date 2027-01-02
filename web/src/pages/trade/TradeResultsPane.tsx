/**
 * TradeResultsPane — 跨区跑商工作台的分类树抽屉、虚拟化结果表格与实盘深度校验抽屉。
 */

import React, { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useVirtualizer } from "@tanstack/react-virtual";
import { fmtEvePrice, fmtNum } from "../../lib/api";
import { MarketTreeDrawer } from "../../components/commerce/MarketTreeDrawer";
import { InventoryAwarenessBadge } from "../../components/commerce/InventoryAwarenessBadge";
import type { InventoryAwarenessEntry } from "../../hooks/useInventoryAwareness";
import { RhineBadge, RhineButton } from "../../components/ui/RhineControls";
import { ItemIcon } from "../../components/ui/RhineIcon";
import type { CartRow } from "../windows/commerce/types";
import type { StrategyId } from "./TradeFilterPanels";

export interface HaulingItem {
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

export interface DepthVerifyResult {
  type_id: number;
  max_executable_qty: number;
  weighted_buy_price: number;
  weighted_sell_price: number;
  verified_unit_profit: number;
  verified_net_profit: number;
  verified_isk_per_jump: number | null;
  route_unreachable?: boolean;
  warnings: string[];
}

/**
 * 将 ISK 数值格式化为紧凑后缀文本（B / M / K / 整数）。
 */
export function fmtCompactIsk(v: number): string {
  const abs = Math.abs(v);
  if (abs >= 1_000_000_000) return `${(v / 1_000_000_000).toFixed(2)}B`;
  if (abs >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) return `${(v / 1_000).toFixed(0)}K`;
  return String(Math.round(v));
}

export interface TradeResultsPaneProps {
  active: boolean;
  strategy: StrategyId;
  rows: HaulingItem[];
  awarenessMap?: Record<string, InventoryAwarenessEntry>;
  loading: boolean;
  treeOpen: boolean;
  selectedGroupId: number | null;
  onSelectGroup: (id: number | null, name?: string) => void;
  onCloseTree: () => void;
  sortBy: string;
  sortDir: "asc" | "desc";
  onToggleSort: (col: string) => void;
  selectedRow: HaulingItem | null;
  onSelectRow: (row: HaulingItem) => void;
  onCloseSelectedRow: () => void;
  verifyData: DepthVerifyResult | null;
  verifying: boolean;
  scopeCartByTypeId: Map<number, CartRow>;
  onToggleCartItem: (row: HaulingItem, verified?: DepthVerifyResult | null) => void;
}

/**
 * 渲染分类树、虚拟化跑商结果表与右侧实盘深度撮合验真抽屉。
 */
export const TradeResultsPane: React.FC<TradeResultsPaneProps> = ({
  active,
  strategy,
  rows,
  awarenessMap,
  loading,
  treeOpen,
  selectedGroupId,
  onSelectGroup,
  onCloseTree,
  sortBy,
  sortDir,
  onToggleSort,
  selectedRow,
  onSelectRow,
  onCloseSelectedRow,
  verifyData,
  verifying,
  scopeCartByTypeId,
  onToggleCartItem,
}) => {
  const { t } = useTranslation();
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const [paneWidth, setPaneWidth] = useState<number>(() =>
    typeof window !== "undefined" ? window.innerWidth : 1280
  );

  useEffect(() => {
    const el = rootRef.current;
    if (!el) return;
    const sync = () => {
      if (el.clientWidth > 0) setPaneWidth(el.clientWidth);
    };
    sync();
    if (typeof ResizeObserver !== "undefined") {
      const ro = new ResizeObserver(sync);
      ro.observe(el);
      return () => ro.disconnect();
    }
    window.addEventListener("resize", sync);
    return () => window.removeEventListener("resize", sync);
  }, []);

  const isNarrowPane = paneWidth > 0 && paneWidth < 1100;

  const virtualizer = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => 46,
    overscan: 12,
  });

  useEffect(() => {
    if (active) virtualizer.measure();
  }, [active, virtualizer]);

  const sortArrow = (col: string) => (sortBy === col ? (sortDir === "desc" ? " ▼" : " ▲") : "");

  const headerBtn = (col: string, label: string, align: "left" | "right" | "center" = "right") => (
    <button
      type="button"
      onClick={() => onToggleSort(col)}
      className={`cursor-pointer select-none hover:text-[var(--text-bright)] transition-colors ${
        sortBy === col ? "text-[var(--primary)] font-bold" : ""
      } ${align === "right" ? "text-right w-full" : align === "center" ? "text-center w-full" : "text-left w-full"}`}
    >
      {label}
      {sortArrow(col)}
    </button>
  );

  return (
    <div ref={rootRef} className="relative flex-1 min-h-0 flex gap-2 p-2">
      {treeOpen && (
        <div
          className={
            isNarrowPane
              ? "absolute inset-y-2 left-2 z-30 flex shadow-2xl"
              : "shrink-0 h-full flex"
          }
        >
          <MarketTreeDrawer
            open={treeOpen}
            selectedGroupId={selectedGroupId}
            onSelect={onSelectGroup}
            onClose={onCloseTree}
          />
        </div>
      )}

      <div className="flex-1 min-w-0 flex flex-col border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-x-auto overflow-y-hidden">
        <div className="min-w-[860px] flex-1 min-h-0 flex flex-col">
        <div className="grid grid-cols-[minmax(170px,1.9fr)_1.1fr_0.85fr_1fr_1.15fr_1.35fr_0.85fr_0.9fr] items-center px-3 py-1.5 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[11px] text-[var(--text-secondary)] font-semibold shrink-0">
          <div>{headerBtn("turnover_score", t("trade.haulingResults.colItem"), "left")}</div>
          <div>{headerBtn("dst_price", t("trade.haulingResults.colPrices"))}</div>
          <div>{headerBtn("net_margin_pct", t("trade.haulingResults.colNetMargin"))}</div>
          <div>{headerBtn("cargo_m3", t("trade.haulingResults.colCargo"))}</div>
          <div>{headerBtn("trip_net_profit", t("trade.haulingResults.colTripProfit"))}</div>
          <div>{headerBtn("dst_daily_orders", t("trade.haulingResults.colDstDiag"), "center")}</div>
          <div>{headerBtn("est_days_to_sell", t("trade.haulingResults.colSellDays"))}</div>
          <div className="text-center">{t("trade.haulingResults.colCart")}</div>
        </div>

        <div ref={scrollRef} className="flex-1 min-h-0 overflow-auto">
          {rows.length === 0 ? (
            <div className="p-8 text-center text-[12px] text-[var(--text-secondary)]">
              {loading ? t("trade.haulingResults.scanning") : t("trade.haulingResults.empty")}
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
                    onClick={() => onSelectRow(row)}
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
                          {awarenessMap?.[String(row.type_id)] && (
                            <InventoryAwarenessBadge entry={awarenessMap[String(row.type_id)]} />
                          )}
                          {isSpike && <RhineBadge tone="red">{t("trade.haulingResults.spikeBadge")}</RhineBadge>}
                          {isBacklog && <RhineBadge tone="yellow">{t("trade.haulingResults.backlogBadge")}</RhineBadge>}
                        </div>
                        <div className="text-[10px] text-[var(--text-secondary)] truncate">{row.en_name}</div>
                      </div>
                    </div>
                    <div className="text-right leading-tight text-[11px]">
                      <div>{fmtCompactIsk(row.src_price)}</div>
                      <div
                        className="text-[var(--accent-green)]"
                        title={
                          row.dst_7d_avg > 0
                            ? t("trade.haulingResults.avg7dTip", {
                                avg: fmtNum(row.dst_7d_avg, 2),
                                sign: row.price_deviation_pct > 0 ? "+" : "",
                                dev: row.price_deviation_pct,
                              })
                            : undefined
                        }
                      >
                        {fmtCompactIsk(row.dst_price)}
                      </div>
                    </div>
                    <div className="text-right text-[11px]">
                      <div className="font-medium">{row.net_margin_pct.toFixed(1)}%</div>
                      <div className="text-[10px] text-[var(--text-secondary)]">
                        {t("trade.haulingResults.unitProfitSuffix", { val: fmtCompactIsk(row.unit_net_profit) })}
                      </div>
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
                        {t("trade.haulingResults.ipjSuffix", { val: fmtCompactIsk(row.isk_per_jump) })}
                      </div>
                    </div>
                    <div className="text-center leading-tight text-[10px]">
                      {strategy === "instant_flip" ? (
                        <div className="text-[var(--accent-green)]">
                          {t("trade.haulingResults.dstBuyVol", { val: fmtNum(row.dst_avail_vol, 0) })}
                        </div>
                      ) : (
                        <>
                          <div className="text-[var(--text-primary)]">
                            {t("trade.haulingResults.dstDailyAvg", {
                              orders: fmtNum(row.dst_daily_orders, 0),
                              isk: fmtCompactIsk(row.dst_daily_isk),
                            })}
                          </div>
                          <div className={row.dst_backlog_days > 30 ? "text-[var(--accent-yellow)]" : "text-[var(--text-secondary)]"}>
                            {t("trade.haulingResults.dstBacklogDays", { days: row.dst_backlog_days })}
                          </div>
                        </>
                      )}
                    </div>
                    <div className={`text-right text-[11px] ${dayTone}`}>
                      {row.est_days_to_sell === 0
                        ? t("trade.haulingResults.instantSell")
                        : t("trade.haulingResults.daysCount", { days: row.est_days_to_sell })}
                    </div>
                    <div className="text-center" onClick={(e) => e.stopPropagation()}>
                      <RhineButton
                        size="compact"
                        variant={inCart ? "primary" : "default"}
                        onClick={() => onToggleCartItem(row)}
                      >
                        {inCart ? t("trade.haulingResults.inCart") : t("trade.haulingResults.addCart")}
                      </RhineButton>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
        </div>
      </div>

      {selectedRow && (
        <div
          className={
            isNarrowPane
              ? "absolute inset-y-2 right-2 z-30 w-[min(310px,90%)] flex flex-col border border-[var(--border)] bg-[var(--bg-surface)] rounded-[2px] overflow-hidden shadow-2xl"
              : "w-[310px] shrink-0 h-full flex flex-col border border-[var(--border)] bg-[var(--bg-surface)] rounded-[2px] overflow-hidden"
          }
        >
          <div className="flex items-center justify-between px-3 py-2 border-b border-[var(--border)]">
            <div className="min-w-0">
              <div className="text-[12px] font-semibold truncate">{selectedRow.name}</div>
              <div className="text-[10px] text-[var(--text-secondary)] truncate">
                {t("trade.haulingResults.verifySubtitle")}
              </div>
            </div>
            <button
              type="button"
              onClick={onCloseSelectedRow}
              className="text-[11px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
            >
              {t("trade.haulingResults.close")}
            </button>
          </div>
          <div className="p-3 flex-1 overflow-auto space-y-2 text-[12px] tabular-nums">
            {selectedRow.dst_7d_avg > 0 && (
              <div className="p-2 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)]/60 text-[11px] space-y-1">
                <div className="flex justify-between">
                  <span className="text-[var(--text-secondary)]">{t("trade.haulingResults.dst7dAvg")}</span>
                  <span>{fmtEvePrice(selectedRow.dst_7d_avg)}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-secondary)]">{t("trade.haulingResults.priceDeviation")}</span>
                  <span className={selectedRow.price_deviation_pct > 25 ? "text-[var(--accent-yellow)] font-semibold" : ""}>
                    {selectedRow.price_deviation_pct > 0 ? "+" : ""}
                    {selectedRow.price_deviation_pct}%
                  </span>
                </div>
              </div>
            )}
            {verifying ? (
              <div className="text-center py-6 text-[var(--text-secondary)]">
                {t("trade.haulingResults.verifying")}
              </div>
            ) : verifyData ? (
              <>
                <div className="flex justify-between">
                  <span className="text-[var(--text-secondary)]">{t("trade.haulingResults.maxExecutableQty")}</span>
                  <span className="font-semibold">{fmtNum(verifyData.max_executable_qty, 0)}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-secondary)]">{t("trade.haulingResults.weightedBuy")}</span>
                  <span>{fmtEvePrice(verifyData.weighted_buy_price)}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-secondary)]">{t("trade.haulingResults.weightedSell")}</span>
                  <span>{fmtEvePrice(verifyData.weighted_sell_price)}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-secondary)]">{t("trade.haulingResults.verifiedProfit")}</span>
                  <span
                    className={
                      verifyData.verified_net_profit > 0
                        ? "text-[var(--accent-green)] font-semibold"
                        : "text-[var(--accent-red)] font-semibold"
                    }
                  >
                    {fmtNum(verifyData.verified_net_profit, 0)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-secondary)]">{t("trade.haulingResults.verifiedIpj")}</span>
                  <span className="text-[var(--accent-cyan)] font-semibold">
                    {fmtNum(verifyData.verified_isk_per_jump, 0)}
                  </span>
                </div>
                {verifyData.route_unreachable && (
                  <div className="p-2 rounded-[2px] border border-[var(--accent-red)]/50 bg-[var(--accent-red)]/10 text-[11px] text-[var(--accent-red)]">
                    route_unreachable: no safe route (ISK/jump N/A)
                  </div>
                )}
                {verifyData.warnings.length > 0 && (
                  <div className="p-2 rounded-[2px] border border-[var(--accent-yellow)]/50 bg-[var(--accent-yellow)]/10 text-[11px] text-[var(--accent-yellow)]">
                    {t("trade.haulingResults.warningsPrefix", { msg: verifyData.warnings.join(" / ") })}
                  </div>
                )}
                <RhineButton
                  variant="primary"
                  className="w-full"
                  onClick={() => onToggleCartItem(selectedRow, verifyData)}
                >
                  {scopeCartByTypeId.has(selectedRow.type_id)
                    ? t("trade.haulingResults.removeFromCart")
                    : t("trade.haulingResults.addVerifiedToCart")}
                </RhineButton>
              </>
            ) : (
              <div className="text-center py-6 text-[var(--text-secondary)]">
                {t("trade.haulingResults.noDepthData")}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
