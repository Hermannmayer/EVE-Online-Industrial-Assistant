/**
 * 快捷键速查弹窗：集中展示常用键盘与鼠标交互快捷操作。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton } from "../ui/RhineControls";
import { RhineDialog } from "../ui/RhineDialog";

export interface ShortcutHelpDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

const SHORTCUT_ITEMS = [
  { keys: "Ctrl + /", labelKey: "onboarding.help.items.toggleAi" },
  { keys: "Ctrl + C", labelKey: "onboarding.help.items.copyTsv" },
  { keys: "Esc", labelKey: "onboarding.help.items.escape" },
  { keys: "Alt + Click", labelKey: "onboarding.help.items.resetOverride" },
  { keys: "← / → / Esc", labelKey: "onboarding.help.items.tourNav" },
] as const;

export const ShortcutHelpDialog: React.FC<ShortcutHelpDialogProps> = ({ open, onOpenChange }) => {
  const { t } = useTranslation();
  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("onboarding.help.dialogTitle")}
      subtitle={t("onboarding.help.dialogSubtitle")}
      width={440}
      footer={
        <RhineButton variant="primary" onClick={() => onOpenChange(false)}>
          {t("onboarding.help.close")}
        </RhineButton>
      }
    >
      <div className="space-y-2 text-[12px]">
        {SHORTCUT_ITEMS.map((item) => (
          <div
            key={item.keys}
            className="flex items-center justify-between gap-3 px-2.5 py-2 rounded-[3px] border border-[var(--border)]/70 bg-[var(--bg-surface)]"
          >
            <span className="text-[var(--text-primary)]">{t(item.labelKey)}</span>
            <kbd className="shrink-0 px-2 py-0.5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] font-mono text-[11px] text-[var(--text-bright)]">
              {item.keys}
            </kbd>
          </div>
        ))}
      </div>
    </RhineDialog>
  );
};
