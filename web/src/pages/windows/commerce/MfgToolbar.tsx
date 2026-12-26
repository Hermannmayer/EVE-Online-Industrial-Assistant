/**
 * 可制造物品浏览器的顶部工具栏：搜索、筛选、中心/人物/税率、评分参数、AI 提案与置顶。
 */

import { TRADE_HUBS } from "../../../theme/tokens";
import { RhineButton, RhineSearchField, WindowPinButton } from "../../../components/ui/RhineControls";
import type { MfgCategoryOption, MfgFilterOption } from "./types";

export interface MfgToolbarProps {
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
  totalMatched: number;
  rowCount: number;
  selectedTreeName: string;
  onAskAi: (prompt: string) => void;
  pinned: boolean;
  onToggleTop: () => void;
}

/** 渲染单行自适应折行工具栏与右侧固定置顶复选框。 */
export function MfgToolbar({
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
  totalMatched,
  rowCount,
  selectedTreeName,
  onAskAi,
  pinned,
  onToggleTop,
}: MfgToolbarProps) {
  return (
    <div className="flex items-start gap-2 shrink-0 px-1 py-1">
      <img src="/assets/app.png" alt="" className="w-4 h-4 object-contain shrink-0 mt-1" draggable={false} />
      <RhineButton variant="primary" size="compact" disabled={loading} onClick={onRefresh}>
        刷新计算
      </RhineButton>

      <div className="flex-1 flex items-center gap-2 flex-wrap text-[11px]">
        <RhineSearchField
          value={search}
          onChange={onSearchChange}
          onSubmit={onSearchSubmit}
          placeholder="搜索物品名称 / ID…"
          className="w-[172px]"
        />

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>类别:</span>
          <select
            value={category}
            onChange={(e) => onCategoryChange(e.target.value)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)]"
          >
            {categories.map((c) => (
              <option key={c.key} value={c.key}>
                {c.label}
              </option>
            ))}
          </select>
        </label>

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>库存/状态:</span>
          <select
            value={stockFilter}
            onChange={(e) => onStockFilterChange(e.target.value)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)]"
          >
            {stockFilters.map((c) => (
              <option key={c.key} value={c.key}>
                {c.label}
              </option>
            ))}
          </select>
        </label>

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>日销量:</span>
          <select
            value={salesFilter}
            onChange={(e) => onSalesFilterChange(e.target.value)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)]"
          >
            {salesFilters.map((c) => (
              <option key={c.key} value={c.key}>
                {c.label}
              </option>
            ))}
          </select>
        </label>

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>利润率 ≥</span>
          <input
            type="text"
            value={minMarginText}
            onChange={(e) => onMinMarginTextChange(e.target.value)}
            placeholder="不限"
            className="w-12 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
          />
          <span>%</span>
        </label>

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>中心:</span>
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
          <span>人物:</span>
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
          <span>设施税:</span>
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

        <RhineButton size="compact" onClick={onOpenScoreParams}>
          评分参数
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
          AI 组合选品建单
        </RhineButton>
      </div>

      <select
        aria-label="材料定价口径"
        title="切换材料定价口径（智能分级 / 直接扫货卖单 / 全买单）"
        value={priceTypeMat}
        onChange={(e) => onPriceTypeMatChange(e.target.value as "tiered" | "sell" | "buy")}
        className="h-6 px-1.5 text-[11px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
      >
        <option value="tiered">智能分级</option>
        <option value="sell">卖单(扫货)</option>
        <option value="buy">全买单</option>
      </select>
      <WindowPinButton pinned={pinned} onToggle={onToggleTop} />
    </div>
  );
};
