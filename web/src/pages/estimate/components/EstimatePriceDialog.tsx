/** 估价页的自定义单价编辑弹窗。 */

import React from "react";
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
  return (
    <RhineDialog
      open={row !== null}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={row ? `自定义单价 — ${row.name}` : "自定义单价"}
      width={340}
      footer={
        <>
          {row?.custom_price !== null && (
            <RhineButton onClick={onRestore}>
              恢复市价
            </RhineButton>
          )}
          <RhineButton onClick={onClose}>取消</RhineButton>
          <RhineButton variant="primary" onClick={onConfirm}>
            确定
          </RhineButton>
        </>
      }
    >
      <div className="space-y-2 text-[12px]">
        <p className="text-[var(--text-secondary)]">
          留空并确定可恢复为 {hub} 市场单价（当前卖价：{fmtExact(row?.sell_unit)}，买价：
          {fmtExact(row?.buy_unit)}）。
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
