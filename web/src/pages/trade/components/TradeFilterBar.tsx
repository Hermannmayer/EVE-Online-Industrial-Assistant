/** 市场贸易套利页筛选项行与提示文案。 */

import React from "react";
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
  return (
    <>
      <div className="flex items-center gap-2 px-2 pb-1 shrink-0 flex-wrap text-[12px]">
        <span className="text-[var(--text-primary)]">筛选项：</span>
        <select
          aria-label="顶级市场品类"
          value={selectedTopCatId}
          onChange={(e) => {
            onTopCatChange(Number(e.target.value));
          }}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] w-[150px]"
        >
          {topCategories.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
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
          <span>只看赚钱的</span>
        </label>

        <select
          aria-label="对手盘挂单量下限"
          value={minLiquidity}
          onChange={(e) => {
            onMinLiquidityChange(Number(e.target.value));
          }}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] w-[124px]"
        >
          {LIQUIDITY_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>

        <RhineInput
          label="最小价差"
          type="number"
          value={minProfit}
          onChange={(e) => onMinProfitChange(e.target.value)}
          placeholder="不限"
          className="w-20"
        />
        <RhineInput
          label="最小毛利%"
          type="number"
          value={minMargin}
          onChange={(e) => onMinMarginChange(e.target.value)}
          placeholder="不限"
          className="w-16"
        />
        <RhineInput
          label="变化天数"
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
          placeholder="搜索物品..."
          className="w-36"
        />
        <span className="text-[11px] text-[var(--text-secondary)]">（对手盘：两侧在所选价位的挂单量）</span>
      </div>

      {hintText && (
        <div className="px-3 pb-1 text-[11px] text-[var(--text-secondary)] truncate shrink-0">
          {hintText}
        </div>
      )}
    </>
  );
};
