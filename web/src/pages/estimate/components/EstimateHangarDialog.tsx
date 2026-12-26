/** 估价页的入库确认弹窗：选择目标机库、记账单价基准并展示预计入库估值。 */

import React from "react";
import { RhineButton } from "../../../components/ui/RhineControls";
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
  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="添加到机库"
      subtitle={`已勾选 ${selectedCount} 项，将自动跳过 ${rowsCount - selectedCount} 项未匹配/未勾选行`}
      width={380}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={addingToHangar || selectedCount === 0} onClick={() => void onConfirm()}>
            {addingToHangar ? "入库中..." : "确认入库"}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <label className="flex flex-col gap-1">
          <span className="text-[var(--text-secondary)]">目标机库</span>
          <select
            value={targetHangarId}
            onChange={(e) => onTargetHangarChange(Number(e.target.value))}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1.5 text-[12px]"
          >
            {hangars.map((h) => (
              <option key={h.id} value={h.id}>
                {h.name}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-[var(--text-secondary)]">记账单价基准（对齐 QML 默认买价）</span>
          <select
            value={priceBasis}
            onChange={(e) => onPriceBasisChange(e.target.value as PriceBasis)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1.5 text-[12px]"
          >
            <option value="buy">买价 × 折扣（默认）</option>
            <option value="sell">卖价 × 折扣</option>
            <option value="avg">均价 × 折扣</option>
          </select>
        </label>
        <div className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px] text-[var(--text-secondary)] tabular-nums">
          预计入库估值：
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
