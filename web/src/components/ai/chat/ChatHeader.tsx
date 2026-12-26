/** AI 助手停靠栏顶栏：新建会话、导出、清空、设置与关闭入口。 */
import React from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge } from "../../ui/RhineControls";
import { RhineIcon } from "../../ui/RhineIcon";

interface ChatHeaderProps {
  onNewSession: () => void;
  onExportMarkdown: () => void;
  onClearSession: () => void;
  onOpenSettings: () => void;
  onClose: () => void;
}

export const ChatHeader: React.FC<ChatHeaderProps> = ({
  onNewSession,
  onExportMarkdown,
  onClearSession,
  onOpenSettings,
  onClose,
}) => {
  const { t } = useTranslation();
  return (
  <div className="h-10 shrink-0 px-2.5 flex items-center justify-between border-b border-[var(--border)] bg-[var(--bg-surface)]">
    <div className="flex items-center gap-1.5 font-semibold text-[var(--text-bright)] min-w-0" style={{ fontSize: "var(--fs-base)" }}>
      <span className="inline-flex items-center justify-center w-[22px] h-[22px] rounded-[2px] bg-[var(--bg-surface-light)] shrink-0">
        <RhineIcon name="spiral" size={14} className="text-[var(--accent-cyan)]" />
      </span>
      <span className="truncate">{t("shell.ai")}</span>
      <RhineBadge tone="neutral" className="hidden sm:inline-flex">
        <span style={{ fontSize: "var(--fs-xs)" }}>{t("common.ai.localReadonlyConfirm")}</span>
      </RhineBadge>
    </div>
    <div className="flex items-center gap-0.5 shrink-0">
      <button
        type="button"
        title={t("common.ai.header.newSession")}
        onClick={onNewSession}
        className="p-1 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
      >
        <RhineIcon name="plus" size={13} />
      </button>
      <button
        type="button"
        title={t("common.ai.header.exportMarkdown")}
        onClick={onExportMarkdown}
        className="p-1 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
      >
        <RhineIcon name="clipboard-text" size={13} />
      </button>
      <button
        type="button"
        title={t("common.ai.header.clearSession")}
        onClick={onClearSession}
        className="p-1 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
      >
        <RhineIcon name="trash" size={13} />
      </button>
      <button
        type="button"
        title={t("common.ai.header.settings")}
        onClick={onOpenSettings}
        className="p-1 text-[var(--text-secondary)] hover:text-[var(--primary)] cursor-pointer"
      >
        <RhineIcon name="gear-six" size={13} />
      </button>
      <button
        type="button"
        title={t("common.ai.header.closeEsc")}
        onClick={onClose}
        className="p-1 text-[var(--text-secondary)] hover:text-[var(--accent-red)] cursor-pointer"
      >
        <RhineIcon name="x" size={14} />
      </button>
    </div>
  </div>
  );
};
