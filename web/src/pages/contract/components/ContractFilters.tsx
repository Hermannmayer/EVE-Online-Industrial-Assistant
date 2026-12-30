/**
 * 合同套利筛选栏：快捷预设 + 盈利/构成/蓝图细分 + 两级分类 + 科技等级多选 + 折叠更多筛选。
 */

import React, { useMemo, useState, type Dispatch, type SetStateAction } from "react";
import { useTranslation } from "react-i18next";
import { RhineButton, RhineInput, RhineSelect } from "../../../components/ui/RhineControls";
import {
  PRESET_FILTERS,
  type BlueprintMode,
  type CategoryNode,
  type CompositionMode,
  type PresetFilterDef,
  type ProfitMode,
  type TechLevelOption,
} from "../types";

export interface ContractFilterCatalogGroup {
  categories: CategoryNode[];
  techLevelOptions: TechLevelOption[];
  activePreset: PresetFilterDef["id"] | null;
  applyPreset: (presetId: PresetFilterDef["id"]) => void;
  setActivePreset: Dispatch<SetStateAction<PresetFilterDef["id"] | null>>;
}

export interface ContractFilterCategoryGroup {
  profitMode: ProfitMode;
  setProfitMode: Dispatch<SetStateAction<ProfitMode>>;
  composition: CompositionMode;
  setComposition: Dispatch<SetStateAction<CompositionMode>>;
  bpMode: BlueprintMode;
  setBpMode: Dispatch<SetStateAction<BlueprintMode>>;
  categoryId: number | null;
  setCategoryId: Dispatch<SetStateAction<number | null>>;
  subCategoryId: number | null;
  setSubCategoryId: Dispatch<SetStateAction<number | null>>;
  techLevels: string[];
  toggleTechLevel: (level: string) => void;
}

export interface ContractFilterThresholdGroup {
  filterScam: boolean;
  setFilterScam: Dispatch<SetStateAction<boolean>>;
  minProfit: string;
  setMinProfit: Dispatch<SetStateAction<string>>;
  minRoiPct: string;
  setMinRoiPct: Dispatch<SetStateAction<string>>;
  minDailyIsk: string;
  setMinDailyIsk: Dispatch<SetStateAction<string>>;
  maxDeviationPct: string;
  setMaxDeviationPct: Dispatch<SetStateAction<string>>;
  priceMin: string;
  setPriceMin: Dispatch<SetStateAction<string>>;
  priceMax: string;
  setPriceMax: Dispatch<SetStateAction<string>>;
  minHoursLeft: string;
  setMinHoursLeft: Dispatch<SetStateAction<string>>;
  hideExpired: boolean;
  setHideExpired: Dispatch<SetStateAction<boolean>>;
  issuer: string;
  setIssuer: Dispatch<SetStateAction<string>>;
}

export interface ContractFiltersProps {
  catalog: ContractFilterCatalogGroup;
  category: ContractFilterCategoryGroup;
  thresholds: ContractFilterThresholdGroup;
  loadContracts: () => Promise<void>;
  resetFilters: () => void;
}

const COMPOSITION_MODES: { value: CompositionMode; label: string }[] = [
  { value: "all", label: "全部" },
  { value: "items_only", label: "仅物品" },
  { value: "blueprints_only", label: "仅蓝图" },
  { value: "mixed", label: "混杂" },
];

const BP_MODES: { value: BlueprintMode; label: string }[] = [
  { value: "all", label: "全部" },
  { value: "bpo", label: "仅 BPO" },
  { value: "bpc", label: "仅 BPC" },
];

