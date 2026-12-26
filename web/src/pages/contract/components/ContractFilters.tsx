/**
 * 合同页筛选栏：价格区间、蓝图筛选、剩余时间、隐藏过期、跳数口径与重置/应用。
 */

import React, { type Dispatch, type SetStateAction } from "react";
import { useTranslation } from "react-i18next";
import { RhineButton, RhineInput } from "../../../components/ui/RhineControls";
import { JUMP_MODE_OPTIONS, type ContractTabKey, type JumpMode } from "../types";

export interface ContractFiltersProps {
  tab: ContractTabKey;
  priceMin: string;
  setPriceMin: Dispatch<SetStateAction<string>>;
  priceMax: string;
  setPriceMax: Dispatch<SetStateAction<string>>;
  blueprintOnly: boolean;
  setBlueprintOnly: Dispatch<SetStateAction<boolean>>;
  minHoursLeft: string;
  setMinHoursLeft: Dispatch<SetStateAction<string>>;
  hideExpired: boolean;
  setHideExpired: Dispatch<SetStateAction<boolean>>;
  jumpMode: JumpMode;
  setJumpMode: Dispatch<SetStateAction<JumpMode>>;
  minSecurity: number;
  setMinSecurity: Dispatch<SetStateAction<number>>;
  loadContracts: (overrides?: { jumpMode?: string; minSecurity?: number }) => Promise<void>;
  resetFilters: () => void;
}

export const ContractFilters: React.FC<ContractFiltersProps> = ({
  tab,
  priceMin,
  setPriceMin,
  priceMax,
  setPriceMax,
  blueprintOnly,
  setBlueprintOnly,
  minHoursLeft,
  setMinHoursLeft,
  hideExpired,
  setHideExpired,
  jumpMode,
  setJumpMode,
  minSecurity,
  setMinSecurity,
  loadContracts,
  resetFilters,
}) => {
  const { t } = useTranslation();

  return (
    <div className="flex items-center gap-2 px-3 py-2 shrink-0 flex-wrap text-[12px]">
      {tab !== "courier" && (
        <>
          <span>{t("contract.filters.price")}</span>
          <RhineInput
            type="number"
            value={priceMin}
            onChange={(e) => setPriceMin(e.target.value)}
            placeholder={t("contract.filters.minIsk")}
            className="w-28"
          />
          <span className="text-[var(--text-secondary)]">~</span>
          <RhineInput
            type="number"
            value={priceMax}
            onChange={(e) => setPriceMax(e.target.value)}
            placeholder={t("contract.filters.maxIsk")}
            className="w-28"
          />
        </>
      )}

      {tab === "item_exchange" && (
        <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={blueprintOnly}
            onChange={(e) => setBlueprintOnly(e.target.checked)}
            className="accent-[var(--primary)]"
          />
          <span>{t("contract.filters.blueprintOnly")}</span>
        </label>
      )}

      <span>{t("contract.filters.minRemaining")}</span>
      <RhineInput
        type="number"
        min={0}
        max={720}
        value={minHoursLeft}
        onChange={(e) => setMinHoursLeft(e.target.value)}
        placeholder="0"
        className="w-16"
      />
      <span className="text-[var(--text-secondary)]">{t("contract.filters.hours")}</span>

      <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
        <input
          type="checkbox"
          checked={hideExpired}
          onChange={(e) => setHideExpired(e.target.checked)}
          className="accent-[var(--primary)]"
        />
        <span>{t("contract.filters.hideExpired")}</span>
      </label>

      {tab === "courier" && (
        <>
          <span>{t("contract.filters.jumpMode")}</span>
          <select
            aria-label={t("contract.filters.jumpMode")}
            value={jumpMode}
            onChange={(e) => {
              const next = e.target.value as JumpMode;
              setJumpMode(next);
              void loadContracts({ jumpMode: next });
            }}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
          >
            {JUMP_MODE_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {t(o.labelKey)}
              </option>
            ))}
          </select>
          {jumpMode === "custom" && (
            <RhineInput
              label={t("contract.filters.minSecurity")}
              type="number"
              step="0.05"
              min={-1}
              max={1}
              value={minSecurity}
              onChange={(e) => {
                const val = Number(e.target.value);
                setMinSecurity(val);
                if (Number.isFinite(val)) void loadContracts({ minSecurity: val });
              }}
              className="w-20"
            />
          )}
        </>
      )}

      <div className="flex-1" />

      <RhineButton size="compact" onClick={resetFilters}>
        {t("contract.filters.reset")}
      </RhineButton>
      <RhineButton variant="primary" size="compact" onClick={() => void loadContracts()}>
        {t("contract.filters.apply")}
      </RhineButton>
    </div>
  );
};
