/**
 * 全局莱茵主题确认弹窗（替代浏览器原生 window.confirm，100% 遵循深色/浅色主题与快捷键）。
 */

import React from "react";
import { useShellStore } from "../../stores/useShellStore";
import { RhineButton } from "./RhineControls";
import { RhineDialog } from "./RhineDialog";

export const RhineConfirmHost: React.FC = () => {
  const dlg = useShellStore((s) => s.confirmDialog);
  const resolveConfirm = useShellStore((s) => s.resolveConfirm);

  return (
    <RhineDialog
      open={dlg.open}
      onOpenChange={(open) => {
        if (!open) resolveConfirm(false);
      }}
      title={dlg.title || "请确认"}
      width={440}
      footer={
        <>
          <RhineButton onClick={() => resolveConfirm(false)}>{dlg.cancelText || "取消"}</RhineButton>
          <RhineButton
            variant={dlg.danger ? "danger" : "primary"}
            onClick={() => resolveConfirm(true)}
            autoFocus
          >
            {dlg.confirmText || "确定"}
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
