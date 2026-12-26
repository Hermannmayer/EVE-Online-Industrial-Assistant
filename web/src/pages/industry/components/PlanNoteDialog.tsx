/** 计划备注编辑弹窗：单条或批量写入备注并在保存后关闭。 */

import React from "react";
import { RhineButton, RhineInput } from "../../../components/ui/RhineControls";
import { RhineDialog } from "../../../components/ui/RhineDialog";
import type { ExtendedPlanRow } from "../types";

export interface PlanNoteDialogProps {
  open: boolean;
  noteTarget: ExtendedPlanRow | null;
  noteTargets: ExtendedPlanRow[];
  noteDraft: string;
  onNoteDraftChange: (value: string) => void;
  onClose: () => void;
  onSave: (list: ExtendedPlanRow[]) => void;
}

export const PlanNoteDialog: React.FC<PlanNoteDialogProps> = ({
  open,
  noteTarget,
  noteTargets,
  noteDraft,
  onNoteDraftChange,
  onClose,
  onSave,
}) => {
  return (
    <RhineDialog
      open={open}
      onOpenChange={(o) => {
        if (!o) onClose();
      }}
      title={
        noteTargets.length > 1
          ? `批量编辑备注（共 ${noteTargets.length} 项）`
          : noteTarget
          ? `编辑备注 · #${noteTarget.id}`
          : "编辑备注"
      }
      width={420}
    >
      <div className="space-y-3">
        <div className="text-[12px] text-[var(--text-secondary)]">
          {noteTargets.length > 1
            ? `将为选中的 ${noteTargets.length} 条计划统一写入备注`
            : noteTarget?.product_name ?? noteTarget?.bp_name ?? ""}
        </div>
        <RhineInput
          label="备注内容"
          value={noteDraft}
          onChange={(e) => onNoteDraftChange(e.target.value)}
          placeholder="输入计划备注..."
          onKeyDown={(e) => {
            if (e.key === "Enter" && noteTarget) {
              const list = noteTargets.length > 1 ? noteTargets : [noteTarget];
              onSave(list);
            }
          }}
        />
        <div className="flex justify-end gap-2">
          <RhineButton
            size="compact"
            onClick={onClose}
          >
            取消
          </RhineButton>
          <RhineButton
            size="compact"
            variant="primary"
            onClick={() => {
              if (noteTarget) {
                const list = noteTargets.length > 1 ? noteTargets : [noteTarget];
                onSave(list);
              }
            }}
          >
            保存
          </RhineButton>
        </div>
      </div>
    </RhineDialog>
  );
};
