/**
 * TradeFilterPanels — 跨区跑商工作台的起终点航线、运力船型、策略、预算与多维筛选面板。
 */

import React from "react";
import i18n from "../../i18n";
import { TRADE_HUBS } from "../../theme/tokens";
import { MetaGroupFilter } from "../../components/commerce/MetaGroupFilter";
import { RhineBadge, RhineButton, RhineSearchField } from "../../components/ui/RhineControls";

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
  { id: "br", label: "偷运舰 (10k m³ / 15亿)", cap: 10000, col: 1_500_000_000 },
  { id: "dst", label: "深空运输 (62.5k m³ / 15亿)", cap: 62500, col: 1_500_000_000 },
  { id: "t1", label: "常规工业 (25k m³ / 2亿)", cap: 25000, col: 200_000_000 },
  { id: "freighter", label: "货舰 (850k m³ / 30亿)", cap: 850000, col: 3_000_000_000 },
] as const;

export const STRATEGY_OPTIONS = [
  { id: "instant_flip", label: "立即套现", tip: "起点直买 → 终点砸买单（0天秒回款）" },
  { id: "hub_seeding", label: "主流铺货", tip: "起点直买 → 终点挂卖单（推荐主力）" },
  { id: "slow_buy", label: "挂单蹲收", tip: "起点挂买单 → 终点挂卖单（利润最高）" },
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
              自己开船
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
              外包快递
            </button>
          </div>

          {filters.transportMode === "self" && (
            <select
              value={filters.shipPreset}
              onChange={(e) => {
                const p = SHIP_PRESETS.find((x) => x.id === e.target.value);
                if (p) onPatch({ shipPreset: p.id, shipCap: p.cap, maxCol: p.col });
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

          <div className="inline-flex items-center gap-1">
            <select
              value={filters.srcRegion}
              onChange={(e) => onPatch({ srcRegion: e.target.value })}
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
              onClick={() => onPatch({ srcRegion: filters.dstRegion, dstRegion: filters.srcRegion })}
              title="一键换向查回程"
              className="px-1.5 py-0.5 border border-[var(--border)] rounded-[2px] text-[11px] hover:bg-[var(--row-hover-bg)] cursor-pointer"
            >
              ⇄
            </button>
            <select
              value={filters.dstRegion}
              onChange={(e) => onPatch({ dstRegion: e.target.value })}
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
                onClick={() => onPatch({ strategy: opt.id })}
                className={`px-2 py-1 text-[11px] cursor-pointer ${
                  filters.strategy === opt.id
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
          <RhineButton size="compact" onClick={onAutoFillCart} disabled={!hasRows}>
            一键拼满一船
          </RhineButton>
        </div>
      </div>

      {filters.transportMode === "courier" && (
        <div className="flex items-center justify-between gap-3 px-3 py-2 border-b border-[var(--primary)]/40 bg-[var(--primary)]/8 flex-wrap shrink-0 text-[11px]">
          <div className="flex items-center gap-3 flex-wrap">
            <span className="font-semibold text-[var(--primary)]">外包快递费用设置</span>
            <select
              value={filters.courierPreset}
              onChange={(e) => handleCourierPresetChange(e.target.value as CourierPreset)}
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
                value={filters.courierPerM3}
                onChange={(e) =>
                  onPatch({ courierPreset: "custom", courierPerM3: Math.max(0, Number(e.target.value) || 0) })
                }
                className="w-16 text-right bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
              />
              <span>ISK</span>
            </label>
            <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
              <span>每跳基础费</span>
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
              <span>抵押费率</span>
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
              <span>单包上限</span>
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
              <span>抵押上限</span>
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
              <span>亿</span>
            </label>
          </div>
          <span className="text-[var(--text-secondary)]">
            当前航线 {jumps} 跳，列表净利已自动扣除快递运费
          </span>
        </div>
      )}

      <div className="flex items-center justify-between gap-2 px-3 py-1.5 border-b border-[var(--border)]/60 flex-wrap shrink-0">
        <div className="flex items-center gap-2 flex-wrap">
          <RhineButton size="compact" onClick={onToggleTree}>
            {treeOpen ? "收起分类树" : "分类树"}
          </RhineButton>
          {filters.selectedGroupId !== null && (
            <button
              type="button"
              onClick={() => onPatch({ selectedGroupId: null, selectedGroupName: "" })}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[2px] border border-[var(--primary)]/60 bg-[var(--primary)]/12 text-[11px] text-[var(--primary)] cursor-pointer hover:bg-[var(--primary)]/20"
              title="点击清除分类筛选"
            >
              <span>分类: {filters.selectedGroupName || `#${filters.selectedGroupId}`}</span>
              <span>×</span>
            </button>
          )}
          <MetaGroupFilter selectedIds={filters.metaGroups} onChange={(metaGroups) => onPatch({ metaGroups })} />

          <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
            <span>净利率</span>
            <select
              value={filters.minNetMarginPct}
              onChange={(e) => onPatch({ minNetMarginPct: Number(e.target.value) })}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 text-[11px] text-[var(--text-primary)]"
            >
              <option value={0}>不限</option>
              <option value={5}>≥5%</option>
              <option value={10}>≥10%</option>
              <option value={15}>≥15%</option>
              <option value={25}>≥25%</option>
            </select>
          </label>

          {filters.strategy !== "instant_flip" && (
            <>
              <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
                <span>清仓</span>
                <select
                  value={filters.maxSellDays}
                  onChange={(e) => onPatch({ maxSellDays: Number(e.target.value) })}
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
                  value={filters.minDailyIsk}
                  onChange={(e) => onPatch({ minDailyIsk: Number(e.target.value) })}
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
                  value={filters.minDailyOrders}
                  onChange={(e) => onPatch({ minDailyOrders: Number(e.target.value) })}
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
            title={`防操纵规则（满足任一即剔除）：\n1. 终点卖一价高于近 7/30 日历史均价 > ${filters.maxPriceDeviationPct}%（防止扫空卖单挂天价钓鱼）\n2. 按终点历史均价计算卖出净利 ≤ 0（现价是临时虚高，回归均价即亏损）\n可在「更多筛选」调整偏离阈值`}
          >
            <input
              type="checkbox"
              checked={filters.filterAnomalies}
              onChange={(e) => onPatch({ filterAnomalies: e.target.checked })}
            />
            <span>过滤操纵单</span>
            <span className="inline-flex items-center justify-center w-3.5 h-3.5 rounded-full border border-[var(--border)] text-[9px] text-[var(--text-secondary)]">
              ?
            </span>
          </label>

          <RhineButton size="compact" onClick={onToggleMore}>
            {moreOpen ? "收起筛选" : `更多筛选${moreActiveCount > 0 ? ` (${moreActiveCount})` : ""}`}
          </RhineButton>
        </div>

        <div className="flex items-center gap-2">
          <span className="text-[11px] text-[var(--text-secondary)] tabular-nums">
            命中 {totalMatched} 项 · {elapsedMs}ms
          </span>
          <RhineSearchField
            value={filters.keyword}
            onChange={(keyword) => onPatch({ keyword })}
            onSubmit={onRefresh}
            placeholder="搜索物品名/type_id"
            className="w-[170px]"
          />
          <RhineButton
            size="compact"
            icon="arrows-clockwise"
            title="刷新列表"
            disabled={loading}
            onClick={onRefresh}
          />
        </div>
      </div>

      {moreOpen && (
        <div className="flex items-center gap-3 px-3 py-1.5 border-b border-[var(--border)]/60 bg-[var(--bg-surface)]/70 flex-wrap shrink-0 text-[11px] text-[var(--text-secondary)]">
          <label className="inline-flex items-center gap-1">
            <span>最低日成交量(件)</span>
            <input
              type="number"
              min={0}
              value={filters.minDstDailyVol}
              onChange={(e) => onPatch({ minDstDailyVol: Math.max(0, Number(e.target.value) || 0) })}
              className="w-20 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <label className="inline-flex items-center gap-1">
            <span>最大积压</span>
            <select
              value={filters.maxBacklogDays}
              onChange={(e) => onPatch({ maxBacklogDays: Number(e.target.value) })}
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
              value={filters.minTripProfit > 0 ? filters.minTripProfit / 1_000_000 : ""}
              placeholder="不限"
              onChange={(e) => onPatch({ minTripProfit: Math.max(0, Number(e.target.value) || 0) * 1_000_000 })}
              className="w-16 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <label className="inline-flex items-center gap-1">
            <span>单件体积≤(m³)</span>
            <input
              type="number"
              min={0}
              value={filters.maxUnitVolume > 0 ? filters.maxUnitVolume : ""}
              placeholder="不限"
              onChange={(e) => onPatch({ maxUnitVolume: Math.max(0, Number(e.target.value) || 0) })}
              className="w-16 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <label className="inline-flex items-center gap-1">
            <span>预算(M)</span>
            <input
              type="number"
              value={Math.round(filters.budgetIsk / 1_000_000)}
              onChange={(e) => onPatch({ budgetIsk: Math.max(10, Number(e.target.value) || 100) * 1_000_000 })}
              className="w-16 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <label className="inline-flex items-center gap-1" title="防止一船资金全压死在单一货品上">
            <span>单品≤(%)</span>
            <input
              type="number"
              min={5}
              max={100}
              value={filters.singleBudgetPct}
              onChange={(e) =>
                onPatch({ singleBudgetPct: Math.max(5, Math.min(100, Number(e.target.value) || 25)) })
              }
              className="w-12 text-center bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <label className="inline-flex items-center gap-1 cursor-pointer" title={i18n.t("onboarding.tips.highsec")}>
            <input
              type="checkbox"
              checked={filters.avoidLowsec}
              onChange={(e) => onPatch({ avoidLowsec: e.target.checked })}
            />
            <span>仅高安</span>
          </label>
          <label className="inline-flex items-center gap-1 cursor-pointer">
            <input
              type="checkbox"
              checked={filters.avoidGank}
              onChange={(e) => onPatch({ avoidGank: e.target.checked })}
            />
            <span>避开高损</span>
          </label>
          <label className="inline-flex items-center gap-1" title="终点卖一价高于历史均价超过该百分比即判定为操纵钓鱼单">
            <span>操纵偏离≤(%)</span>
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
            重置筛选
          </RhineButton>
        </div>
      )}
    </>
  );
};
