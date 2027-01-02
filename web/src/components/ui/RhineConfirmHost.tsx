/**
 * 全局莱茵主题确认弹窗（替代浏览器原生 window.confirm，100% 遵循深色/浅色主题与快捷键）。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { useShellStore } from "../../stores/useShellStore";
import { RhineButton } from "./RhineControls";
import { RhineDialog } from "./RhineDialog";

export const RhineConfirmHost: React.FC = () => {
  const { t } = useTranslation();
  const dlg = useShellStore((s) => s.confirmDialog);
  const resolveConfirm = useShellStore((s) => s.resolveConfirm);

  return (
    <RhineDialog
      open={dlg.open}
      onOpenChange={(open) => {
        if (!open) resolveConfirm(false);
      }}
      title={dlg.title || t("common.dialog.confirmTitle")}
      width={440}
      defaultReject={Boolean(dlg.danger)}
      footer={
        <>
          <RhineButton data-rhine-cancel="" onClick={() => resolveConfirm(false)}>
            {dlg.cancelText || t("common.actions.cancel")}
          </RhineButton>
          <RhineButton
            variant={dlg.danger ? "danger" : "primary"}
            onClick={() => resolveConfirm(true)}
            autoFocus={!dlg.danger}
          >
            {dlg.confirmText || t("common.actions.confirm")}
          </RhineButton>
        </>
      }
    >
      <div className="text-[13px] leading-relaxed text-[var(--text-primary)] whitespace-pre-wrap break-words py-1">
        {dlg.message}
      </div>
    </RhineDialog>
  );
};
