/** 估价页底部总计栏：体积/精炼/卖买均价汇总、复制合计、目标机库选择与入库入口。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton } from "../../../components/ui/RhineControls";
import { fmtExact } from "../format";
import type { EstimateTotals, HangarOption } from "../types";

export interface EstimateTotalsBarProps {
  rowsCount: number;
  matchedCount: number;
  selectedCount: number;
  displayTotals: EstimateTotals;
  hangars: HangarOption[];
  targetHangarId: number;
  onTargetHangarChange: (hangarId: number) => void;
  onCopyTotal: (mode: "sell" | "buy") => void;
  onOpenHangarModal: () => void;
}

export function EstimateTotalsBar({
  rowsCount,
  matchedCount,
  selectedCount,
  displayTotals,
  hangars,
  targetHangarId,
  onTargetHangarChange,
  onCopyTotal,
  onOpenHangarModal,
}: EstimateTotalsBarProps) {
  const { t } = useTranslation();
  return (
    <div className="shrink-0 px-3 py-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] flex items-center justify-between gap-4 flex-wrap rhine-frame">
      <div className="flex flex-col gap-0.5 min-w-[140px]">
        <span className="text-[11px] text-[var(--text-secondary)]">
          {t("estimate.totals.volumeBeforeRefine")}
          {selectedCount > 0 && selectedCount < matchedCount
            ? ` · ${t("estimate.totals.selected", { selected: selectedCount, matched: matchedCount })}`
            : ""}
        </span>
        <span className="text-[18px] font-semibold text-[var(--text-primary)] tabular-nums leading-tight">
          {rowsCount > 0 ? `${fmtExact(displayTotals.volume)} m³` : "—"}
        </span>
        {displayTotals.refine > 0 && (
          <span className="text-[11px] text-[var(--text-secondary)] tabular-nums">
            {t("estimate.totals.refineTotal")}
            <b className="text-[var(--primary)]">{fmtExact(displayTotals.refine)}</b>
          </span>
        )}
      </div>

      <div className="grid grid-cols-[auto_auto] gap-x-4 gap-y-0.5 items-baseline tabular-nums">
        <span className="text-[11px] text-[var(--text-secondary)]">{t("estimate.totals.sellTotal")}</span>
        <span className="text-[15px] font-semibold text-[var(--accent-green)] text-right">
          {rowsCount > 0 ? fmtExact(displayTotals.sell) : "—"}
        </span>
        <span className="text-[11px] text-[var(--text-secondary)]">{t("estimate.totals.buyTotal")}</span>
        <span className="text-[15px] font-semibold text-[var(--accent-red)] text-right">
          {rowsCount > 0 ? fmtExact(displayTotals.buy) : "—"}
        </span>
        <span className="text-[11px] text-[var(--text-secondary)]">{t("estimate.totals.avg")}</span>
        <span className="text-[15px] font-semibold text-[var(--text-primary)] text-right">
          {rowsCount > 0 ? fmtExact(displayTotals.avg) : "—"}
        </span>
      </div>

      <div className="grid grid-cols-2 gap-x-3 gap-y-1.5 items-center">
        <RhineButton
          className="w-[128px]"
          disabled={rowsCount === 0}
          onClick={() => onCopyTotal("sell")}
        >
          {t("estimate.totals.copySell")}
        </RhineButton>
        <RhineButton
          className="w-[128px]"
          disabled={rowsCount === 0}
          onClick={() => onCopyTotal("buy")}
        >
          {t("estimate.totals.copyBuy")}
        </RhineButton>

        <div className="w-[128px] flex items-center gap-1 min-w-0">
          <span className="text-[11px] text-[var(--text-secondary)] shrink-0">{t("estimate.totals.hangar")}</span>
          <select
            value={targetHangarId}
            onChange={(e) => onTargetHangarChange(Number(e.target.value))}
            className="flex-1 min-w-0 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-1 text-[12px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
          >
            {hangars.map((h) => (
              <option key={h.id} value={h.id}>
                {h.name}
              </option>
            ))}
          </select>
        </div>
        <RhineButton
          className="w-[128px]"
          variant="primary"
          disabled={selectedCount === 0}
          onClick={onOpenHangarModal}
        >
          {t("estimate.totals.addToHangar")}
        </RhineButton>
      </div>
    </div>
  );
}
