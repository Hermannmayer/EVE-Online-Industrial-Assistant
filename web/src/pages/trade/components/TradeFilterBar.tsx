/** 市场贸易套利页筛选项行与提示文案。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineInput, RhineSearchField } from "../../../components/ui/RhineControls";
import { LIQUIDITY_OPTIONS } from "../constants";
import type { TopCategory } from "../types";

interface TradeFilterBarProps {
  topCategories: TopCategory[];
  selectedTopCatId: number;
  hideUnprofitable: boolean;
  minLiquidity: number;
  minProfit: string;
  minMargin: string;
  changeDays: number;
  keyword: string;
  hintText: string;
  onTopCatChange: (value: number) => void;
  onHideUnprofitableChange: (checked: boolean) => void;
  onMinLiquidityChange: (value: number) => void;
  onMinProfitChange: (value: string) => void;
  onMinMarginChange: (value: string) => void;
  onChangeDaysChange: (value: string) => void;
  onKeywordChange: (value: string) => void;
  onSearchSubmit: () => void;
}

export const TradeFilterBar: React.FC<TradeFilterBarProps> = ({
  topCategories,
  selectedTopCatId,
  hideUnprofitable,
  minLiquidity,
  minProfit,
  minMargin,
  changeDays,
  keyword,
  hintText,
  onTopCatChange,
  onHideUnprofitableChange,
  onMinLiquidityChange,
  onMinProfitChange,
  onMinMarginChange,
  onChangeDaysChange,
  onKeywordChange,
  onSearchSubmit,
}) => {
  const { t } = useTranslation();

  return (
    <>
      <div className="flex items-center gap-2 px-2 pb-1 shrink-0 flex-wrap text-[12px]">
        <span className="text-[var(--text-primary)]">{t("trade.filter.prefix")}</span>
        <select
          aria-label={t("trade.filter.topCategoryAria")}
          value={selectedTopCatId}
          onChange={(e) => {
            onTopCatChange(Number(e.target.value));
          }}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] w-[150px]"
        >
          {topCategories.map((c) => (
            <option key={c.id} value={c.id}>
              {c.id === 0 ? t("trade.categories.all") : c.name}
            </option>
          ))}
        </select>

        <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={hideUnprofitable}
            onChange={(e) => {
              onHideUnprofitableChange(e.target.checked);
            }}
            className="accent-[var(--primary)]"
          />
          <span>{t("trade.filter.profitableOnly")}</span>
        </label>

        <select
          aria-label={t("trade.filter.liquidityAria")}
          value={minLiquidity}
          onChange={(e) => {
            onMinLiquidityChange(Number(e.target.value));
          }}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] w-[124px]"
        >
          {LIQUIDITY_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {t(o.labelKey)}
            </option>
          ))}
        </select>

        <RhineInput
          label={t("trade.filter.minProfit")}
          type="number"
          value={minProfit}
          onChange={(e) => onMinProfitChange(e.target.value)}
          placeholder={t("trade.filter.any")}
          className="w-20"
        />
        <RhineInput
          label={t("trade.filter.minMarginPct")}
          type="number"
          value={minMargin}
          onChange={(e) => onMinMarginChange(e.target.value)}
          placeholder={t("trade.filter.any")}
          className="w-16"
        />
        <RhineInput
          label={t("trade.filter.changeDays")}
          type="number"
          min={1}
          max={90}
          value={changeDays}
          onChange={(e) => {
            onChangeDaysChange(e.target.value);
          }}
          className="w-14"
        />
        <RhineSearchField
          value={keyword}
          onChange={onKeywordChange}
          onSubmit={onSearchSubmit}
          placeholder={t("trade.filter.searchPlaceholder")}
          className="w-36"
        />
        <span className="text-[11px] text-[var(--text-secondary)]">{t("trade.filter.counterpartyNote")}</span>
      </div>

      {hintText && (
        <div className="px-3 pb-1 text-[11px] text-[var(--text-secondary)] truncate shrink-0">
          {hintText}
        </div>
      )}
    </>
  );
};
