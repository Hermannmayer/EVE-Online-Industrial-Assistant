/** LP 商店筛选与参数条的展示组件。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge, RhineButton, RhineInput, RhineSearchField } from "../../../../components/ui/RhineControls";
import type { LpCorp, LpFaction, LpOfferType, LpPriceBasis } from "../../types/lpStore";
import { DAILY_ISK_PRESETS, OFFER_TYPE_OPTIONS, SORT_OPTIONS } from "./lpOptions";

export interface LpFilterBarProps {
  faction: string;
  onFactionChange: (value: string) => void;
  corpId: number;
  onCorpIdChange: (value: number) => void;
  favOnly: boolean;
  onToggleFavOnly: () => void;
  favoriteCorps: string[];
  selectedCorpName: string;
  onToggleFavCorp: (corpName: string) => void;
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
  accountingLevel: number;
  onAccountingLevelChange: (value: number) => void;
  brokerLevel: number;
  onBrokerLevelChange: (value: number) => void;
  loading: boolean;
  onRefresh: () => void;
  factions: LpFaction[];
  filteredCorps: LpCorp[];
}

export const LpFilterBar: React.FC<LpFilterBarProps> = ({
  faction,
  onFactionChange,
  corpId,
  onCorpIdChange,
  favOnly,
  onToggleFavOnly,
  favoriteCorps,
  selectedCorpName,
  onToggleFavCorp,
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
  accountingLevel,
  onAccountingLevelChange,
  brokerLevel,
  onBrokerLevelChange,
  loading,
  onRefresh,
  factions,
  filteredCorps,
}) => {
  const { t } = useTranslation();
  return (
    <>
      <div
        className="shrink-0 flex items-center flex-wrap gap-2 px-2 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]"
        style={{ fontSize: "var(--fs-sm)" }}
      >
        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>{t("monitor.lp.faction")}</span>
          <select
            value={faction}
            onChange={(e) => onFactionChange(e.target.value)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)] outline-none"
          >
            <option value="">{t("monitor.lp.allFactions")}</option>
            {factions.map((f) => (
              <option key={f.faction} value={f.faction}>
                {f.faction} ({f.offer_count})
              </option>
            ))}
          </select>
        </label>

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>{t("monitor.lp.corp")}</span>
          <select
            value={corpId}
            onChange={(e) => onCorpIdChange(Number(e.target.value) || 0)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)] outline-none max-w-[200px]"
          >
            <option value={0}>{t("monitor.lp.allCorps")}</option>
            {filteredCorps.map((c) => (
              <option key={c.corp_id} value={c.corp_id}>
                {c.corp_name} ({c.offer_count})
              </option>
            ))}
          </select>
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
          <RhineButton
            size="compact"
            variant={favoriteCorps.includes(selectedCorpName) ? "primary" : "default"}
            onClick={() => onToggleFavCorp(selectedCorpName)}
          >
            {favoriteCorps.includes(selectedCorpName) ? t("monitor.lp.faved") : t("monitor.lp.favCorpButton")}
          </RhineButton>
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
          <select
            value={sortBy}
            onChange={(e) => onSortByChange(e.target.value)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)] outline-none"
          >
            {SORT_OPTIONS.map((opt) => (
              <option key={opt.key} value={opt.key}>
                {t(opt.labelKey)}
              </option>
            ))}
          </select>
        </label>

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>{t("monitor.lp.accounting")}</span>
          <select
            value={accountingLevel}
            onChange={(e) => onAccountingLevelChange(Number(e.target.value))}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 text-[var(--text-primary)] outline-none"
          >
            {[0, 1, 2, 3, 4, 5].map((lv) => (
              <option key={lv} value={lv}>
                Lv{lv}
              </option>
            ))}
          </select>
        </label>

        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
          <span>{t("monitor.lp.broker")}</span>
          <select
            value={brokerLevel}
            onChange={(e) => onBrokerLevelChange(Number(e.target.value))}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 text-[var(--text-primary)] outline-none"
          >
            {[0, 1, 2, 3, 4, 5].map((lv) => (
              <option key={lv} value={lv}>
                Lv{lv}
              </option>
            ))}
          </select>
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
