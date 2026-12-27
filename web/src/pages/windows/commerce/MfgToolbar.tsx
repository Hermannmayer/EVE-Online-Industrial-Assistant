/**
 * 可制造物品浏览器的顶部工具栏：搜索、筛选、中心/人物/税率、评分参数、AI 提案与置顶。
 */

import { useTranslation } from "react-i18next";
import { TRADE_HUBS } from "../../../theme/tokens";
import { RhineButton, RhineSearchField } from "../../../components/ui/RhineControls";
import { DEFAULT_LIMIT_OPTIONS } from "./mfgModel";
import type { MfgCategoryOption, MfgFilterOption } from "./types";

export interface MfgToolbarProps {
  embedded?: boolean;
  onPopOut?: () => void;
  loading: boolean;
  onRefresh: () => void;
  search: string;
  onSearchChange: (value: string) => void;
  onSearchSubmit: () => void;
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

/** 渲染单行自适应折行工具栏与右侧价格口径/独立窗口动作。 */
export function MfgToolbar({
  embedded = false,
  onPopOut,
  loading,
  onRefresh,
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
    <div className="flex items-start gap-2 shrink-0 px-1 py-1">
      {!embedded && (
        <img src="/assets/app.png" alt="" className="w-4 h-4 object-contain shrink-0 mt-1" draggable={false} />
      )}
      <RhineButton variant="primary" size="compact" disabled={loading} onClick={onRefresh}>
        {t("windows.common.recalculate")}
      </RhineButton>

      <div className="flex-1 flex items-center gap-2 flex-wrap text-[11px]">
        <RhineSearchField
          value={search}
          onChange={onSearchChange}
          onSubmit={onSearchSubmit}
          placeholder={t("windows.commerce.mfg.toolbar.searchPlaceholder")}
          className="w-[172px]"
        />

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>{t("windows.commerce.mfg.toolbar.category")}</span>
          <select
            value={category}
            onChange={(e) => onCategoryChange(e.target.value)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)]"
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
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)]"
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
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)]"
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
            className="w-12 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
          />
          <span>%</span>
        </label>

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>{t("windows.commerce.mfg.toolbar.hub")}</span>
          <select
            value={hub}
            onChange={(e) => onHubChange(e.target.value)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)]"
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
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)]"
          >
            {charNames.map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </select>
        </label>

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>{t("windows.commerce.mfg.toolbar.facilityTax")}</span>
          <input
            type="number"
            min={0}
            max={100}
            step={0.1}
            value={tax}
            onChange={(e) => onTaxChange(Math.max(0, Math.min(100, Number(e.target.value) || 0)))}
            className="w-14 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 text-[var(--text-primary)] text-right outline-none focus:border-[var(--primary)]"
          />
        </label>

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>{t("windows.commerce.mfg.toolbar.limitLabel")}</span>
          <select
            value={limit}
            onChange={(e) => onLimitChange(Number(e.target.value))}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)]"
          >
            {DEFAULT_LIMIT_OPTIONS.map((opt) => (
              <option key={opt} value={opt}>
                {opt === 0 ? t("windows.commerce.mfg.toolbar.limitAll") : String(opt)}
              </option>
            ))}
          </select>
        </label>

        <RhineButton
          size="compact"
          variant={selectedCount > 0 ? "primary" : "default"}
          disabled={selectedCount === 0}
          onClick={onBatchAddPlans}
        >
          {t("windows.commerce.mfg.toolbar.batchAdd", { count: selectedCount })}
        </RhineButton>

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
      </div>

      <div className="flex items-center gap-1.5 shrink-0">
        <select
          aria-label={t("windows.commerce.mfg.toolbar.priceModeAria")}
          title={t("windows.commerce.mfg.toolbar.priceModeTitle")}
          value={priceTypeMat}
          onChange={(e) => onPriceTypeMatChange(e.target.value as "tiered" | "sell" | "buy")}
          className="h-6 px-1.5 text-[11px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
        >
          <option value="tiered">{t("windows.common.priceModeTiered")}</option>
          <option value="sell">{t("windows.commerce.mfg.toolbar.sellBuyout")}</option>
          <option value="buy">{t("windows.common.allBuy")}</option>
        </select>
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
    </div>
  );
};
