/** AI 助手停靠栏的多会话横向标签栏，支持切换、关闭删除与新建。 */
import React from "react";
import { useTranslation } from "react-i18next";
import type { SessionSummary } from "./types";

interface SessionTabsProps {
  sessions: SessionSummary[];
  activeSessionId: string;
  onSwitchSession: (sid: string) => void;
  onDeleteSession: (sid: string) => void;
  onNewSession: () => void;
}

export const SessionTabs: React.FC<SessionTabsProps> = ({
  sessions,
  activeSessionId,
  onSwitchSession,
  onDeleteSession,
  onNewSession,
}) => {
  const { t } = useTranslation();
  return (
  <div className="shrink-0 h-[30px] px-2 flex items-center gap-1 border-b border-[var(--border)] bg-[var(--bg-surface)] overflow-x-auto">
    {sessions.map((s) => {
      const isActive = s.id === activeSessionId;
      return (
        <div
          key={s.id}
          onClick={() => onSwitchSession(s.id)}
          className={`inline-flex items-center gap-1 max-w-[148px] h-[22px] pl-2 pr-1 rounded-[2px] border shrink-0 cursor-pointer transition-colors ${
            isActive
              ? "bg-[var(--bg-surface-light)] border-[var(--accent-cyan)] text-[var(--text-bright)]"
              : "bg-transparent border-transparent text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
          }`}
          style={{ fontSize: "var(--fs-xs)" }}
        >
          <span className="truncate">{s.title || t("common.ai.session.newTitle")}</span>
          <button
            type="button"
            title={t("common.ai.session.deleteTitle")}
            onClick={(e) => {
              e.stopPropagation();
              onDeleteSession(s.id);
            }}
            className="w-3.5 h-3.5 inline-flex items-center justify-center text-[var(--text-secondary)] hover:text-[var(--accent-red)] cursor-pointer shrink-0"
          >
            ×
          </button>
        </div>
      );
    })}
    <button
      type="button"
      onClick={onNewSession}
      className="px-1.5 h-[22px] rounded-[2px] border border-[var(--border)] text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:border-[var(--primary)] cursor-pointer shrink-0"
      style={{ fontSize: "var(--fs-xs)" }}
    >
      {t("common.ai.session.newButton")}
    </button>
  </div>
  );
};
