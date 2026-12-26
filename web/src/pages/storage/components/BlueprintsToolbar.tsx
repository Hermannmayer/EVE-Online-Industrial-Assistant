/**
 * 蓝图管理工具栏：导入/刷新/清空操作、双行价源设置与类型/科技等级/市场分类/未使用筛选。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge, RhineButton, RhineSearchField } from "../../../components/ui/RhineControls";
import {
  BP_TECH_FILTERS,
  BP_TYPE_FILTERS,
  type BlueprintSummary,
  type MarketCategory,
  type PriceSettings,
} from "../types";
import { PriceSourceRow } from "./PriceSourceRow";

export interface BlueprintsToolbarProps {
  hangarId: number | null;
  bpSummary: BlueprintSummary;
  bpsLoading: boolean;
  categories: MarketCategory[];
  priceSettings: PriceSettings;
  bpTypeFilter: string;
  bpTechFilter: string;
  bpMarketGroupId: number | null;
  bpOnlyUnused: boolean;
  bpSearchInput: string;
  onTypeFilterChange: (value: string) => void;
  onTechFilterChange: (value: string) => void;
  onMarketGroupChange: (value: number | null) => void;
  onOnlyUnusedChange: (value: boolean) => void;
  onSearchInputChange: (value: string) => void;
  onPriceSettingsChange: (patch: Partial<PriceSettings>) => void;
  onOpenImport: () => void;
  onRefresh: () => void;
  onOpenClear: () => void;
  onAutoFill: () => void;
}

export const BlueprintsToolbar: React.FC<BlueprintsToolbarProps> = ({
  hangarId,
  bpSummary,
  bpsLoading,
  categories,
  priceSettings,
  bpTypeFilter,
  bpTechFilter,
  bpMarketGroupId,
  bpOnlyUnused,
  bpSearchInput,
  onTypeFilterChange,
  onTechFilterChange,
  onMarketGroupChange,
  onOnlyUnusedChange,
  onSearchInputChange,
  onPriceSettingsChange,
  onOpenImport,
  onRefresh,
  onOpenClear,
  onAutoFill,
}) => {
  const { t } = useTranslation();

  return (
    <>
      <div className="shrink-0 flex items-center gap-2 flex-wrap">
        <RhineButton variant="primary" onClick={onOpenImport}>
          {t("storage.blueprintsToolbar.import")}
        </RhineButton>
        <RhineButton onClick={onRefresh} disabled={bpsLoading}>
          {bpsLoading
            ? t("storage.blueprintsToolbar.refreshing")
            : t("storage.blueprintsToolbar.refresh")}
        </RhineButton>
        <RhineButton
          variant="danger"
          disabled={hangarId === null || bpSummary.total === 0}
          onClick={onOpenClear}
        >
          {t("storage.blueprintsToolbar.clear")}
        </RhineButton>
        <div className="flex-1" />
        <div className="flex items-center gap-1.5 flex-wrap tabular-nums">
          <RhineBadge tone="neutral">
            {t("storage.blueprintsToolbar.total", { count: bpSummary.total })}
          </RhineBadge>
          <RhineBadge tone="primary">BPO {bpSummary.bpo}</RhineBadge>
          <RhineBadge tone="cyan">BPC {bpSummary.bpc}</RhineBadge>
          <RhineBadge tone={bpSummary.unused > 0 ? "yellow" : "green"}>
            {t("storage.blueprintsToolbar.unused", { count: bpSummary.unused })}
          </RhineBadge>
        </div>
      </div>

      {/* 双行价格来源工具条（共享 settings.json.price_settings） */}
      <div className="shrink-0 flex items-center gap-3 flex-wrap px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
        <PriceSourceRow
          label={t("storage.price.material")}
          hub={priceSettings.mat_hub}
          priceType={priceSettings.mat_price_type}
          mult={priceSettings.mat_mult}
          hubKey="mat_hub"
          typeKey="mat_price_type"
          multKey="mat_mult"
          onChange={(patch) => void onPriceSettingsChange(patch)}
        />
        <div className="w-[1px] h-6 bg-[var(--border)] hidden sm:block" aria-hidden="true" />
        <PriceSourceRow
          label={t("storage.price.product")}
          hub={priceSettings.prod_hub}
          priceType={priceSettings.prod_price_type}
          mult={priceSettings.prod_mult}
          hubKey="prod_hub"
          typeKey="prod_price_type"
          multKey="prod_mult"
          onChange={(patch) => void onPriceSettingsChange(patch)}
        />
      </div>

      {/* 4 筛选器 + 搜索 + 自动填充 T2/T3 */}
      <div className="shrink-0 flex items-center gap-2 flex-wrap">
        <label className="inline-flex items-center gap-1" style={{ fontSize: "var(--fs-base)" }}>
          <span className="text-[var(--text-primary)] whitespace-nowrap">
            {t("storage.blueprintsToolbar.type")}
          </span>
          <select
            value={bpTypeFilter}
            onChange={(e) => onTypeFilterChange(e.target.value)}
            className="h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
          >
            {BP_TYPE_FILTERS.map((f) => (
              <option key={f.value} value={f.value}>
                {t(f.labelKey)}
              </option>
            ))}
          </select>
        </label>

        <label className="inline-flex items-center gap-1" style={{ fontSize: "var(--fs-base)" }}>
          <span className="text-[var(--text-primary)] whitespace-nowrap">
            {t("storage.blueprintsToolbar.techLevel")}
          </span>
          <select
            value={bpTechFilter}
            onChange={(e) => onTechFilterChange(e.target.value)}
            className="h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
          >
            {BP_TECH_FILTERS.map((f) => (
              <option key={f.value} value={f.value}>
                {t(f.labelKey)}
              </option>
            ))}
          </select>
        </label>

        <label
          className="inline-flex items-center gap-1 flex-1 min-w-[160px] max-w-[260px]"
          style={{ fontSize: "var(--fs-base)" }}
        >
          <span className="text-[var(--text-primary)] whitespace-nowrap">
            {t("storage.blueprintsToolbar.marketGroup")}
          </span>
          <select
            value={bpMarketGroupId ?? ""}
            onChange={(e) => onMarketGroupChange(e.target.value ? Number(e.target.value) : null)}
            className="h-7 flex-1 min-w-0 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
          >
            <option value="">{t("storage.blueprintType.all")}</option>
            {categories.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </label>

        <label
          className="inline-flex items-center gap-1.5 cursor-pointer select-none px-1.5"
          style={{ fontSize: "var(--fs-base)" }}
        >
          <input
            type="checkbox"
            checked={bpOnlyUnused}
            onChange={(e) => onOnlyUnusedChange(e.target.checked)}
            className="accent-[var(--primary)]"
          />
          <span className="text-[var(--text-primary)] whitespace-nowrap">
            {t("storage.blueprintsToolbar.onlyUnused")}
          </span>
        </label>

        <RhineSearchField
          value={bpSearchInput}
          onChange={onSearchInputChange}
          placeholder={t("storage.blueprintsToolbar.searchPlaceholder")}
          className="w-52"
        />

        <RhineButton
          onClick={onAutoFill}
          title={t("storage.blueprintsToolbar.autoFillTip")}
        >
          {t("storage.blueprintsToolbar.autoFill")}
        </RhineButton>
      </div>
    </>
  );
};
