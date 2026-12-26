/** 估价页的蓝图 ME/TE 编辑弹窗。 */

import React from "react";
import { RhineButton } from "../../../components/ui/RhineControls";
import { RhineDialog } from "../../../components/ui/RhineDialog";
import type { EstimateRow } from "../types";

export interface EstimateBlueprintDialogProps {
  row: EstimateRow | null;
  me: number;
  te: number;
  onMeChange: (value: number) => void;
  onTeChange: (value: number) => void;
  onClose: () => void;
  onConfirm: () => void;
}

export function EstimateBlueprintDialog({
  row,
  me,
  te,
  onMeChange,
  onTeChange,
  onClose,
  onConfirm,
}: EstimateBlueprintDialogProps) {
  return (
    <RhineDialog
      open={row !== null}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={row ? `蓝图属性 — ${row.name}` : "蓝图属性"}
      width={320}
      footer={
        <>
          <RhineButton onClick={onClose}>取消</RhineButton>
          <RhineButton variant="primary" onClick={onConfirm}>
            确定
          </RhineButton>
        </>
      }
    >
      <div className="grid grid-cols-[auto_1fr] gap-3 items-center text-[12px]">
        <span className="text-[var(--text-secondary)]">材料效率 (ME 0–10)</span>
        <input
          type="number"
          min={0}
          max={10}
          value={me}
          onChange={(e) => onMeChange(Number(e.target.value) || 0)}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] tabular-nums"
        />
        <span className="text-[var(--text-secondary)]">时间效率 (TE 0–20)</span>
        <input
          type="number"
          min={0}
          max={20}
          value={te}
          onChange={(e) => onTeChange(Number(e.target.value) || 0)}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] tabular-nums"
        />
      </div>
    </RhineDialog>
  );
}
