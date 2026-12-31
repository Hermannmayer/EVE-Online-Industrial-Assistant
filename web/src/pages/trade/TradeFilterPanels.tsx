/**
 * TradeFilterPanels — 跨区跑商工作台的起终点航线、运力船型、策略、预算与多维筛选面板。
 */

import React from "react";
import i18n from "../../i18n";
import { TRADE_HUBS } from "../../theme/tokens";
import { MetaGroupFilter } from "../../components/commerce/MetaGroupFilter";
import { MarketSourceSelect } from "../../components/commerce/MarketSourceSelect";
import { RhineBadge, RhineButton, RhineInput, RhineSearchField, RhineSelect } from "../../components/ui/RhineControls";
import { HelpPopover } from "../../components/ui/HelpPopover";
import { ToolbarDivider } from "../../components/ui/ToolbarDivider";

export type StrategyId = "instant_flip" | "hub_seeding" | "slow_buy";
export type TransportMode = "self" | "courier";
export type CourierPreset = "public" | "per_jump" | "freighter" | "custom";

export interface HighRiskSystem {
  system_id: number;
  name: string;
  security: number;
  ship_kills: number;
  pod_kills: number;
}

export interface TradeFilterState {
  srcRegion: string;
  dstRegion: string;
  strategy: StrategyId;
  transportMode: TransportMode;
  shipPreset: string;
  shipCap: number;
  maxCol: number;
  budgetIsk: number;
  singleBudgetPct: number;
  courierPerM3: number;
  courierPerJump: number;
  courierColPct: number;
  courierPreset: CourierPreset;
  avoidLowsec: boolean;
  avoidGank: boolean;
  filterAnomalies: boolean;
  maxPriceDeviationPct: number;
  minNetMarginPct: number;
  maxSellDays: number;
  minDailyIsk: number;
  minDailyOrders: number;
  minDstDailyVol: number;
  maxBacklogDays: number;
  minTripProfit: number;
  maxUnitVolume: number;
  metaGroups: number[];
  selectedGroupId: number | null;
  selectedGroupName: string;
  keyword: string;
}

export const RESETTABLE_FILTER_DEFAULTS = {
  metaGroups: [] as number[],
  selectedGroupId: null as number | null,
  selectedGroupName: "",
  minNetMarginPct: 0,
  maxSellDays: 7,
  minDailyIsk: 10_000_000,
  minDailyOrders: 3,
  minDstDailyVol: 0,
  maxBacklogDays: 0,
  minTripProfit: 0,
  maxUnitVolume: 0,
  filterAnomalies: true,
  maxPriceDeviationPct: 35,
  avoidLowsec: true,
  avoidGank: true,
  singleBudgetPct: 25,
  keyword: "",
};

export const INITIAL_FILTER_STATE: TradeFilterState = {
  ...RESETTABLE_FILTER_DEFAULTS,
  srcRegion: "Jita",
  dstRegion: "Amarr",
  strategy: "hub_seeding",
  transportMode: "self",
  shipPreset: "dst",
  shipCap: 62500,
  maxCol: 1_500_000_000,
  budgetIsk: 1_000_000_000,
  courierPerM3: 1000,
  courierPerJump: 0,
  courierColPct: 1.0,
  courierPreset: "public",
};

export const SHIP_PRESETS = [
  { id: "br", get label() { return i18n.t("trade.haulingFilter.ships.br"); }, cap: 10000, col: 1_500_000_000 },
  { id: "dst", get label() { return i18n.t("trade.haulingFilter.ships.dst"); }, cap: 62500, col: 1_500_000_000 },
  { id: "t1", get label() { return i18n.t("trade.haulingFilter.ships.t1"); }, cap: 25000, col: 200_000_000 },
  { id: "freighter", get label() { return i18n.t("trade.haulingFilter.ships.freighter"); }, cap: 850000, col: 3_000_000_000 },
] as const;

