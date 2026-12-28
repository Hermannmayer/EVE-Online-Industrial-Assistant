/**
 * 可制造物品浏览器的双层工具栏：主操作层与分组筛选层，含缓存徽章与强制刷新。
 */

import { useTranslation } from "react-i18next";
import { TRADE_HUBS } from "../../../theme/tokens";
import { RhineButton, RhineSearchField } from "../../../components/ui/RhineControls";
import { RhineIcon } from "../../../components/ui/RhineIcon";
import { DEFAULT_LIMIT_OPTIONS } from "./mfgModel";
import type { MfgCategoryOption, MfgFilterOption } from "./types";

export interface MfgToolbarProps {
  embedded?: boolean;
  onPopOut?: () => void;
  loading: boolean;
  onRefresh: () => void;
  onForceRefresh?: () => void;
  dataSource?: "cache" | "live" | null;
  search: string;
  onSearchChange: (value: string) => void;
  onSearchSubmit: (value?: string) => void;
  categories: MfgCategoryOption[];
  category: string;
  onCategoryChange: (value: string) => void;
  stockFilters: MfgFilterOption[];
  stockFilter: string;
  onStockFilterChange: (value: string) => void;
  salesFilters: MfgFilterOption[];
  salesFilter: string;
  onSalesFilterChange: (value: string) => void;
  minMarginText: string;
  onMinMarginTextChange: (value: string) => void;
  limit: number;
  onLimitChange: (value: number) => void;
  hub: string;
  onHubChange: (value: string) => void;
  charNames: string[];
  charName: string;
  onCharNameChange: (value: string) => void;
  tax: number;
  onTaxChange: (value: number) => void;
  priceTypeMat: "tiered" | "sell" | "buy";
  onPriceTypeMatChange: (value: "tiered" | "sell" | "buy") => void;
  onOpenScoreParams: () => void;
  selectedCount: number;
  onBatchAddPlans: () => void;
  totalMatched: number;
  rowCount: number;
  selectedTreeName: string;
  onAskAi: (prompt: string) => void;
  pinned: boolean;
  onToggleTop: () => void;
}

