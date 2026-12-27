/** 估价页的入库确认弹窗：选择目标机库、记账单价基准并展示预计入库估值。 */

import React, { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { RhineButton, RhineSelect } from "../../../components/ui/RhineControls";
import { RhineDialog } from "../../../components/ui/RhineDialog";
import { fmtExact } from "../format";
import type { EstimateTotals, HangarOption, PriceBasis } from "../types";

export interface EstimateHangarDialogProps {
  open: boolean;
  selectedCount: number;
  rowsCount: number;
  hangars: HangarOption[];
  targetHangarId: number;
  priceBasis: PriceBasis;
  selectedTotals: EstimateTotals;
  addingToHangar: boolean;
  onOpenChange: (open: boolean) => void;
  onTargetHangarChange: (hangarId: number) => void;
  onPriceBasisChange: (basis: PriceBasis) => void;
  onConfirm: () => Promise<void>;
}

export function EstimateHangarDialog({
  open,
  selectedCount,
  rowsCount,
  hangars,
  targetHangarId,
  priceBasis,
  selectedTotals,
  addingToHangar,
  onOpenChange,
  onTargetHangarChange,
  onPriceBasisChange,
  onConfirm,
}: EstimateHangarDialogProps) {
  const { t } = useTranslation();
  const hangarOptions = useMemo(
    () => hangars.map((h) => ({ value: String(h.id), label: h.name })),
    [hangars]
  );
  const basisOptions = useMemo(
    () => [
      { value: "buy", label: t("estimate.dialogs.hangar.basisBuy") },
      { value: "sell", label: t("estimate.dialogs.hangar.basisSell") },
      { value: "avg", label: t("estimate.dialogs.hangar.basisAvg") },
    ],
    [t]
  );
  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("estimate.totals.addToHangar")}
      subtitle={t("estimate.dialogs.hangar.subtitle", {
        selected: selectedCount,
        skipped: rowsCount - selectedCount,
      })}
      width={380}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>{t("estimate.dialogs.common.cancel")}</RhineButton>
          <RhineButton variant="primary" disabled={addingToHangar || selectedCount === 0} onClick={() => void onConfirm()}>
            {addingToHangar ? t("estimate.dialogs.hangar.adding") : t("estimate.dialogs.hangar.confirm")}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="flex flex-col gap-1">
          <span className="text-[var(--text-secondary)]">{t("estimate.dialogs.hangar.targetHangar")}</span>
          <RhineSelect
            ariaLabel={t("estimate.dialogs.hangar.targetHangar")}
            value={String(targetHangarId)}
            onChange={(val) => onTargetHangarChange(Number(val))}
            options={hangarOptions}
            className="w-full"
          />
        </div>
        <div className="flex flex-col gap-1">
          <span className="text-[var(--text-secondary)]">{t("estimate.dialogs.hangar.basisLabel")}</span>
          <RhineSelect
            ariaLabel={t("estimate.dialogs.hangar.basisLabel")}
            value={priceBasis}
            onChange={(val) => onPriceBasisChange(val as PriceBasis)}
            options={basisOptions}
            className="w-full"
          />
        </div>
        <div className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px] text-[var(--text-secondary)] tabular-nums">
          {t("estimate.dialogs.hangar.estimateLabel")}
          <b className="text-[var(--text-primary)] ml-1">
            {fmtExact(
              priceBasis === "buy"
                ? selectedTotals.buy
                : priceBasis === "sell"
                ? selectedTotals.sell
                : selectedTotals.avg
            )}{" "}
            ISK
          </b>
        </div>
      </div>
    </RhineDialog>
  );
}