export const STRATEGY_OPTIONS = [
  { id: "instant_flip", get label() { return i18n.t("trade.haulingFilter.strategies.instantFlip"); }, get tip() { return i18n.t("trade.haulingFilter.strategies.instantFlipTip"); } },
  { id: "hub_seeding", get label() { return i18n.t("trade.haulingFilter.strategies.hubSeeding"); }, get tip() { return i18n.t("trade.haulingFilter.strategies.hubSeedingTip"); } },
  { id: "slow_buy", get label() { return i18n.t("trade.haulingFilter.strategies.slowBuy"); }, get tip() { return i18n.t("trade.haulingFilter.strategies.slowBuyTip"); } },
] as const;

export interface TradeFilterPanelsProps {
  filters: TradeFilterState;
  onPatch: (patch: Partial<TradeFilterState>) => void;
  jumps: number;
  highRisk: HighRiskSystem[];
  hasRows: boolean;
  onAutoFillCart: () => void;
  treeOpen: boolean;
  onToggleTree: () => void;
  moreOpen: boolean;
  onToggleMore: () => void;
  moreActiveCount: number;
  totalMatched: number;
  elapsedMs: number;
  loading: boolean;
  onRefresh: () => void;
  onResetFilters: () => void;
}

/**
 * 渲染跨区跑商工作台的顶部控制条、快递费率条、主筛选行与可折叠扩展筛选栏。
 */
