/** 估价页的自定义单价编辑弹窗。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton } from "../../../components/ui/RhineControls";
import { RhineDialog } from "../../../components/ui/RhineDialog";
import { fmtExact } from "../format";
import type { EstimateRow } from "../types";

export interface EstimatePriceDialogProps {
  row: EstimateRow | null;
  hub: string;
  priceInput: string;
  onPriceInputChange: (value: string) => void;
  onClose: () => void;
  onRestore: () => void;
  onConfirm: () => void;
}

export function EstimatePriceDialog({
  row,
  hub,
  priceInput,
  onPriceInputChange,
  onClose,
  onRestore,
  onConfirm,
}: EstimatePriceDialogProps) {
  const { t } = useTranslation();
  return (
    <RhineDialog
      open={row !== null}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={row ? t("estimate.dialogs.price.titleWithName", { name: row.name }) : t("estimate.dialogs.price.title")}
      width={340}
      footer={
        <>
          {row?.custom_price !== null && (
            <RhineButton onClick={onRestore}>
              {t("estimate.dialogs.price.restore")}
            </RhineButton>
          )}
          <RhineButton onClick={onClose}>{t("estimate.dialogs.common.cancel")}</RhineButton>
          <RhineButton variant="primary" onClick={onConfirm}>
            {t("estimate.dialogs.common.confirm")}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-2 text-[12px]">
        <p className="text-[var(--text-secondary)]">
          {t("estimate.dialogs.price.hint", {
            hub,
            sell: fmtExact(row?.sell_unit),
            buy: fmtExact(row?.buy_unit),
          })}
        </p>
        <input
          type="number"
          min={0}
          step={0.01}
          autoFocus
          value={priceInput}
          onChange={(e) => onPriceInputChange(e.target.value)}
          className="w-full bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1.5 text-[12px] tabular-nums"
        />
      </div>
    </RhineDialog>
  );
}