export const ContractFilters: React.FC<ContractFiltersProps> = ({
  catalog,
  category,
  thresholds,
  loadContracts,
  resetFilters,
}) => {
  const {
    categories,
    techLevelOptions,
    activePreset,
    applyPreset,
    setActivePreset,
  } = catalog;
  const {
    profitMode,
    setProfitMode,
    composition,
    setComposition,
    bpMode,
    setBpMode,
    categoryId,
    setCategoryId,
    subCategoryId,
    setSubCategoryId,
    techLevels,
    toggleTechLevel,
  } = category;
  const {
    filterScam,
    setFilterScam,
    minProfit,
    setMinProfit,
    minRoiPct,
    setMinRoiPct,
    minDailyIsk,
    setMinDailyIsk,
    maxDeviationPct,
    setMaxDeviationPct,
    priceMin,
    setPriceMin,
    priceMax,
    setPriceMax,
    minHoursLeft,
    setMinHoursLeft,
    hideExpired,
    setHideExpired,
    issuer,
    setIssuer,
  } = thresholds;
  const { t } = useTranslation();
  const [moreOpen, setMoreOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);

  const subCategories = useMemo(() => {
    if (!categoryId) return [];
    const node = categories.find((c) => c.id === categoryId);
    return node?.children ?? [];
  }, [categories, categoryId]);

  const techSet = useMemo(() => new Set(techLevels), [techLevels]);

  return (
    <div className="px-3 py-1.5 shrink-0 flex flex-col gap-1.5 text-[11px]">
      <div className="flex items-center gap-2 flex-wrap">
        <div className="inline-flex items-center gap-1">
          {PRESET_FILTERS.map((preset) => {
            const active = activePreset === preset.id;
            return (
              <button
                key={preset.id}
                type="button"
                title={preset.description}
                onClick={() => applyPreset(preset.id)}
                className={`px-2.5 h-[24px] rounded-[var(--radius-control)] text-[11px] font-medium border cursor-pointer transition-colors whitespace-nowrap ${
                  active
                    ? "bg-[var(--primary)]/15 border-[var(--primary)]/50 text-[var(--primary)] font-semibold"
                    : "bg-[var(--bg-surface)] border-[var(--border)] text-[var(--text-primary)] hover:border-[var(--border-strong)]"
                }`}
              >
                {preset.label}
              </button>
            );
          })}
        </div>

        <span className="w-[1px] h-4 bg-[var(--border)]/80" />

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>盈利</span>
          <RhineSelect
            size="compact"
            ariaLabel="盈利模式"
            value={profitMode}
            onChange={(val) => {
              setActivePreset(null);
              setProfitMode(val as ProfitMode);
            }}
            options={[
              { value: "all", label: "不限" },
              { value: "any", label: "任意盈利" },
              { value: "instant", label: "仅即卖盈利" },
              { value: "retail", label: "仅挂卖盈利" },
              { value: "mfg", label: "仅制造盈利" },
            ]}
            className="min-w-[88px]"
          />
        </label>

        <div className="inline-flex items-center bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] p-0.5">
          {COMPOSITION_MODES.map((m) => (
            <button
              key={m.value}
              type="button"
              onClick={() => {
                setActivePreset(null);
                setComposition(m.value);
                if (m.value === "items_only") setBpMode("all");
              }}
              className={`px-2 min-h-[22px] text-[11px] rounded-[var(--radius-control)] cursor-pointer border transition-colors ${
                composition === m.value
                  ? "bg-[var(--primary)]/15 border-[var(--primary)]/45 text-[var(--primary)] font-semibold"
                  : "border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              }`}
            >
              {m.label}
            </button>
          ))}
        </div>

        {composition !== "items_only" && (
          <div className="inline-flex items-center bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] p-0.5">
            {BP_MODES.map((m) => (
              <button
                key={m.value}
                type="button"
                onClick={() => {
                  setActivePreset(null);
                  setBpMode(m.value);
                }}
                className={`px-2 min-h-[22px] text-[11px] rounded-[var(--radius-control)] cursor-pointer border transition-colors ${
                  bpMode === m.value
                    ? "bg-[var(--primary)]/15 border-[var(--primary)]/45 text-[var(--primary)] font-semibold"
                    : "border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                {m.label}
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="flex items-center gap-2 flex-wrap">
        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>分类</span>
          <RhineSelect
            size="compact"
            ariaLabel="一级分类"
            value={categoryId !== null ? String(categoryId) : ""}
            onChange={(val) => {
              setCategoryId(val ? Number(val) : null);
              setSubCategoryId(null);
            }}
            options={[
              { value: "", label: "全部大类" },
              ...categories.map((cat) => ({ value: String(cat.id), label: cat.name })),
            ]}
            className="min-w-[92px] max-w-[120px]"
          />
        </label>

        <RhineSelect
          size="compact"
          ariaLabel="二级子类"
          value={subCategoryId !== null ? String(subCategoryId) : ""}
          disabled={!categoryId || subCategories.length === 0}
          onChange={(val) => setSubCategoryId(val ? Number(val) : null)}
          options={[
            { value: "", label: "全部子类" },
            ...subCategories.map((sub) => ({ value: String(sub.id), label: sub.name })),
          ]}
          className="min-w-[92px] max-w-[130px]"
        />

        <div className="inline-flex items-center gap-1 flex-wrap">
          {techLevelOptions.map((opt) => {
            const active = techSet.has(opt.value);
            return (
              <button
                key={opt.value}
                type="button"
                onClick={() => toggleTechLevel(opt.value)}
                className={`px-1.5 h-[22px] rounded-[2px] text-[10px] border cursor-pointer transition-colors ${
                  active
                    ? "bg-[var(--primary)]/20 border-[var(--primary)] text-[var(--primary)] font-semibold"
                    : "bg-[var(--bg-surface)] border-[var(--border)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                {opt.label}
              </button>
            );
          })}
        </div>

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>最低净利</span>
          <RhineSelect
            size="compact"
            ariaLabel="最低净利"
            value={minProfit}
            onChange={setMinProfit}
            options={[
              { value: "", label: "不限" },
              { value: "10000000", label: "≥ 10M" },
              { value: "50000000", label: "≥ 50M" },
              { value: "200000000", label: "≥ 200M" },
            ]}
            className="min-w-[78px]"
          />
        </label>

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>利润率</span>
          <RhineSelect
            size="compact"
            ariaLabel="最低利润率"
            value={minRoiPct}
            onChange={setMinRoiPct}
            options={[
              { value: "", label: "不限" },
              { value: "5", label: "≥ 5%" },
              { value: "15", label: "≥ 15%" },
              { value: "30", label: "≥ 30%" },
            ]}
            className="min-w-[72px]"
          />
        </label>

        <label className="inline-flex items-center gap-1 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={filterScam}
            onChange={(e) => setFilterScam(e.target.checked)}
            className="accent-[var(--primary)]"
          />
          <span>过滤操纵/骗局</span>
        </label>

        <div className="relative">
          <button
            type="button"
            title="防骗与防操纵规则说明"
            onClick={() => setHelpOpen((v) => !v)}
            className="w-[18px] h-[18px] rounded-full border border-[var(--border)] text-[11px] leading-none flex items-center justify-center text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            ?
          </button>
          {helpOpen && (
            <div className="absolute left-0 top-full mt-1 z-50 w-[300px] p-2.5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-elevated)] shadow-2xl text-[11px] leading-relaxed text-[var(--text-secondary)]">
              <div className="font-semibold text-[var(--text-primary)] mb-1">合同防骗与防操纵规则</div>
              <ul className="list-disc pl-4 space-y-0.5">
                <li><b>买方需交付物</b>：强制将 <code>is_included=0</code> 物品估值计入总成本，拦截假 0 ISK 交换骗局。</li>
                <li><b>低流动性操纵</b>：占比 ≥25% 的单品若日成交额低于阈值、卖价高于 30 天均价偏离阈值或卖/买比 &gt;2.5×，自动标红并过滤。</li>
                <li><b>深渊突触装备</b>：属性随机无法按市场均价估值，自动标注需人工估价。</li>
              </ul>
            </div>
          )}
        </div>

        <RhineButton size="compact" onClick={() => setMoreOpen((v) => !v)}>
          {moreOpen ? "收起筛选" : "更多筛选"}
        </RhineButton>

        <div className="flex-1" />

        <RhineButton size="compact" onClick={resetFilters}>
          {t("contract.filters.reset")}
        </RhineButton>
        <RhineButton variant="primary" size="compact" onClick={() => void loadContracts()}>
          {t("contract.filters.apply")}
        </RhineButton>
      </div>

      {moreOpen && (
        <div className="flex items-center gap-2.5 flex-wrap px-2 py-1.5 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)]/70 text-[11px]">
          <span className="text-[var(--text-secondary)]">{t("contract.filters.price")}</span>
          <RhineInput
            type="number"
            value={priceMin}
            onChange={(e) => setPriceMin(e.target.value)}
            placeholder={t("contract.filters.minIsk")}
            className="w-24"
          />
          <span className="text-[var(--text-secondary)]">~</span>
          <RhineInput
            type="number"
            value={priceMax}
            onChange={(e) => setPriceMax(e.target.value)}
            placeholder={t("contract.filters.maxIsk")}
            className="w-24"
          />

          <span className="text-[var(--text-secondary)]">{t("contract.filters.minRemaining")}</span>
          <RhineInput
            type="number"
            min={0}
            max={720}
            value={minHoursLeft}
            onChange={(e) => setMinHoursLeft(e.target.value)}
            placeholder="0"
            className="w-14"
          />
          <span className="text-[var(--text-secondary)]">{t("contract.filters.hours")}</span>

          <span className="text-[var(--text-secondary)]">最低日成交额</span>
          <RhineInput
            type="number"
            value={minDailyIsk}
            onChange={(e) => setMinDailyIsk(e.target.value)}
            className="w-24"
          />

          <span className="text-[var(--text-secondary)]">偏离阈值(%)</span>
          <RhineInput
            type="number"
            value={maxDeviationPct}
            onChange={(e) => setMaxDeviationPct(e.target.value)}
            className="w-14"
          />

          <span className="text-[var(--text-secondary)]">{t("contract.toolbar.issuer")}</span>
          <RhineInput
            value={issuer}
            onChange={(e) => setIssuer(e.target.value)}
            placeholder={t("contract.toolbar.issuerPlaceholder")}
            className="w-28"
          />

          <label className="inline-flex items-center gap-1 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={hideExpired}
              onChange={(e) => setHideExpired(e.target.checked)}
              className="accent-[var(--primary)]"
            />
            <span>{t("contract.filters.hideExpired")}</span>
          </label>
        </div>
      )}
    </div>
  );
};
