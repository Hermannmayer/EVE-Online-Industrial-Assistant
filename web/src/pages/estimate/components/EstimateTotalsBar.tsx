/** 估价页底部总计栏：体积/精炼差价/卖买均价汇总、复制合计/Multibuy、目标机库入库与转工业排产。 */

import React, { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge, RhineButton, RhineSelect } from "../../../components/ui/RhineControls";
import { fmtExact, fmtShortIsk } from "../format";
import type { EstimateTotals, HangarOption } from "../types";

export interface EstimateTotalsBarProps {
  rowsCount: number;
  matchedCount: number;
  selectedCount: number;
  displayTotals: EstimateTotals;
  refineComparableSell: number;
  sourceFormat?: string;
  fitMultiplier?: number;
  hangars: HangarOption[];
  targetHangarId: number;
  sendingToPlan: boolean;
  onTargetHangarChange: (hangarId: number) => void;
  onCopyTotal: (mode: "sell" | "buy") => void;
  onCopyMultibuy: () => void;
  onSendToPlan: () => Promise<void>;
  onOpenHangarModal: () => void;
}

export function EstimateTotalsBar({
  rowsCount,
  matchedCount,
  selectedCount,
  displayTotals,
  refineComparableSell,
  sourceFormat = "",
  fitMultiplier = 1,
  hangars,
  targetHangarId,
  sendingToPlan,
  onTargetHangarChange,
  onCopyTotal,
  onCopyMultibuy,
  onSendToPlan,
  onOpenHangarModal,
}: EstimateTotalsBarProps) {
  const { t } = useTranslation();

  const hangarOptions = useMemo(
    () => hangars.map((h) => ({ value: String(h.id), label: h.name })),
    [hangars]
  );

  const refineDelta = displayTotals.refine > 0 ? displayTotals.refine - refineComparableSell : 0;
  const mult = sourceFormat.toLowerCase() === "eft" && fitMultiplier > 1 ? Math.round(fitMultiplier) : 1;

  return (
    <div className="shrink-0 px-3 py-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] flex items-center justify-between gap-4 flex-wrap rhine-frame">
      <div className="flex flex-col gap-0.5 min-w-[160px]">
        <span className="text-[11px] text-[var(--text-secondary)]">
          {t("estimate.totals.volumeBeforeRefine")}
          {mult > 1 ? ` · ${t("estimate.doctrine.totalWithMult", { mult })}` : ""}
          {selectedCount > 0 && selectedCount < matchedCount
            ? ` · ${t("estimate.totals.selected", { selected: selectedCount, matched: matchedCount })}`
            : ""}
        </span>
        <span className="text-[18px] font-semibold text-[var(--text-primary)] tabular-nums leading-tight">
          {rowsCount > 0 ? `${fmtExact(displayTotals.volume * mult)} m³` : "—"}
        </span>
        {rowsCount > 0 && mult > 1 && (
          <span className="text-[10px] text-[var(--text-secondary)] tabular-nums">
            {t("estimate.doctrine.singleSetRef", { value: `${fmtExact(displayTotals.volume)} m³` })}
          </span>
        )}
        {displayTotals.refine > 0 && (
          <div className="flex items-center gap-1.5 flex-wrap text-[11px] text-[var(--text-secondary)] tabular-nums">
            <span>
              {t("estimate.totals.refineTotal")}
              <b className="text-[var(--primary)]">{fmtExact(displayTotals.refine)}</b>
            </span>
            {refineComparableSell > 0 && (
              <RhineBadge tone={refineDelta > 0 ? "green" : "cyan"}>
                {refineDelta > 0
                  ? t("estimate.totals.refineBetter", { value: fmtShortIsk(refineDelta) })
                  : t("estimate.totals.directSellBetter")}
              </RhineBadge>
            )}
          </div>
        )}
      </div>

      <div className="grid grid-cols-[auto_auto] gap-x-4 gap-y-0.5 items-baseline tabular-nums">
        <span className="text-[11px] text-[var(--text-secondary)]">{t("estimate.totals.sellTotal")}</span>
        <span className="text-[15px] font-semibold text-[var(--accent-green)] text-right">
          {rowsCount > 0 ? fmtExact(displayTotals.sell * mult) : "—"}
          {rowsCount > 0 && mult > 1 && (
            <span className="ml-1.5 text-[10px] font-normal text-[var(--text-secondary)]">
              ({t("estimate.doctrine.singleSetRef", { value: fmtShortIsk(displayTotals.sell) })})
            </span>
          )}
        </span>
        <span className="text-[11px] text-[var(--text-secondary)]">{t("estimate.totals.buyTotal")}</span>
        <span className="text-[15px] font-semibold text-[var(--accent-red)] text-right">
          {rowsCount > 0 ? fmtExact(displayTotals.buy * mult) : "—"}
          {rowsCount > 0 && mult > 1 && (
            <span className="ml-1.5 text-[10px] font-normal text-[var(--text-secondary)]">
              ({t("estimate.doctrine.singleSetRef", { value: fmtShortIsk(displayTotals.buy) })})
            </span>
          )}
        </span>
        <span className="text-[11px] text-[var(--text-secondary)]">{t("estimate.totals.avg")}</span>
        <span className="text-[15px] font-semibold text-[var(--text-primary)] text-right">
          {rowsCount > 0 ? fmtExact(displayTotals.avg * mult) : "—"}
        </span>
      </div>

      <div className="grid grid-cols-3 gap-x-2 gap-y-1.5 items-center">
        <RhineButton
          className="min-w-[116px] whitespace-nowrap"
          disabled={rowsCount === 0}
          onClick={() => onCopyTotal("sell")}
        >
          {t("estimate.totals.copySell")}
        </RhineButton>
        <RhineButton
          className="min-w-[116px] whitespace-nowrap"
          disabled={rowsCount === 0}
          onClick={() => onCopyTotal("buy")}
        >
          {t("estimate.totals.copyBuy")}
        </RhineButton>
        <RhineButton
          className="min-w-[120px] whitespace-nowrap"
          disabled={matchedCount === 0}
          onClick={onCopyMultibuy}
        >
          {t("common.ai.multibuy.copyTitle")}
        </RhineButton>

        <div className="min-w-[116px] flex items-center gap-1 min-w-0">
          <span className="text-[11px] text-[var(--text-secondary)] shrink-0">{t("estimate.totals.hangar")}</span>
          <RhineSelect
            size="compact"
            ariaLabel={t("estimate.totals.hangar")}
            value={String(targetHangarId)}
            onChange={(val) => onTargetHangarChange(Number(val))}
            options={hangarOptions}
            className="flex-1 min-w-0"
          />
        </div>
        <RhineButton
          className="min-w-[116px] whitespace-nowrap"
          variant="primary"
          disabled={selectedCount === 0}
          onClick={onOpenHangarModal}
        >
          {t("estimate.totals.addToHangar")}
        </RhineButton>
        <RhineButton
          className="min-w-[120px] whitespace-nowrap"
          variant="soft"
          disabled={sendingToPlan || selectedCount === 0}
          onClick={() => void onSendToPlan()}
        >
          {sendingToPlan ? t("estimate.totals.sendingToPlan") : t("estimate.totals.sendToPlan")}
        </RhineButton>
      </div>
    </div>
  );
}
