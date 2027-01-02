/**
 * 蹲站做市主页面 StationTradingPage — 可点击表头排序 + 收/卖双维度成交诊断 + 防操纵 + 实时订单簿抽屉。
 */

import React, { useEffect, useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { fmtNum } from "../../lib/api";
import { useTranslation } from "react-i18next";
import { MarketTreeDrawer } from "../../components/commerce/MarketTreeDrawer";
import { MetaGroupFilter } from "../../components/commerce/MetaGroupFilter";
import { MarketSourceSelect } from "../../components/commerce/MarketSourceSelect";
import { MarketSourceHealthBanner } from "../../components/commerce/MarketSourceHealthBanner";
import { InventoryAwarenessBadge } from "../../components/commerce/InventoryAwarenessBadge";
import { useInventoryAwareness } from "../../hooks/useInventoryAwareness";
import { RhineBadge, RhineButton, RhineSearchField, RhineSelect } from "../../components/ui/RhineControls";
import { ItemIcon } from "../../components/ui/RhineIcon";
import { HelpPopover } from "../../components/ui/HelpPopover";
import { OrderbookDrawer } from "./components/OrderbookDrawer";
import { useStationTrading } from "./hooks/useStationTrading";

const EASE_META = {
  fast: { tone: "green" as const, buyKey: "trade.station.page.ease.fastBuy", sellKey: "trade.station.page.ease.fastSell" },
  medium: { tone: "yellow" as const, buyKey: "trade.station.page.ease.medium", sellKey: "trade.station.page.ease.medium" },
  slow: { tone: "red" as const, buyKey: "trade.station.page.ease.slowBuy", sellKey: "trade.station.page.ease.slowSell" },
};

function fmtCompactIsk(v: number): string {
  if (v >= 1_000_000_000) return `${(v / 1_000_000_000).toFixed(2)}B`;
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`;
  if (v >= 1_000) return `${(v / 1_000).toFixed(0)}K`;
  return String(Math.round(v));
}

export interface StationTradingPageProps {
  active?: boolean;
}

export const StationTradingPage: React.FC<StationTradingPageProps> = ({ active = true }) => {
  const { t } = useTranslation();
  const st = useStationTrading();
  const awareness = useInventoryAwareness();
  const [hideExposed, setHideExposed] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const bodyRef = useRef<HTMLDivElement | null>(null);
  const [bodyWidth, setBodyWidth] = useState<number>(() =>
    typeof window !== "undefined" ? window.innerWidth : 1280
  );

  useEffect(() => {
    const el = bodyRef.current;
    if (!el) return;
    const sync = () => {
      if (el.clientWidth > 0) setBodyWidth(el.clientWidth);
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

  const isNarrowBody = bodyWidth > 0 && bodyWidth < 1100;
  const displayRows = React.useMemo(
    () => (hideExposed ? st.rows.filter((r) => !awareness.hasExposure(r.type_id)) : st.rows),
    [hideExposed, st.rows, awareness]
  );

  const moreActiveCount =
    (st.minDailyVolume > 0 ? 1 : 0) +
    (st.minBuyPrice > 0 || st.maxBuyPrice > 0 ? 1 : 0) +
    (st.minBreakevenRelists > 0 ? 1 : 0) +
    (st.maxPositionIsk !== 100_000_000 ? 1 : 0) +
    (st.maxPriceDeviationPct !== 45 ? 1 : 0) +
    (st.maxMarginAnomalyPct !== 60 ? 1 : 0);

  const virtualizer = useVirtualizer({
    count: displayRows.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => 44,
    overscan: 12,
  });

  useEffect(() => {
    if (active) {
      virtualizer.measure();
    }
  }, [active, virtualizer]);

  const sortArrow = (col: string) =>
    st.sortBy === col ? (st.sortDir === "desc" ? " ▼" : " ▲") : "";

  const headerBtn = (col: string, label: string, align: "left" | "right" | "center" = "right") => (
    <button
      type="button"
      onClick={() => st.toggleSort(col)}
      className={`cursor-pointer select-none hover:text-[var(--text-bright)] transition-colors ${
        st.sortBy === col ? "text-[var(--primary)] font-bold" : ""
      } ${align === "right" ? "text-right w-full" : align === "center" ? "text-center w-full" : "text-left w-full"}`}
    >
      {label}
      {sortArrow(col)}
    </button>
  );

  return (
    <div className="flex flex-col w-full h-full min-h-0 bg-[var(--page-bg)] text-[var(--text-primary)]">
      {/* 顶栏配置 */}
      <div className="flex items-center justify-between gap-2 px-3 py-2 border-b border-[var(--border)] bg-[var(--bg-surface)] flex-wrap shrink-0">
        <div className="flex items-center gap-2 flex-wrap">
          <MarketSourceSelect
            size="compact"
            value={st.sourceId || `region:${st.regionId}`}
            onChange={(val, src) => {
              st.setSourceId(val);
              if (src && src.region_id > 0) st.setRegionId(src.region_id);
              else if (val.startsWith("region:")) st.setRegionId(Number(val.split(":")[1]) || 10000002);
            }}
            valueMode="source_id"
            className="min-w-[140px] max-w-[170px]"
          />

          <RhineSelect
            size="compact"
            value={st.selectedCharName}
            onChange={st.selectCharacter}
            options={[
              { value: "", label: t("trade.station.page.defaultTaxChar") },
              ...st.characters.map((c) => ({
                value: c.character_name,
                label: c.character_name,
              })),
            ]}
            className="min-w-[155px]"
          />

          {st.profile && (
            <div
              className="inline-flex items-center gap-1.5 text-[11px] tabular-nums"
              title={t("trade.station.page.profileTooltip", {
                acc: st.profile.accounting_level,
                brk: st.profile.broker_relations_level,
                adv: st.profile.advanced_broker_relations_level,
                fac: st.profile.faction_standing.toFixed(2),
                corp: st.profile.corp_standing.toFixed(2),
              })}
            >
              <RhineBadge tone="cyan">
                {t("trade.station.page.salesTaxBadge", { pct: (st.profile.sales_tax_rate * 100).toFixed(2) })}
              </RhineBadge>
              <RhineBadge tone="neutral">
                {t("trade.station.page.brokerBadge", { pct: (st.profile.npc_broker_rate * 100).toFixed(2) })}
              </RhineBadge>
              {st.profile.standings_source === "esi" && (
                <RhineBadge tone="green">{t("trade.station.page.esiStandingBadge")}</RhineBadge>
              )}
              {st.profile.standings_source === "char_config" && (
                <RhineBadge tone="neutral">{t("trade.station.page.settingsStandingBadge")}</RhineBadge>
              )}
              {st.profile.standings_source !== "esi" &&
                st.profile.standings_source !== "char_config" &&
                st.profile.needs_reauth && (
                  <RhineBadge tone="yellow">{t("trade.station.page.noStandingBadge")}</RhineBadge>
                )}
            </div>
          )}

          {st.currentHub.satellite && (
            <label className="inline-flex items-center gap-1 text-[11px] cursor-pointer px-2 py-0.5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)]">
              <input
                type="checkbox"
                checked={st.useSatelliteBuy}
                onChange={(e) => st.setUseSatelliteBuy(e.target.checked)}
              />
              <span>{t("trade.station.page.satelliteLabel", { name: st.currentHub.satellite })}</span>
              {st.useSatelliteBuy && (
                <input
                  type="number"
                  min={0}
                  max={5}
                  step={0.1}
                  value={st.satelliteOwnerTaxPct}
                  onChange={(e) => st.setSatelliteOwnerTaxPct(Math.max(0, Number(e.target.value) || 0))}
                  className="w-11 text-right bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] px-1 text-[11px] tabular-nums"
                  title={t("trade.station.page.citadelTaxTitle")}
                />
              )}
            </label>
          )}

          <div className="inline-flex items-center gap-1.5 text-[11px] text-[var(--text-secondary)]">
            <span className="inline-flex items-center gap-1">
              <span>{t("trade.station.buyRelistShort")}</span>
              <input
                type="number"
                min={0}
                max={20}
                value={st.buyRelists}
                onChange={(e) => st.setBuyRelists(Math.max(0, Number(e.target.value) || 0))}
                className="w-11 min-h-[24px] text-center bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[var(--radius-control)] py-0.5 tabular-nums text-[var(--text-primary)]"
                title={t("trade.station.buyRelistTip")}
              />
            </span>
            <span className="text-[var(--border-strong)]">/</span>
            <span className="inline-flex items-center gap-1">
              <span>{t("trade.station.sellRelistShort")}</span>
              <input
                type="number"
                min={0}
                max={20}
                value={st.sellRelists}
                onChange={(e) => st.setSellRelists(Math.max(0, Number(e.target.value) || 0))}
                className="w-11 min-h-[24px] text-center bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[var(--radius-control)] py-0.5 tabular-nums text-[var(--text-primary)]"
                title={t("trade.station.sellRelistTip")}
              />
            </span>
          </div>
        </div>
      </div>

      {/* 筛选条 */}
      <div className="flex items-center justify-between gap-2 px-3 py-1.5 border-b border-[var(--border)]/60 flex-wrap shrink-0">
        <div className="flex items-center gap-2 flex-wrap">
          <RhineButton size="compact" onClick={() => st.setTreeOpen((v) => !v)}>
            {st.treeOpen ? t("trade.station.page.collapseTree") : t("trade.station.page.openTree")}
          </RhineButton>
          {st.selectedGroupId !== null && (
            <button
              type="button"
              onClick={() => {
                st.setSelectedGroupId(null);
                st.setSelectedGroupName("");
              }}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[2px] border border-[var(--primary)]/60 bg-[var(--primary)]/12 text-[11px] text-[var(--primary)] cursor-pointer hover:bg-[var(--primary)]/20"
              title={t("trade.station.page.clearGroupTitle")}
            >
              <span>{t("trade.station.page.groupChip", { name: st.selectedGroupName || `#${st.selectedGroupId}` })}</span>
              <span>×</span>
            </button>
          )}
          <MetaGroupFilter selectedIds={st.metaGroups} onChange={st.setMetaGroups} />

          {/* 收/卖流动性快捷胶囊 */}
          <div className="inline-flex border border-[var(--border)] rounded-[2px] overflow-hidden">
            {(
              [
                ["", t("trade.station.page.fillBias.all")],
                ["balanced", t("trade.station.page.fillBias.balanced")],
                ["easy_buy", t("trade.station.page.fillBias.easyBuy")],
                ["easy_sell", t("trade.station.page.fillBias.easySell")],
              ] as const
            ).map(([val, label]) => (
              <button
                key={val || "all"}
                type="button"
                onClick={() => st.setBalanceFilter(val)}
                className={`px-2 py-0.5 text-[11px] cursor-pointer ${
                  st.balanceFilter === val
                    ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                    : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
            <span>{t("trade.station.page.netMargin")}</span>
            <RhineSelect
              size="compact"
              value={String(st.minNetMarginPct)}
              onChange={(val) => st.setMinNetMarginPct(Number(val))}
              options={[
                { value: "0", label: t("trade.station.page.unlimited") },
                { value: "3", label: "≥3%" },
                { value: "5", label: "≥5%" },
                { value: "10", label: "≥10%" },
                { value: "15", label: "≥15%" },
                { value: "25", label: "≥25%" },
              ]}
              className="w-[74px]"
            />
          </label>

          <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
            <span>{t("trade.station.page.dailyIsk")}</span>
            <RhineSelect
              size="compact"
              value={String(st.minDailyIsk)}
              onChange={(val) => st.setMinDailyIsk(Number(val))}
              options={[
                { value: "0", label: t("trade.station.page.unlimited") },
                { value: String(10_000_000), label: "≥10M" },
                { value: String(50_000_000), label: "≥50M" },
                { value: String(200_000_000), label: "≥200M" },
                { value: String(500_000_000), label: "≥500M" },
              ]}
              className="w-[82px]"
            />
          </label>

          <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
            <span>{t("trade.station.page.dailyOrders")}</span>
            <RhineSelect
              size="compact"
              value={String(st.minDailyOrders)}
              onChange={(val) => st.setMinDailyOrders(Number(val))}
              options={[
                { value: "0", label: t("trade.station.page.unlimited") },
                { value: "5", label: "≥5" },
                { value: "10", label: "≥10" },
                { value: "25", label: "≥25" },
              ]}
              className="w-[68px]"
            />
          </label>

          <label className="inline-flex items-center gap-1 text-[11px] cursor-pointer">
            <input
              type="checkbox"
              checked={st.filterAnomalies}
              onChange={(e) => st.setFilterAnomalies(e.target.checked)}
            />
            <span>{t("trade.station.page.filterAnomaly")}</span>
            <HelpPopover label={t("trade.station.anomalyHelp")}>
              <div className="whitespace-pre-line text-[11px]">
                {t("trade.station.page.anomalyRuleTip", {
                  dev: st.maxPriceDeviationPct,
                  margin: st.maxMarginAnomalyPct,
                })}
              </div>
            </HelpPopover>
          </label>

          <RhineButton size="compact" onClick={() => setMoreOpen((v) => !v)}>
            {moreOpen
              ? t("trade.station.page.collapseFilters")
              : moreActiveCount > 0
                ? t("trade.station.page.moreFiltersCount", { count: moreActiveCount })
                : t("trade.station.page.moreFilters")}
          </RhineButton>
        </div>

        <div className="flex items-center gap-2">
          <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)] cursor-pointer select-none whitespace-nowrap">
            <input
              type="checkbox"
              checked={hideExposed}
              onChange={(e) => setHideExposed(e.target.checked)}
              className="accent-[var(--primary)]"
            />
            <span>{t("common.awareness.hideExposed")}</span>
          </label>
          <span className="text-[11px] text-[var(--text-secondary)] tabular-nums">
            {t("trade.station.page.matchedSummary", { count: st.totalMatched, ms: st.elapsedMs })}
          </span>
          <RhineSearchField
            value={st.keyword}
            onChange={st.setKeyword}
            onSubmit={() => void st.reload()}
            placeholder={t("trade.station.page.searchPlaceholder")}
            className="w-[180px]"
          />
          <RhineButton
            size="compact"
            icon="arrows-clockwise"
            title={t("trade.station.page.refreshTitle")}
            disabled={st.loading}
            onClick={() => void st.reload()}
          />
        </div>
      </div>

      {moreOpen && (
        <div className="flex items-center gap-3 px-3 py-1.5 border-b border-[var(--border)]/60 bg-[var(--bg-surface)]/70 flex-wrap shrink-0 text-[11px] text-[var(--text-secondary)]">
          <label className="inline-flex items-center gap-1">
            <span>{t("trade.station.page.minDailyVol")}</span>
            <input
              type="number"
              min={0}
              value={st.minDailyVolume}
              onChange={(e) => st.setMinDailyVolume(Math.max(0, Number(e.target.value) || 0))}
              className="w-20 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <label className="inline-flex items-center gap-1">
            <span>{t("trade.station.page.priceRangeM")}</span>
            <input
              type="number"
              min={0}
              step={0.5}
              placeholder={t("trade.station.page.minPlaceholder")}
              value={st.minBuyPrice > 0 ? st.minBuyPrice / 1_000_000 : ""}
              onChange={(e) => st.setMinBuyPrice(Math.max(0, Number(e.target.value) || 0) * 1_000_000)}
              className="w-16 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
            <span>~</span>
            <input
              type="number"
              min={0}
              step={1}
              placeholder={t("trade.station.page.unlimited")}
              value={st.maxBuyPrice > 0 ? st.maxBuyPrice / 1_000_000 : ""}
              onChange={(e) => st.setMaxBuyPrice(Math.max(0, Number(e.target.value) || 0) * 1_000_000)}
              className="w-16 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <label className="inline-flex items-center gap-1">
            <span>{t("trade.station.page.minBreakevenRelists")}</span>
            <input
              type="number"
              min={0}
              value={st.minBreakevenRelists}
              onChange={(e) => st.setMinBreakevenRelists(Math.max(0, Number(e.target.value) || 0))}
              className="w-14 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
            <span>{t("trade.station.page.timesUnit")}</span>
          </label>
          <label className="inline-flex items-center gap-1">
            <span>{t("trade.station.page.maxCapitalM")}</span>
            <input
              type="number"
              min={1}
              value={Math.round(st.maxPositionIsk / 1_000_000)}
              onChange={(e) => st.setMaxPositionIsk(Math.max(1, Number(e.target.value) || 100) * 1_000_000)}
              className="w-20 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <label className="inline-flex items-center gap-1" title={t("trade.station.page.maxDevTip")}>
            <span>{t("trade.station.page.maxDevLabel")}</span>
            <input
              type="number"
              min={5}
              max={500}
              value={st.maxPriceDeviationPct}
              onChange={(e) => st.setMaxPriceDeviationPct(Math.max(5, Math.min(500, Number(e.target.value) || 45)))}
              className="w-14 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <label className="inline-flex items-center gap-1" title={t("trade.station.page.maxMarginTip")}>
            <span>{t("trade.station.page.maxMarginLabel")}</span>
            <input
              type="number"
              min={10}
              max={500}
              value={st.maxMarginAnomalyPct}
              onChange={(e) => st.setMaxMarginAnomalyPct(Math.max(10, Math.min(500, Number(e.target.value) || 60)))}
              className="w-14 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <RhineButton size="compact" onClick={st.resetFilters}>
            {t("trade.station.page.resetFilters")}
          </RhineButton>
        </div>
      )}

      {/* 主体：分类树抽屉 + 虚拟化可排序 7 列表 + 订单簿抽屉 */}
      <div ref={bodyRef} className="relative flex-1 min-h-0 flex gap-2 p-2">
        {st.treeOpen && (
          <div
            className={
              isNarrowBody
                ? "absolute inset-y-2 left-2 z-30 flex shadow-2xl"
                : "shrink-0 h-full flex"
            }
          >
            <MarketTreeDrawer
              open={st.treeOpen}
              selectedGroupId={st.selectedGroupId}
              onSelect={(id, name) => {
                st.setSelectedGroupId(id);
                st.setSelectedGroupName(name || "");
              }}
              onClose={() => st.setTreeOpen(false)}
            />
          </div>
        )}

        <div className="flex-1 min-w-0 flex flex-col border border-[var(--border)] rounded-[var(--radius-panel)] bg-[var(--bg-surface)] overflow-x-auto overflow-y-hidden">
          <div className="min-w-[880px] flex-1 min-h-0 flex flex-col">
          <div className="grid grid-cols-[minmax(180px,2fr)_1.2fr_1fr_0.85fr_0.8fr_1fr_1.45fr] items-center px-3 py-1.5 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[11px] text-[var(--text-secondary)] font-semibold shrink-0">
            <div>{t("trade.station.page.colItem")}</div>
            <div>{headerBtn("rec_sell_price", t("trade.station.page.colRecPrice"))}</div>
            <div>{headerBtn("unit_net_profit", t("trade.station.page.colUnitProfit"))}</div>
            <div>{headerBtn("net_margin_pct", t("trade.station.page.colNetMargin"))}</div>
            <div>{headerBtn("breakeven_relists", t("trade.station.page.colBreakeven"))}</div>
            <div>{headerBtn("daily_net_profit", t("trade.station.page.colDailyProfit"))}</div>
            <div>{headerBtn("daily_orders", t("trade.station.page.colEaseDiag"), "center")}</div>
          </div>

          <div ref={scrollRef} className="flex-1 min-h-0 overflow-auto">
            {st.error ? (
              <div className="p-6 text-center text-[12px] text-[var(--accent-red)]">{st.error}</div>
            ) : displayRows.length === 0 ? (
              <div className="p-8 text-center text-[12px] text-[var(--text-secondary)]">
                {st.loading ? t("trade.station.page.scanning") : t("trade.station.page.empty")}
              </div>
            ) : (
              <div style={{ height: `${virtualizer.getTotalSize()}px`, position: "relative", width: "100%" }}>
                {virtualizer.getVirtualItems().map((vi) => {
                  const row = displayRows[vi.index]!;
                  const activeRow = st.selectedRow?.type_id === row.type_id;
                  const buyEase = EASE_META[row.buy_fill_ease || "slow"];
                  const sellEase = EASE_META[row.sell_fill_ease || "slow"];
                  const isSpike = row.risk_flags?.includes("wide_spread_anomaly");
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
                      onClick={() => st.setSelectedRow(row)}
                      className={`grid grid-cols-[minmax(180px,2fr)_1.2fr_1fr_0.85fr_0.8fr_1fr_1.45fr] items-center px-3 text-[12px] border-b border-[var(--border)]/35 cursor-pointer tabular-nums ${
                        activeRow ? "bg-[var(--row-selected-bg)]" : "hover:bg-[var(--row-hover-bg)]"
                      }`}
                    >
                      <div className="flex items-center gap-2 min-w-0 pr-2">
                        <ItemIcon typeId={row.type_id} url={row.icon_url} size={22} />
                        <div className="min-w-0">
                          <div className="flex items-center gap-1 min-w-0">
                            <span className="truncate font-medium">{row.name}</span>
                            {isSpike && <RhineBadge tone="red">{t("trade.station.page.spikeBadge")}</RhineBadge>}
                            {awareness.hasExposure(row.type_id) && (
                              <InventoryAwarenessBadge entry={awareness.getAwareness(row.type_id)} />
                            )}
                          </div>
                          <div className="text-[10px] text-[var(--text-secondary)] truncate">{row.en_name}</div>
                        </div>
                      </div>
                      <div className="text-right leading-tight">
                        <div className="text-[var(--accent-green)] text-[11px]">{fmtNum(row.rec_buy_price, 2)}</div>
                        <div className="text-[var(--accent-orange)] text-[11px]">{fmtNum(row.rec_sell_price, 2)}</div>
                      </div>
                      <div className="text-right text-[var(--accent-green)]">{fmtNum(row.unit_net_profit, 0)}</div>
                      <div className="text-right">{row.net_margin_pct.toFixed(1)}%</div>
                      <div
                        className={`text-right ${
                          row.breakeven_relists <= 5 ? "text-[var(--accent-red)] font-semibold" : ""
                        }`}
                      >
                        {t("trade.station.page.relistsValue", { count: row.breakeven_relists })}
                      </div>
                      <div className="text-right font-semibold text-[var(--accent-green)]">
                        {fmtCompactIsk(row.daily_net_profit)}
                      </div>
                      <div
                        className="flex flex-col items-center justify-center leading-tight gap-0.5"
                        title={t("trade.station.page.fillBiasTip", { pct: (row.fill_bias * 100).toFixed(0) })}
                      >
                        <div className="flex items-center gap-1">
                          <RhineBadge tone={buyEase.tone}>
                            {t("trade.station.page.buyPrefix", { label: t(buyEase.buyKey) })}
                          </RhineBadge>
                          <RhineBadge tone={sellEase.tone}>
                            {t("trade.station.page.sellPrefix", { label: t(sellEase.sellKey) })}
                          </RhineBadge>
                        </div>
                        <div className="text-[10px] text-[var(--text-secondary)]">
                          {t("trade.station.page.dailyAvgMeta", {
                            orders: fmtNum(row.daily_orders, 0),
                            isk: fmtCompactIsk(row.daily_isk),
                          })}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
          </div>
        </div>

        {st.selectedRow && (
          <div
            className={
              isNarrowBody
                ? "absolute inset-y-2 right-2 z-30 flex shadow-2xl max-w-[92%]"
                : "shrink-0 h-full flex"
            }
          >
            <OrderbookDrawer
              regionId={st.regionId}
              hubName={st.currentHub.name}
              row={st.selectedRow}
              onClose={() => st.setSelectedRow(null)}
            />
          </div>
        )}
      </div>
    </div>
  );
};