export const TradeFilterPanels: React.FC<TradeFilterPanelsProps> = ({
  filters,
  onPatch,
  jumps,
  highRisk,
  hasRows,
  onAutoFillCart,
  treeOpen,
  onToggleTree,
  moreOpen,
  onToggleMore,
  moreActiveCount,
  totalMatched,
  elapsedMs,
  loading,
  onRefresh,
  onResetFilters,
}) => {
  const currentStrat = STRATEGY_OPTIONS.find((x) => x.id === filters.strategy) || STRATEGY_OPTIONS[1];

  const handleCourierPresetChange = (v: CourierPreset) => {
    if (v === "public") {
      onPatch({
        courierPreset: v,
        courierPerM3: 1000,
        courierPerJump: 0,
        courierColPct: 1.0,
        shipCap: 62500,
        maxCol: 1_500_000_000,
      });
    } else if (v === "per_jump") {
      onPatch({
        courierPreset: v,
        courierPerM3: 0,
        courierPerJump: 1_000_000,
        courierColPct: 1.0,
        shipCap: 62500,
        maxCol: 1_500_000_000,
      });
    } else if (v === "freighter") {
      onPatch({
        courierPreset: v,
        courierPerM3: 500,
        courierPerJump: 0,
        courierColPct: 0.5,
        shipCap: 850000,
        maxCol: 3_000_000_000,
      });
    } else {
      onPatch({ courierPreset: v });
    }
  };

  return (
    <>
      <div className="flex items-center justify-between gap-2 px-3 py-2 border-b border-[var(--border)] bg-[var(--bg-surface)] flex-wrap shrink-0">
        <div className="flex items-center gap-2 flex-wrap">
          <div className="inline-flex border border-[var(--border)] rounded-[2px] overflow-hidden">
            <button
              type="button"
              onClick={() => onPatch({ transportMode: "self" })}
              className={`px-2 py-1 text-[11px] cursor-pointer ${
                filters.transportMode === "self"
                  ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                  : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)]"
              }`}
            >
              {i18n.t("trade.haulingFilter.selfHaul")}
            </button>
            <button
              type="button"
              onClick={() => onPatch({ transportMode: "courier" })}
              className={`px-2 py-1 text-[11px] cursor-pointer ${
                filters.transportMode === "courier"
                  ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                  : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)]"
              }`}
            >
              {i18n.t("trade.haulingFilter.courier")}
            </button>
          </div>

          {filters.transportMode === "self" && (
            <RhineSelect
              size="compact"
              value={filters.shipPreset}
              onChange={(val) => {
                const p = SHIP_PRESETS.find((x) => x.id === val);
                if (p) onPatch({ shipPreset: p.id, shipCap: p.cap, maxCol: p.col });
              }}
              options={SHIP_PRESETS.map((p) => ({ value: p.id, label: p.label }))}
              className="min-w-[180px]"
            />
          )}

          <ToolbarDivider />

          <div className="inline-flex items-center gap-1">
            <MarketSourceSelect
              size="compact"
              value={filters.srcRegion}
              onChange={(val) => onPatch({ srcRegion: val })}
              valueMode="hub_or_source_id"
              className="min-w-[116px] max-w-[160px]"
            />
            <button
              type="button"
              onClick={() => onPatch({ srcRegion: filters.dstRegion, dstRegion: filters.srcRegion })}
              title={i18n.t("trade.haulingFilter.swapRouteTitle")}
              aria-label={i18n.t("trade.station.swapRoute")}
              className="inline-flex items-center justify-center w-[26px] h-[26px] border border-[var(--border)] rounded-[var(--radius-control)] text-[12px] hover:bg-[var(--row-hover-bg)] cursor-pointer"
            >
              ⇄
            </button>
            <MarketSourceSelect
              size="compact"
              value={filters.dstRegion}
              onChange={(val) => onPatch({ dstRegion: val })}
              valueMode="hub_or_source_id"
              className="min-w-[116px] max-w-[160px]"
            />
          </div>

          <RhineBadge tone="cyan">{i18n.t("trade.haulingFilter.jumpsBadge", { count: jumps })}</RhineBadge>
          {highRisk.length > 0 && (
            <RhineBadge tone="red">
              {i18n.t("trade.haulingFilter.highRiskBadge", { names: highRisk.map((s) => s.name).join(", ") })}
            </RhineBadge>
          )}

          <ToolbarDivider />

          <div className="inline-flex border border-[var(--border)] rounded-[var(--radius-control)] overflow-hidden">
            {STRATEGY_OPTIONS.map((opt) => (
              <button
                key={opt.id}
                type="button"
                title={opt.tip}
                onClick={() => onPatch({ strategy: opt.id })}
                className={`px-2 min-h-[24px] text-[11px] cursor-pointer ${
                  filters.strategy === opt.id
                    ? "bg-[var(--primary)]/16 text-[var(--primary)] font-semibold"
                    : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
          <HelpPopover label={currentStrat.label}>
            <div className="whitespace-pre-line text-[11px]">{currentStrat.tip}</div>
          </HelpPopover>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <RhineButton size="compact" onClick={onAutoFillCart} disabled={!hasRows}>
            {i18n.t("trade.haulingFilter.autoFillBtn")}
          </RhineButton>
        </div>
      </div>

      {filters.transportMode === "courier" && (
        <div className="flex items-center justify-between gap-3 px-3 py-2 border-b border-[var(--primary)]/40 bg-[var(--primary)]/8 flex-wrap shrink-0 text-[11px]">
          <div className="flex items-center gap-3 flex-wrap">
            <span className="font-semibold text-[var(--primary)]">{i18n.t("trade.haulingFilter.courierTitle")}</span>
            <RhineSelect
              size="compact"
              value={filters.courierPreset}
              onChange={(val) => handleCourierPresetChange(val as CourierPreset)}
              options={[
                { value: "public", label: i18n.t("trade.haulingFilter.courierPresets.public") },
                { value: "per_jump", label: i18n.t("trade.haulingFilter.courierPresets.perJump") },
                { value: "freighter", label: i18n.t("trade.haulingFilter.courierPresets.freighter") },
                { value: "custom", label: i18n.t("trade.haulingFilter.courierPresets.custom") },
              ]}
              className="min-w-[220px]"
            />
            <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
              <span>{i18n.t("trade.haulingFilter.iskPerM3")}</span>
              <input
                type="number"
                min={0}
                value={filters.courierPerM3}
                onChange={(e) =>
                  onPatch({ courierPreset: "custom", courierPerM3: Math.max(0, Number(e.target.value) || 0) })
                }
                className="w-16 text-right bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
              />
              <span>ISK</span>
            </label>
            <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
              <span>{i18n.t("trade.haulingFilter.iskPerJumpBase")}</span>
              <input
                type="number"
                min={0}
                value={Math.round(filters.courierPerJump / 1_000)}
                onChange={(e) =>
                  onPatch({
                    courierPreset: "custom",
                    courierPerJump: Math.max(0, Number(e.target.value) || 0) * 1_000,
                  })
                }
                className="w-16 text-right bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
              />
              <span>K</span>
            </label>
            <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
              <span>{i18n.t("trade.haulingFilter.collateralRate")}</span>
              <input
                type="number"
                min={0}
                max={10}
                step={0.1}
                value={filters.courierColPct}
                onChange={(e) =>
                  onPatch({
                    courierPreset: "custom",
                    courierColPct: Math.max(0, Math.min(10, Number(e.target.value) || 0)),
                  })
                }
                className="w-12 text-right bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
              />
              <span>%</span>
            </label>
            <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
              <span>{i18n.t("trade.haulingFilter.maxCargo")}</span>
              <input
                type="number"
                min={100}
                value={filters.shipCap}
                onChange={(e) =>
                  onPatch({ courierPreset: "custom", shipCap: Math.max(100, Number(e.target.value) || 62500) })
                }
                className="w-20 text-right bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
              />
              <span>m³</span>
            </label>
            <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
              <span>{i18n.t("trade.haulingFilter.maxCollateral")}</span>
              <input
                type="number"
                min={1}
                value={Math.round(filters.maxCol / 100_000_000)}
                onChange={(e) =>
                  onPatch({
                    courierPreset: "custom",
                    maxCol: Math.max(1, Number(e.target.value) || 15) * 100_000_000,
                  })
                }
                className="w-14 text-right bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
              />
              <span>{i18n.t("trade.haulingFilter.unitHundredMillion")}</span>
            </label>
          </div>
          <span className="text-[var(--text-secondary)]">
            {i18n.t("trade.haulingFilter.courierRouteHint", { jumps })}
          </span>
        </div>
      )}

      <div className="flex items-center justify-between gap-2 px-3 py-1.5 border-b border-[var(--border)]/60 flex-wrap shrink-0">
        <div className="flex items-center gap-2 flex-wrap">
          <RhineButton size="compact" onClick={onToggleTree}>
            {treeOpen ? i18n.t("trade.haulingFilter.collapseTree") : i18n.t("trade.haulingFilter.openTree")}
          </RhineButton>
          {filters.selectedGroupId !== null && (
            <button
              type="button"
              onClick={() => onPatch({ selectedGroupId: null, selectedGroupName: "" })}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[2px] border border-[var(--primary)]/60 bg-[var(--primary)]/12 text-[11px] text-[var(--primary)] cursor-pointer hover:bg-[var(--primary)]/20"
              title={i18n.t("trade.haulingFilter.clearGroupTitle")}
            >
              <span>
                {i18n.t("trade.haulingFilter.groupChip", {
                  name: filters.selectedGroupName || `#${filters.selectedGroupId}`,
                })}
              </span>
              <span>×</span>
            </button>
          )}
          <MetaGroupFilter selectedIds={filters.metaGroups} onChange={(metaGroups) => onPatch({ metaGroups })} />

          <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
            <span>{i18n.t("trade.haulingFilter.netMargin")}</span>
            <RhineSelect
              size="compact"
              value={String(filters.minNetMarginPct)}
              onChange={(val) => onPatch({ minNetMarginPct: Number(val) })}
              options={[
                { value: "0", label: i18n.t("trade.haulingFilter.unlimited") },
                { value: "5", label: "≥5%" },
                { value: "10", label: "≥10%" },
                { value: "15", label: "≥15%" },
                { value: "25", label: "≥25%" },
              ]}
              className="w-[74px]"
            />
          </label>

          {filters.strategy !== "instant_flip" && (
            <>
              <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
                <span>{i18n.t("trade.haulingFilter.sellDays")}</span>
                <RhineSelect
                  size="compact"
                  value={String(filters.maxSellDays)}
                  onChange={(val) => onPatch({ maxSellDays: Number(val) })}
                  options={[
                    { value: "3", label: i18n.t("trade.haulingFilter.daysLe", { days: 3 }) },
                    { value: "7", label: i18n.t("trade.haulingFilter.daysLe", { days: 7 }) },
                    { value: "14", label: i18n.t("trade.haulingFilter.daysLe", { days: 14 }) },
                    { value: "0", label: i18n.t("trade.haulingFilter.unlimited") },
                  ]}
                  className="w-[74px]"
                />
              </label>

              <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
                <span>{i18n.t("trade.haulingFilter.dailyIsk")}</span>
                <RhineSelect
                  size="compact"
                  value={String(filters.minDailyIsk)}
                  onChange={(val) => onPatch({ minDailyIsk: Number(val) })}
                  options={[
                    { value: "0", label: i18n.t("trade.haulingFilter.unlimited") },
                    { value: String(10_000_000), label: "≥10M" },
                    { value: String(50_000_000), label: "≥50M" },
                    { value: String(200_000_000), label: "≥200M" },
                  ]}
                  className="w-[82px]"
                />
              </label>

              <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
                <span>{i18n.t("trade.haulingFilter.dailyOrders")}</span>
                <RhineSelect
                  size="compact"
                  value={String(filters.minDailyOrders)}
                  onChange={(val) => onPatch({ minDailyOrders: Number(val) })}
                  options={[
                    { value: "0", label: i18n.t("trade.haulingFilter.unlimited") },
                    { value: "3", label: "≥3" },
                    { value: "10", label: "≥10" },
                    { value: "25", label: "≥25" },
                  ]}
                  className="w-[68px]"
                />
              </label>
            </>
          )}

          <label className="inline-flex items-center gap-1 text-[11px] cursor-pointer">
            <input
              type="checkbox"
              checked={filters.filterAnomalies}
              onChange={(e) => onPatch({ filterAnomalies: e.target.checked })}
            />
            <span>{i18n.t("trade.haulingFilter.filterAnomaly")}</span>
            <HelpPopover label={i18n.t("trade.station.anomalyHelp")}>
              <div className="whitespace-pre-line text-[11px]">
                {i18n.t("trade.haulingFilter.anomalyRuleTip", { dev: filters.maxPriceDeviationPct })}
              </div>
            </HelpPopover>
          </label>

          <RhineButton size="compact" onClick={onToggleMore}>
            {moreOpen
              ? i18n.t("trade.haulingFilter.collapseFilters")
              : moreActiveCount > 0
                ? i18n.t("trade.haulingFilter.moreFiltersCount", { count: moreActiveCount })
                : i18n.t("trade.haulingFilter.moreFilters")}
          </RhineButton>
        </div>

        <div className="flex items-center gap-2">
          <span className="text-[11px] text-[var(--text-secondary)] tabular-nums">
            {i18n.t("trade.haulingFilter.matchedSummary", { count: totalMatched, ms: elapsedMs })}
          </span>
          <RhineSearchField
            value={filters.keyword}
            onChange={(keyword) => onPatch({ keyword })}
            onSubmit={onRefresh}
            placeholder={i18n.t("trade.haulingFilter.searchPlaceholder")}
            className="w-[170px]"
          />
          <RhineButton
            size="compact"
            icon="arrows-clockwise"
            title={i18n.t("trade.haulingFilter.refreshTitle")}
            disabled={loading}
            onClick={onRefresh}
          />
        </div>
      </div>

      {moreOpen && (
        <div className="flex items-center gap-3 px-3 py-1.5 border-b border-[var(--border)]/60 bg-[var(--bg-surface)]/70 flex-wrap shrink-0 text-[11px] text-[var(--text-secondary)]">
          <label className="inline-flex items-center gap-1">
            <span>{i18n.t("trade.haulingFilter.minDailyVol")}</span>
            <RhineInput
              type="number"
              min={0}
              value={filters.minDstDailyVol}
              onChange={(e) => onPatch({ minDstDailyVol: Math.max(0, Number(e.target.value) || 0) })}
              className="w-[76px] text-right tabular-nums"
            />
          </label>
          <label className="inline-flex items-center gap-1">
            <span>{i18n.t("trade.haulingFilter.maxBacklog")}</span>
            <RhineSelect
              size="compact"
              value={String(filters.maxBacklogDays)}
              onChange={(val) => onPatch({ maxBacklogDays: Number(val) })}
              options={[
                { value: "0", label: i18n.t("trade.haulingFilter.unlimited") },
                { value: "7", label: i18n.t("trade.haulingFilter.daysLe", { days: 7 }) },
                { value: "15", label: i18n.t("trade.haulingFilter.daysLe", { days: 15 }) },
                { value: "30", label: i18n.t("trade.haulingFilter.daysLe", { days: 30 }) },
              ]}
              className="w-[74px]"
            />
          </label>
          <label className="inline-flex items-center gap-1">
            <span>{i18n.t("trade.haulingFilter.minTripProfitM")}</span>
            <RhineInput
              type="number"
              min={0}
              step={1}
              value={filters.minTripProfit > 0 ? filters.minTripProfit / 1_000_000 : ""}
              placeholder={i18n.t("trade.haulingFilter.unlimited")}
              onChange={(e) => onPatch({ minTripProfit: Math.max(0, Number(e.target.value) || 0) * 1_000_000 })}
              className="w-[68px] text-right tabular-nums"
            />
          </label>
          <label className="inline-flex items-center gap-1">
            <span>{i18n.t("trade.haulingFilter.maxUnitVol")}</span>
            <RhineInput
              type="number"
              min={0}
              value={filters.maxUnitVolume > 0 ? filters.maxUnitVolume : ""}
              placeholder={i18n.t("trade.haulingFilter.unlimited")}
              onChange={(e) => onPatch({ maxUnitVolume: Math.max(0, Number(e.target.value) || 0) })}
              className="w-[68px] text-right tabular-nums"
            />
          </label>
          <label className="inline-flex items-center gap-1">
            <span>{i18n.t("trade.haulingFilter.budgetM")}</span>
            <RhineInput
              type="number"
              value={Math.round(filters.budgetIsk / 1_000_000)}
              onChange={(e) => onPatch({ budgetIsk: Math.max(10, Number(e.target.value) || 100) * 1_000_000 })}
              className="w-[72px] text-right tabular-nums"
            />
          </label>
          <label className="inline-flex items-center gap-1" title={i18n.t("trade.haulingFilter.singleItemCapTip")}>
            <span>{i18n.t("trade.haulingFilter.singleItemCapLabel")}</span>
            <RhineInput
              type="number"
              min={5}
              max={100}
              value={filters.singleBudgetPct}
              onChange={(e) =>
                onPatch({ singleBudgetPct: Math.max(5, Math.min(100, Number(e.target.value) || 25)) })
              }
              className="w-[68px] text-center tabular-nums"
            />
          </label>
          <label className="inline-flex items-center gap-1 cursor-pointer" title={i18n.t("onboarding.tips.highsec")}>
            <input
              type="checkbox"
              checked={filters.avoidLowsec}
              onChange={(e) => onPatch({ avoidLowsec: e.target.checked })}
            />
            <span>{i18n.t("trade.haulingFilter.highSecOnly")}</span>
          </label>
          <label className="inline-flex items-center gap-1 cursor-pointer">
            <input
              type="checkbox"
              checked={filters.avoidGank}
              onChange={(e) => onPatch({ avoidGank: e.target.checked })}
            />
            <span>{i18n.t("trade.haulingFilter.avoidGank")}</span>
          </label>
          <label className="inline-flex items-center gap-1" title={i18n.t("trade.haulingFilter.maxDevTip")}>
            <span>{i18n.t("trade.haulingFilter.maxDevLabel")}</span>
            <input
              type="number"
              min={5}
              max={500}
              value={filters.maxPriceDeviationPct}
              onChange={(e) =>
                onPatch({ maxPriceDeviationPct: Math.max(5, Math.min(500, Number(e.target.value) || 35)) })
              }
              className="w-14 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <RhineButton size="compact" onClick={onResetFilters}>
            {i18n.t("trade.haulingFilter.resetFilters")}
          </RhineButton>
        </div>
      )}
    </>
  );
};
