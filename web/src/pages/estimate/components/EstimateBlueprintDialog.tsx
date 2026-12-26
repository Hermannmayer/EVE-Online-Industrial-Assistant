/** 估价页的蓝图 ME/TE 编辑弹窗。 */

import React from "react";
import { useTranslation } from "react-i18next";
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
  const { t } = useTranslation();
  return (
    <RhineDialog
      open={row !== null}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={row ? t("estimate.dialogs.blueprint.titleWithName", { name: row.name }) : t("estimate.dialogs.blueprint.title")}
      width={320}
      footer={
        <>
          <RhineButton onClick={onClose}>{t("estimate.dialogs.common.cancel")}</RhineButton>
          <RhineButton variant="primary" onClick={onConfirm}>
            {t("estimate.dialogs.common.confirm")}
          </RhineButton>
        </>
      }
    >
      <div className="grid grid-cols-[auto_1fr] gap-3 items-center text-[12px]">
        <span className="text-[var(--text-secondary)]">{t("estimate.dialogs.blueprint.me")}</span>
        <input
          type="number"
          min={0}
          max={10}
          value={me}
          onChange={(e) => onMeChange(Number(e.target.value) || 0)}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] tabular-nums"
        />
        <span className="text-[var(--text-secondary)]">{t("estimate.dialogs.blueprint.te")}</span>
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