/** 渲染双层结构工具栏：主操作层与次级筛选层。 */
export function MfgToolbar({
  embedded = false,
  onPopOut,
  loading,
  onRefresh,
  onForceRefresh,
  dataSource = null,
  search,
  onSearchChange,
  onSearchSubmit,
  categories,
  category,
  onCategoryChange,
  stockFilters,
  stockFilter,
  onStockFilterChange,
  salesFilters,
  salesFilter,
  onSalesFilterChange,
  minMarginText,
  onMinMarginTextChange,
  limit,
  onLimitChange,
  hub,
  onHubChange,
  charNames,
  charName,
  onCharNameChange,
  tax,
  onTaxChange,
  priceTypeMat,
  onPriceTypeMatChange,
  onOpenScoreParams,
  selectedCount,
  onBatchAddPlans,
  totalMatched,
  rowCount,
  selectedTreeName,
  onAskAi,
}: MfgToolbarProps) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col gap-1 shrink-0 border border-[var(--border)]/60 rounded-[3px] bg-[var(--bg-surface)]/40">
      {/* 主操作层 */}
      <div className="flex items-center gap-2 min-h-9 px-2 py-1 flex-wrap text-[12.5px]">
        {!embedded && (
          <img src="/assets/app.png" alt="" className="w-4 h-4 object-contain shrink-0" draggable={false} />
        )}
        <RhineSearchField
          value={search}
          onChange={onSearchChange}
          onSubmit={() => onSearchSubmit(search)}
          placeholder={t("windows.commerce.mfg.toolbar.searchPlaceholder")}
          className="w-[240px]"
        />

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>{t("windows.commerce.mfg.toolbar.hub")}</span>
          <select
            value={hub}
            onChange={(e) => onHubChange(e.target.value)}
            className="h-7 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[var(--text-primary)]"
          >
            {TRADE_HUBS.map((h) => (
              <option key={h.name} value={h.name}>
                {h.name}
              </option>
            ))}
          </select>
        </label>

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>{t("windows.commerce.mfg.toolbar.character")}</span>
          <select
            value={charName}
            onChange={(e) => onCharNameChange(e.target.value)}
            className="h-7 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[var(--text-primary)]"
          >
            {charNames.map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </select>
        </label>

        <RhineButton variant="primary" size="compact" disabled={loading} onClick={onRefresh}>
          {t("windows.common.recalculate")}
        </RhineButton>

        {onForceRefresh && (
          <button
            type="button"
            disabled={loading}
            onClick={onForceRefresh}
            title={t("windows.commerce.mfg.toolbar.forceRefresh")}
            aria-label={t("windows.commerce.mfg.toolbar.forceRefresh")}
            className="inline-flex items-center justify-center w-7 h-7 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:border-[var(--primary)] disabled:opacity-50 cursor-pointer"
          >
            <RhineIcon name="arrows-clockwise" size={14} />
          </button>
        )}

        <span
          className="inline-flex items-center px-2 h-6 rounded-[3px] border border-[var(--border)]/70 bg-[var(--bg-subtle)] text-[11px] text-[var(--text-secondary)] tabular-nums"
          data-testid="mfg-result-badge"
        >
          {dataSource === "cache"
            ? t("windows.commerce.mfg.toolbar.badgeCache", { count: rowCount })
            : dataSource === "live"
            ? t("windows.commerce.mfg.toolbar.badgeLive", { count: rowCount })
            : t("windows.commerce.mfg.toolbar.badgeLoaded", { count: rowCount })}
        </span>

        <div className="flex-1" />

        <RhineButton size="compact" onClick={onOpenScoreParams}>
          {t("windows.commerce.mfg.toolbar.scoreParams")}
        </RhineButton>
        <RhineButton
          size="compact"
          icon="star"
          onClick={() =>
            onAskAi(
              `请结合可制造物品浏览器当前筛选结果（中心 ${hub}，设施税 ${tax}%，匹配 ${totalMatched} 项，当前展示 ${rowCount} 项${
                selectedTreeName ? `，分类「${selectedTreeName}」` : ""
              }），帮我做组合选品并输出建单提案。`
            )
          }
        >
          {t("windows.commerce.mfg.toolbar.aiProposal")}
        </RhineButton>
        {embedded && onPopOut && (
          <RhineButton
            size="compact"
            onClick={onPopOut}
            title={t("windows.commerce.mfg.toolbar.popOutTitle")}
          >
            {t("windows.commerce.mfg.toolbar.popOut")}
          </RhineButton>
        )}
      </div>

      {/* 次级筛选层 */}
      <div className="flex items-center gap-2 px-2 py-1 flex-wrap text-[11px] bg-[var(--bg-subtle)]/60 border-t border-[var(--border)]/50">
        {/* 分组：定价口径 */}
        <div className="flex items-center gap-1.5">
          <select
            aria-label={t("windows.commerce.mfg.toolbar.priceModeAria")}
            title={t("windows.commerce.mfg.toolbar.priceModeTitle")}
            value={priceTypeMat}
            onChange={(e) => onPriceTypeMatChange(e.target.value as "tiered" | "sell" | "buy")}
            className="h-6 px-1.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
          >
            <option value="tiered">{t("windows.common.priceModeTiered")}</option>
            <option value="sell">{t("windows.commerce.mfg.toolbar.sellBuyout")}</option>
            <option value="buy">{t("windows.common.allBuy")}</option>
          </select>
          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <span>{t("windows.commerce.mfg.toolbar.facilityTax")}</span>
            <input
              type="number"
              min={0}
              max={100}
              step={0.1}
              value={tax}
              onChange={(e) => onTaxChange(Math.max(0, Math.min(100, Number(e.target.value) || 0)))}
              className="w-12 h-6 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 text-[var(--text-primary)] text-right outline-none focus:border-[var(--primary)]"
            />
          </label>
        </div>

        <span className="h-4 w-px bg-[var(--border)]" aria-hidden="true" />

        {/* 分组：筛选阈值 */}
        <div className="flex items-center gap-1.5 flex-wrap">
          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <span>{t("windows.commerce.mfg.toolbar.category")}</span>
            <select
              value={category}
              onChange={(e) => onCategoryChange(e.target.value)}
              className="h-6 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[var(--text-primary)]"
            >
              {categories.map((c) => (
                <option key={c.key} value={c.key}>
                  {c.labelKey ? t(c.labelKey) : c.label}
                </option>
              ))}
            </select>
          </label>

          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <span>{t("windows.commerce.mfg.toolbar.stockStatus")}</span>
            <select
              value={stockFilter}
              onChange={(e) => onStockFilterChange(e.target.value)}
              className="h-6 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[var(--text-primary)]"
            >
              {stockFilters.map((c) => (
                <option key={c.key} value={c.key}>
                  {c.labelKey ? t(c.labelKey) : c.label}
                </option>
              ))}
            </select>
          </label>

          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <span>{t("windows.commerce.mfg.toolbar.dailyVolume")}</span>
            <select
              value={salesFilter}
              onChange={(e) => onSalesFilterChange(e.target.value)}
              className="h-6 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[var(--text-primary)]"
            >
              {salesFilters.map((c) => (
                <option key={c.key} value={c.key}>
                  {c.labelKey ? t(c.labelKey) : c.label}
                </option>
              ))}
            </select>
          </label>

          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <span>{t("windows.commerce.mfg.toolbar.minMargin")}</span>
            <input
              type="text"
              value={minMarginText}
              onChange={(e) => onMinMarginTextChange(e.target.value)}
              placeholder={t("windows.commerce.mfg.toolbar.anyValue")}
              className="w-11 h-6 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
            />
            <span>%</span>
          </label>

          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <span>{t("windows.commerce.mfg.toolbar.limitLabel")}</span>
            <select
              value={limit}
              onChange={(e) => onLimitChange(Number(e.target.value))}
              className="h-6 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[var(--text-primary)]"
            >
              {DEFAULT_LIMIT_OPTIONS.map((opt) => (
                <option key={opt} value={opt}>
                  {opt === 0 ? t("windows.commerce.mfg.toolbar.limitAll") : String(opt)}
                </option>
              ))}
            </select>
          </label>
        </div>

        <span className="h-4 w-px bg-[var(--border)]" aria-hidden="true" />

        {/* 分组：批量动作 */}
        <div className="flex items-center gap-1.5">
          <RhineButton
            size="compact"
            variant={selectedCount > 0 ? "primary" : "default"}
            disabled={selectedCount === 0}
            onClick={onBatchAddPlans}
          >
            {t("windows.commerce.mfg.toolbar.batchAdd", { count: selectedCount })}
          </RhineButton>
        </div>
      </div>
    </div>
  );
}
