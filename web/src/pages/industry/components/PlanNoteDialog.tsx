/** 计划备注编辑弹窗：单条或批量写入备注并在保存后关闭。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { isImeEnter } from "../../../lib/ime";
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
  const { t } = useTranslation();
  return (
    <RhineDialog
      open={open}
      onOpenChange={(o) => {
        if (!o) onClose();
      }}
      title={
        noteTargets.length > 1
          ? t("industry.note.batchTitle", { count: noteTargets.length })
          : noteTarget
          ? t("industry.note.editTitleWithId", { id: noteTarget.id })
          : t("industry.note.editTitle")
      }
      width={420}
    >
      <div className="space-y-3">
        <div className="text-[12px] text-[var(--text-secondary)]">
          {noteTargets.length > 1
            ? t("industry.note.batchDesc", { count: noteTargets.length })
            : noteTarget?.product_name ?? noteTarget?.bp_name ?? ""}
        </div>
        <RhineInput
          label={t("industry.note.label")}
          value={noteDraft}
          onChange={(e) => onNoteDraftChange(e.target.value)}
          placeholder={t("industry.note.placeholder")}
          onKeyDown={(e) => {
            if (isImeEnter(e)) return;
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
            {t("industry.common.cancel")}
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
            {t("industry.common.save")}
          </RhineButton>
        </div>
      </div>
    </RhineDialog>
  );
};
