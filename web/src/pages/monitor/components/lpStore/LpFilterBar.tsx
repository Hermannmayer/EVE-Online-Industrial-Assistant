/** LP 商店筛选与参数条的展示组件。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge, RhineButton, RhineInput, RhineSearchField, RhineSelect } from "../../../../components/ui/RhineControls";
import type { LpCorp, LpFaction, LpOfferType, LpPriceBasis } from "../../types/lpStore";
import { DAILY_ISK_PRESETS, OFFER_TYPE_OPTIONS, SORT_OPTIONS } from "./lpOptions";

export interface LpCorpFilterGroup {
  faction: string;
  onFactionChange: (value: string) => void;
  corpId: number;
  onCorpIdChange: (value: number) => void;
  favOnly: boolean;
  onToggleFavOnly: () => void;
  favoriteCorps: string[];
  selectedCorpName: string;
  onToggleFavCorp: (corpName: string) => void;
  onOpenCorpStations?: (corpId: number, corpName: string) => void;
  selectedStationCorpId?: number;
  factions: LpFaction[];
  filteredCorps: LpCorp[];
}

export interface LpSearchFilterGroup {
  offerType: LpOfferType;
  onOfferTypeChange: (value: LpOfferType) => void;
  priceBasis: LpPriceBasis;
  onPriceBasisChange: (value: LpPriceBasis) => void;
  searchInput: string;
  onSearchInputChange: (value: string) => void;
  onSearchQueryChange: (value: string) => void;
  minDailyIsk: number;
  onMinDailyIskChange: (value: number) => void;
  minLiquidity: string;
  onMinLiquidityChange: (value: string) => void;
  sortBy: string;
  onSortByChange: (value: string) => void;
}

export interface LpSkillGroup {
  accountingLevel: number;
  onAccountingLevelChange: (value: number) => void;
  brokerLevel: number;
  onBrokerLevelChange: (value: number) => void;
}

export interface LpFilterBarProps {
  corp: LpCorpFilterGroup;
  filters: LpSearchFilterGroup;
  skills: LpSkillGroup;
  loading: boolean;
  onRefresh: () => void;
}

export const LpFilterBar: React.FC<LpFilterBarProps> = ({
  corp,
  filters,
  skills,
  loading,
  onRefresh,
}) => {
  const {
    faction,
    onFactionChange,
    corpId,
    onCorpIdChange,
    favOnly,
    onToggleFavOnly,
    favoriteCorps,
    selectedCorpName,
    onToggleFavCorp,
    onOpenCorpStations,
    selectedStationCorpId,
    factions,
    filteredCorps,
  } = corp;
  const {
    offerType,
    onOfferTypeChange,
    priceBasis,
    onPriceBasisChange,
    searchInput,
    onSearchInputChange,
    onSearchQueryChange,
    minDailyIsk,
    onMinDailyIskChange,
    minLiquidity,
    onMinLiquidityChange,
    sortBy,
    onSortByChange,
  } = filters;
  const {
    accountingLevel,
    onAccountingLevelChange,
    brokerLevel,
    onBrokerLevelChange,
  } = skills;
  const { t } = useTranslation();
  return (
    <>
      <div
        className="shrink-0 flex items-center flex-wrap gap-2 px-2 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]"
        style={{ fontSize: "var(--fs-sm)" }}
      >
        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>{t("monitor.lp.faction")}</span>
          <RhineSelect
            size="compact"
            value={faction}
            onChange={onFactionChange}
            options={[
              { value: "", label: t("monitor.lp.allFactions") },
              ...factions.map((f) => ({
                value: f.faction,
                label: `${f.faction} (${f.offer_count})`,
              })),
            ]}
            className="min-w-[140px]"
          />
        </label>

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>{t("monitor.lp.corp")}</span>
          <RhineSelect
            size="compact"
            value={String(corpId)}
            onChange={(val) => onCorpIdChange(Number(val) || 0)}
            options={[
              { value: "0", label: t("monitor.lp.allCorps") },
              ...filteredCorps.map((c) => ({
                value: String(c.corp_id),
                label: `${c.corp_name} (${c.offer_count})`,
              })),
            ]}
            className="min-w-[150px] max-w-[200px]"
          />
        </label>

        <RhineButton
          size="compact"
          variant={favOnly ? "primary" : "default"}
          onClick={onToggleFavOnly}
        >
          {favoriteCorps.length > 0
            ? t("monitor.lp.favOnlyCount", { n: favoriteCorps.length })
            : t("monitor.lp.favOnly")}
        </RhineButton>

        {selectedCorpName && (
          <>
            <RhineButton
              size="compact"
              variant={favoriteCorps.includes(selectedCorpName) ? "primary" : "default"}
              onClick={() => onToggleFavCorp(selectedCorpName)}
            >
              {favoriteCorps.includes(selectedCorpName) ? t("monitor.lp.faved") : t("monitor.lp.favCorpButton")}
            </RhineButton>
            {onOpenCorpStations && corpId > 0 && (
              <RhineButton
                size="compact"
                variant={selectedStationCorpId === corpId ? "primary" : "default"}
                onClick={() => onOpenCorpStations(corpId, selectedCorpName)}
              >
                {t("monitor.lp.viewExchangeStations")}
              </RhineButton>
            )}
          </>
        )}

        <span className="h-4 w-[1px] bg-[var(--border)]" />

        <div className="flex items-center gap-1">
          {OFFER_TYPE_OPTIONS.map((opt) => (
            <RhineButton
              key={opt.key}
              size="compact"
              variant={offerType === opt.key ? "primary" : "default"}
              onClick={() => onOfferTypeChange(opt.key)}
            >
              {t(opt.labelKey)}
            </RhineButton>
          ))}
        </div>

        <span className="h-4 w-[1px] bg-[var(--border)]" />

        <div className="flex items-center gap-1">
          <RhineButton
            size="compact"
            variant={priceBasis === "sell" ? "primary" : "default"}
            onClick={() => onPriceBasisChange("sell")}
          >
            {t("monitor.lp.priceBasisSell")}
          </RhineButton>
          <RhineButton
            size="compact"
            variant={priceBasis === "buy" ? "primary" : "default"}
            onClick={() => onPriceBasisChange("buy")}
          >
            {t("monitor.lp.priceBasisBuy")}
          </RhineButton>
        </div>
      </div>

      <div
        className="shrink-0 flex items-center flex-wrap gap-2 px-2 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]"
        style={{ fontSize: "var(--fs-sm)" }}
      >
        <RhineSearchField
          value={searchInput}
          onChange={onSearchInputChange}
          onDebouncedChange={onSearchQueryChange}
          onSubmit={onSearchQueryChange}
          placeholder={t("monitor.lp.searchPlaceholder")}
          className="w-48"
        />

        <div className="flex items-center gap-1">
          <span className="text-[var(--text-secondary)]">{t("monitor.lp.dailyVolume")}</span>
          {DAILY_ISK_PRESETS.map((opt) => (
            <RhineButton
              key={opt.val}
              size="compact"
              variant={minDailyIsk === opt.val ? "primary" : "default"}
              onClick={() => onMinDailyIskChange(opt.val)}
            >
              {t(opt.labelKey)}
            </RhineButton>
          ))}
        </div>

        <RhineInput
          label={t("monitor.lp.minLiquidity")}
          type="number"
          min={0}
          value={minLiquidity}
          onChange={(e) => onMinLiquidityChange(e.target.value)}
          className="w-16 py-0.5 tabular-nums"
        />

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>{t("monitor.lp.sort")}</span>
          <RhineSelect
            size="compact"
            value={sortBy}
            onChange={onSortByChange}
            options={SORT_OPTIONS.map((opt) => ({
              value: opt.key,
              label: t(opt.labelKey),
            }))}
            className="min-w-[120px]"
          />
        </label>

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>{t("monitor.lp.accounting")}</span>
          <RhineSelect
            size="compact"
            value={String(accountingLevel)}
            onChange={(val) => onAccountingLevelChange(Number(val))}
            options={[0, 1, 2, 3, 4, 5].map((lv) => ({ value: String(lv), label: `Lv${lv}` }))}
            className="w-[62px]"
          />
        </label>

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>{t("monitor.lp.broker")}</span>
          <RhineSelect
            size="compact"
            value={String(brokerLevel)}
            onChange={(val) => onBrokerLevelChange(Number(val))}
            options={[0, 1, 2, 3, 4, 5].map((lv) => ({ value: String(lv), label: `Lv${lv}` }))}
            className="w-[62px]"
          />
        </label>

        <div className="ml-auto flex items-center gap-1.5">
          {loading && <RhineBadge tone="cyan">{t("monitor.common.loading")}</RhineBadge>}
          <RhineButton size="compact" onClick={onRefresh}>
            {t("monitor.common.refresh")}
          </RhineButton>
        </div>
      </div>
    </>
  );
};
