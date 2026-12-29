/** PLEX、技能提取器与注入器的持仓成本卡片。 */

import React from "react";
import type { KeyboardEvent } from "react";
import { useTranslation } from "react-i18next";
import { fmtIsk } from "../../../../lib/api";
import { RhineButton, RhineCard, RhineInput } from "../../../../components/ui/RhineControls";
import type { HoldingRow, HoldingsDraft, PlexSpChartMode } from "../../types/plexSp";
import { fmtSignedIsk, fmtSignedPct, valueToneClass } from "./plexSpFormat";

interface PlexSpHoldingsCardProps {
  holdingsRows: HoldingRow[];
  totalPnl: number | null | undefined;
  draft: HoldingsDraft;
  updateDraftField: (field: keyof HoldingsDraft, value: string) => void;
  handleHoldingKeyDown: (e: KeyboardEvent<HTMLInputElement>) => void;
  savingHoldings: boolean;
  commitHoldings: (override?: HoldingsDraft, onlyIfDirty?: boolean) => Promise<void>;
  syncFromAssets: () => Promise<void>;
  chartMode?: PlexSpChartMode;
  onSelectChartMode?: (mode: PlexSpChartMode) => void;
}

export const PlexSpHoldingsCard: React.FC<PlexSpHoldingsCardProps> = ({
  holdingsRows,
  totalPnl,
  draft,
  updateDraftField,
  handleHoldingKeyDown,
  savingHoldings,
  commitHoldings,
  syncFromAssets,
  chartMode,
  onSelectChartMode,
}) => {
  const { t } = useTranslation();
  return (
    <RhineCard
      title={t("monitor.plex.holdingsTitle")}
      className="shrink-0"
      extra={
        <div className="flex items-center gap-2">
          <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            {t("monitor.plex.totalPnlAfterTax")}
            <strong className={`ml-1 tabular-nums ${valueToneClass(totalPnl)}`}>
              {fmtSignedIsk(totalPnl, 0)}
            </strong>
          </span>
          <RhineButton size="compact" disabled={savingHoldings} onClick={() => void commitHoldings()}>
            {t("monitor.plex.saveHoldings")}
          </RhineButton>
          <RhineButton size="compact" variant="primary" disabled={savingHoldings} onClick={() => void syncFromAssets()}>
            {t("monitor.plex.syncHoldingsFromHangar")}
          </RhineButton>
        </div>
      }
    >
      <div className="p-2 grid grid-cols-1 lg:grid-cols-3 gap-2">
        {(
          [
            { key: "plex", mode: "plex" as PlexSpChartMode, title: "PLEX", qtyField: "plexQty", costField: "plexCost", row: holdingsRows[0] },
            { key: "ext", mode: "extractor" as PlexSpChartMode, title: t("monitor.plex.skillExtractor"), qtyField: "extQty", costField: "extCost", row: holdingsRows[1] },
            { key: "inj", mode: "injector" as PlexSpChartMode, title: t("monitor.plex.largeSkillInjector"), qtyField: "injQty", costField: "injCost", row: holdingsRows[2] },
          ] as const
        ).map((item) => {
          const r = item.row;
          const active = chartMode === item.mode;
          return (
            <div
              key={item.key}
              className={`bg-[var(--bg-dark)] border rounded-[2px] p-2 flex flex-col gap-1.5 min-w-0 ${
                active ? "border-[var(--primary)]" : "border-[var(--border)]"
              }`}
            >
              <div className="flex items-center justify-between gap-2" style={{ fontSize: "var(--fs-sm)" }}>
                {onSelectChartMode ? (
                  <button
                    type="button"
                    onClick={() => onSelectChartMode(item.mode)}
                    className={`font-semibold truncate text-left cursor-pointer hover:text-[var(--primary)] ${
                      active ? "text-[var(--primary)]" : "text-[var(--text-bright)]"
                    }`}
                  >
                    {item.title}
                  </button>
                ) : (
                  <span className="text-[var(--text-bright)] font-semibold truncate">{item.title}</span>
                )}
                <span className={`tabular-nums font-semibold shrink-0 ${valueToneClass(r?.pnl_total)}`}>
                  {fmtSignedIsk(r?.pnl_total, 0)} ({fmtSignedPct(r?.pnl_pct, 1)})
                </span>
              </div>
              <div className="flex items-center gap-2 text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
                <span>{t("monitor.plex.holdingsPriceNow", { price: fmtIsk(r?.market_price, 0) })}</span>
                <span>{t("monitor.plex.unitPnlLabel")}{fmtSignedIsk(r?.pnl_unit, 0)}</span>
              </div>
              <div className="flex items-center gap-2">
                <RhineInput
                  label={t("monitor.plex.qtyLabel")}
                  type="number"
                  min={0}
                  value={draft[item.qtyField]}
                  onChange={(e) => updateDraftField(item.qtyField, e.target.value)}
                  onBlur={() => void commitHoldings(undefined, true)}
                  onKeyDown={handleHoldingKeyDown}
                  className="w-20 py-0.5 tabular-nums"
                />
                <RhineInput
                  label={t("monitor.plex.avgPriceLabel")}
                  type="number"
                  min={0}
                  placeholder="ISK"
                  value={draft[item.costField]}
                  onChange={(e) => updateDraftField(item.costField, e.target.value)}
                  onBlur={() => void commitHoldings(undefined, true)}
                  onKeyDown={handleHoldingKeyDown}
                  className="flex-1 min-w-0 w-full py-0.5 tabular-nums"
                />
              </div>
            </div>
          );
        })}
      </div>
    </RhineCard>
  );
};
