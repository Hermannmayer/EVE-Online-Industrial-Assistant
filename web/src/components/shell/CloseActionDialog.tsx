/**
 * 主窗口关闭行为确认弹窗：支持最小化到托盘、直接退出与「记住我的选择」。
 */

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { RhineButton } from "../ui/RhineControls";
import { RhineDialog } from "../ui/RhineDialog";

export interface CloseActionDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onChoose: (action: "tray" | "exit", remember: boolean) => void | Promise<void>;
}

export const CloseActionDialog: React.FC<CloseActionDialogProps> = ({
  open,
  onOpenChange,
  onChoose,
}) => {
  const { t } = useTranslation();
  const [remember, setRemember] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (open) {
      setRemember(false);
      setSubmitting(false);
    }
  }, [open]);

  const handleSelect = async (action: "tray" | "exit") => {
    if (submitting) return;
    setSubmitting(true);
    try {
      await onChoose(action, remember);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={(next) => {
        if (!submitting) onOpenChange(next);
      }}
      title={t("shell.closeDialog.title")}
      width={440}
      footer={
        <>
          <RhineButton disabled={submitting} onClick={() => onOpenChange(false)}>
            {t("common.actions.cancel")}
          </RhineButton>
          <RhineButton
            variant="danger"
            disabled={submitting}
            onClick={() => void handleSelect("exit")}
          >
            {t("shell.closeDialog.exitApp")}
          </RhineButton>
          <RhineButton
            variant="primary"
            disabled={submitting}
            autoFocus
            onClick={() => void handleSelect("tray")}
          >
            {t("shell.closeDialog.minimizeToTray")}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 py-1">
        <div className="text-[13px] leading-relaxed text-[var(--text-primary)]">
          {t("shell.closeDialog.message")}
        </div>
        <label className="flex items-center gap-2 cursor-pointer text-[12px] text-[var(--text-secondary)] select-none">
          <input
            type="checkbox"
            checked={remember}
            disabled={submitting}
            onChange={(e) => setRemember(e.target.checked)}
            className="accent-[var(--primary)]"
          />
          <span>{t("shell.closeDialog.remember")}</span>
        </label>
      </div>
    </RhineDialog>
  );
};
