/**
 * 可制造物品浏览器的双层工具栏：主操作层与分组筛选层，含缓存徽章与强制刷新。
 */

import { useTranslation } from "react-i18next";
import { RhineButton, RhineSearchField, RhineSelect } from "../../../components/ui/RhineControls";
import { MarketSourceSelect } from "../../../components/commerce/MarketSourceSelect";
import { RhineIcon } from "../../../components/ui/RhineIcon";
import { DEFAULT_LIMIT_OPTIONS } from "./mfgModel";
import type { MfgCategoryOption, MfgFilterOption } from "./types";

export interface MfgToolbarWindowGroup {
  embedded?: boolean;
  onPopOut?: () => void;
  loading: boolean;
  onRefresh: () => void;
  onForceRefresh?: () => void;
  dataSource?: "cache" | "live" | null;
  pinned: boolean;
  onToggleTop: () => void;
}

export interface MfgToolbarFilterGroup {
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
  hideExposed?: boolean;
  onHideExposedChange?: (value: boolean) => void;
}

export interface MfgToolbarParamsGroup {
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
}

export interface MfgToolbarActionsGroup {
  selectedCount: number;
  onBatchAddPlans: () => void;
  totalMatched: number;
  rowCount: number;
  selectedTreeName: string;
  onAskAi: (prompt: string) => void;
}

export interface MfgToolbarProps {
  windowState: MfgToolbarWindowGroup;
  filters: MfgToolbarFilterGroup;
  params: MfgToolbarParamsGroup;
  actions: MfgToolbarActionsGroup;
}

/** 渲染双层结构工具栏：主操作层与次级筛选层。 */
export function MfgToolbar({
  windowState,
  filters,
  params,
  actions,
}: MfgToolbarProps) {
  const {
    embedded = false,
    onPopOut,
    loading,
    onRefresh,
    onForceRefresh,
    dataSource = null,
  } = windowState;
  const {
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
    hideExposed = false,
    onHideExposedChange,
  } = filters;
  const {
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
  } = params;
  const {
    selectedCount,
    onBatchAddPlans,
    totalMatched,
    rowCount,
    selectedTreeName,
    onAskAi,
  } = actions;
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
          className="w-[180px]"
        />

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)] whitespace-nowrap">
          <span>{t("windows.commerce.mfg.toolbar.hub")}</span>
          <MarketSourceSelect
            size="compact"
            value={hub}
            onChange={(val) => onHubChange(val)}
            valueMode="hub_or_source_id"
            className="min-w-[132px] max-w-[180px]"
          />
        </label>

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>{t("windows.commerce.mfg.toolbar.character")}</span>
          <RhineSelect
            size="compact"
            value={charName}
            onChange={onCharNameChange}
            options={charNames.map((n) => ({ value: n, label: n }))}
            className="min-w-[110px]"
          />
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
              t("windows.commerce.mfgAiPrompt", {
                hub,
                tax,
                totalMatched,
                rowCount,
                treeClause: selectedTreeName
                  ? t("windows.commerce.mfgAiPromptTreeClause", { name: selectedTreeName })
                  : "",
              })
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
          <RhineSelect
            size="compact"
            ariaLabel={t("windows.commerce.mfg.toolbar.priceModeAria")}
            title={t("windows.commerce.mfg.toolbar.priceModeTitle")}
            value={priceTypeMat}
            onChange={(val) => onPriceTypeMatChange(val as "tiered" | "sell" | "buy")}
            options={[
              { value: "tiered", label: t("windows.common.priceModeTiered") },
              { value: "sell", label: t("windows.commerce.mfg.toolbar.sellBuyout") },
              { value: "buy", label: t("windows.common.allBuy") },
            ]}
            className="min-w-[104px]"
          />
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
            <RhineSelect
              size="compact"
              value={category}
              onChange={onCategoryChange}
              options={categories.map((c) => ({
                value: c.key,
                label: c.labelKey ? t(c.labelKey) : (c.label ?? c.key),
              }))}
              className="min-w-[96px]"
            />
          </label>

          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <span>{t("windows.commerce.mfg.toolbar.stockStatus")}</span>
            <RhineSelect
              size="compact"
              value={stockFilter}
              onChange={onStockFilterChange}
              options={stockFilters.map((c) => ({
                value: c.key,
                label: c.labelKey ? t(c.labelKey) : (c.label ?? c.key),
              }))}
              className="min-w-[96px]"
            />
          </label>

          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <span>{t("windows.commerce.mfg.toolbar.dailyVolume")}</span>
            <RhineSelect
              size="compact"
              value={salesFilter}
              onChange={onSalesFilterChange}
              options={salesFilters.map((c) => ({
                value: c.key,
                label: c.labelKey ? t(c.labelKey) : (c.label ?? c.key),
              }))}
              className="min-w-[96px]"
            />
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
            <RhineSelect
              size="compact"
              value={String(limit)}
              onChange={(val) => onLimitChange(Number(val))}
              options={DEFAULT_LIMIT_OPTIONS.map((opt) => ({
                value: String(opt),
                label: opt === 0 ? t("windows.commerce.mfg.toolbar.limitAll") : String(opt),
              }))}
              className="w-[74px]"
            />
          </label>
        </div>

        <span className="h-4 w-px bg-[var(--border)]" aria-hidden="true" />

        {/* 分组：批量动作 */}
        <div className="flex items-center gap-1.5">
          {onHideExposedChange && (
            <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)] cursor-pointer select-none whitespace-nowrap">
              <input
                type="checkbox"
                checked={hideExposed}
                onChange={(e) => onHideExposedChange(e.target.checked)}
                className="accent-[var(--primary)]"
              />
              <span>{t("common.awareness.hideExposed")}</span>
            </label>
          )}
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
