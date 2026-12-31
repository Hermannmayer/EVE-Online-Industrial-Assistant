/**
 * 蓝图管理工具栏：导入/刷新/清空操作、双行价源设置与类型/科技等级/市场分类/未使用筛选。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge, RhineButton, RhineSearchField, RhineSelect } from "../../../components/ui/RhineControls";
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
  bpOnlyProfitable: boolean;
  bpOnlyReady: boolean;
  bpSearchInput: string;
  onTypeFilterChange: (value: string) => void;
  onTechFilterChange: (value: string) => void;
  onMarketGroupChange: (value: number | null) => void;
  onOnlyUnusedChange: (value: boolean) => void;
  onOnlyProfitableChange: (value: boolean) => void;
  onOnlyReadyChange: (value: boolean) => void;
  onSearchInputChange: (value: string) => void;
  onPriceSettingsChange: (patch: Partial<PriceSettings>) => void;
  onOpenImport: () => void;
  onOpenEsiImport: () => void;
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
  bpOnlyProfitable,
  bpOnlyReady,
  bpSearchInput,
  onTypeFilterChange,
  onTechFilterChange,
  onMarketGroupChange,
  onOnlyUnusedChange,
  onOnlyProfitableChange,
  onOnlyReadyChange,
  onSearchInputChange,
  onPriceSettingsChange,
  onOpenImport,
  onOpenEsiImport,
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
        <RhineButton onClick={onOpenEsiImport} title={t("storage.blueprintsToolbar.esiSyncTip")}>
          {t("storage.blueprintsToolbar.esiSync")}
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
        <div className="inline-flex items-center gap-1" style={{ fontSize: "var(--fs-base)" }}>
          <span className="text-[var(--text-primary)] whitespace-nowrap">
            {t("storage.blueprintsToolbar.type")}
          </span>
          <RhineSelect
            value={bpTypeFilter}
            onChange={onTypeFilterChange}
            options={BP_TYPE_FILTERS.map((f) => ({
              value: f.value,
              label: t(f.labelKey),
            }))}
            ariaLabel={t("storage.blueprintsToolbar.type")}
            className="min-w-[92px]"
          />
        </div>

        <div className="inline-flex items-center gap-1" style={{ fontSize: "var(--fs-base)" }}>
          <span className="text-[var(--text-primary)] whitespace-nowrap">
            {t("storage.blueprintsToolbar.techLevel")}
          </span>
          <RhineSelect
            value={bpTechFilter}
            onChange={onTechFilterChange}
            options={BP_TECH_FILTERS.map((f) => ({
              value: f.value,
              label: t(f.labelKey),
            }))}
            ariaLabel={t("storage.blueprintsToolbar.techLevel")}
            className="min-w-[92px]"
          />
        </div>

        <div
          className="inline-flex items-center gap-1 flex-1 min-w-[160px] max-w-[260px]"
          style={{ fontSize: "var(--fs-base)" }}
        >
          <span className="text-[var(--text-primary)] whitespace-nowrap">
            {t("storage.blueprintsToolbar.marketGroup")}
          </span>
          <RhineSelect
            value={bpMarketGroupId !== null ? String(bpMarketGroupId) : ""}
            onChange={(val) => onMarketGroupChange(val ? Number(val) : null)}
            options={[
              { value: "", label: t("storage.blueprintType.all") },
              ...categories.map((c) => ({ value: String(c.id), label: c.name })),
            ]}
            ariaLabel={t("storage.blueprintsToolbar.marketGroup")}
            className="flex-1 min-w-0"
          />
        </div>

        <button
          type="button"
          onClick={() => onOnlyProfitableChange(!bpOnlyProfitable)}
          style={{ fontSize: "var(--fs-xs)" }}
          className={`h-7 px-2.5 rounded-full border transition-colors cursor-pointer whitespace-nowrap ${
            bpOnlyProfitable
              ? "border-[var(--accent-green)] bg-[var(--accent-green)]/15 text-[var(--accent-green)] font-semibold"
              : "border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          }`}
        >
          {t("storage.blueprintsToolbar.onlyProfitable")}
        </button>

        <button
          type="button"
          onClick={() => onOnlyReadyChange(!bpOnlyReady)}
          style={{ fontSize: "var(--fs-xs)" }}
          className={`h-7 px-2.5 rounded-full border transition-colors cursor-pointer whitespace-nowrap ${
            bpOnlyReady
              ? "border-[var(--accent-cyan)] bg-[var(--accent-cyan)]/15 text-[var(--accent-cyan)] font-semibold"
              : "border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          }`}
        >
          {t("storage.blueprintsToolbar.onlyReady")}
        </button>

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
