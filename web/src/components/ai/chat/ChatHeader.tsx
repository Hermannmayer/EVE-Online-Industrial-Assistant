/** AI 助手顶栏：历史抽屉开关、可双击重命名标题、确认/自动模式胶囊、宽屏档位与独立窗口切换及常用动作。 */
import React, { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { isImeEnter } from "../../../lib/ime";
import { RhineIcon } from "../../ui/RhineIcon";
import type { ExecutionMode } from "./types";

interface ChatHeaderProps {
  sessionTitle: string;
  drawerOpen: boolean;
  onToggleDrawer: () => void;
  onRenameSession: (title: string) => void;
  executionMode: ExecutionMode;
  onChangeExecutionMode: (mode: ExecutionMode) => void;
  standalone?: boolean;
  onToggleWidthPreset?: () => void;
  onPopout?: () => void;
  onDockBack?: () => void;
  onNewSession: () => void;
  onExportMarkdown: () => void;
  onClearSession: () => void;
  onOpenSettings: () => void;
  onClose: () => void;
}

export const ChatHeader: React.FC<ChatHeaderProps> = ({
  sessionTitle,
  drawerOpen,
  onToggleDrawer,
  onRenameSession,
  executionMode,
  onChangeExecutionMode,
  standalone,
  onToggleWidthPreset,
  onPopout,
  onDockBack,
  onNewSession,
  onExportMarkdown,
  onClearSession,
  onOpenSettings,
  onClose,
}) => {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(sessionTitle);
  const [moreOpen, setMoreOpen] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const moreRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!moreOpen) return;
    const onDocDown = (e: MouseEvent) => {
      if (moreRef.current && !moreRef.current.contains(e.target as Node)) {
        setMoreOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMoreOpen(false);
    };
    document.addEventListener("mousedown", onDocDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDocDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [moreOpen]);

  useEffect(() => {
    if (!editing) setDraft(sessionTitle);
  }, [sessionTitle, editing]);

  useEffect(() => {
    if (editing && inputRef.current) {
      inputRef.current.focus();
      inputRef.current.select();
    }
  }, [editing]);

  const commitRename = () => {
    const trimmed = draft.trim();
    if (trimmed && trimmed !== sessionTitle) {
      onRenameSession(trimmed);
    }
    setEditing(false);
  };

  return (
    <div className="@container h-10 shrink-0 px-2 flex items-center justify-between gap-1.5 border-b border-[var(--border)] bg-[var(--bg-surface)]">
      <div
        className="flex items-center gap-1.5 font-semibold text-[var(--text-bright)] min-w-0 flex-1"
        style={{ fontSize: "var(--fs-base)" }}
      >
        <button
          type="button"
          title={drawerOpen ? t("common.ai.header.collapseHistory") : t("common.ai.header.expandHistory")}
          onClick={onToggleDrawer}
          className={`w-6 h-6 shrink-0 inline-flex items-center justify-center rounded-[2px] border cursor-pointer transition-colors ${
            drawerOpen
              ? "border-[var(--accent-cyan)]/70 bg-[var(--bg-surface-light)] text-[var(--accent-cyan)]"
              : "border-transparent text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:bg-[var(--bg-hover)]"
          }`}
        >
          <svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4">
            <rect x="1.5" y="2.5" width="13" height="11" rx="1" />
            <line x1="5.5" y1="2.5" x2="5.5" y2="13.5" />
          </svg>
        </button>

        <span className="inline-flex items-center justify-center w-[20px] h-[20px] rounded-[2px] bg-[var(--bg-surface-light)] shrink-0">
          <RhineIcon name="spiral" size={13} className="text-[var(--accent-cyan)]" />
        </span>

        {editing ? (
          <input
            ref={inputRef}
            type="text"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onBlur={commitRename}
            onKeyDown={(e) => {
              if (isImeEnter(e)) return;
              if (e.key === "Enter") commitRename();
              else if (e.key === "Escape") {
                setDraft(sessionTitle);
                setEditing(false);
              }
            }}
            className="min-w-0 flex-1 max-w-[200px] h-6 px-1.5 rounded-[2px] bg-[var(--bg-dark)] border border-[var(--primary)] text-[var(--text-bright)] font-normal outline-none"
            style={{ fontSize: "var(--fs-sm)" }}
          />
        ) : (
          <span
            className="truncate cursor-text"
            title={t("common.ai.header.renameHint")}
            onDoubleClick={() => setEditing(true)}
          >
            {sessionTitle || t("shell.ai")}
          </span>
        )}
      </div>

      <div className="flex items-center gap-0.5 shrink-0">
        <div
          className="inline-flex items-center rounded-[2px] border border-[var(--border)] bg-[var(--bg-dark)] p-[1px] mr-1"
          role="group"
          aria-label={t("common.ai.header.modeGroupLabel")}
        >
          <button
            type="button"
            title={t("common.ai.header.modeConfirmTip")}
            onClick={() => onChangeExecutionMode("confirm")}
            className={`px-1.5 h-[19px] rounded-[1px] cursor-pointer transition-colors ${
              executionMode === "confirm"
                ? "bg-[var(--bg-surface-light)] text-[var(--text-bright)] font-medium"
                : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            }`}
            style={{ fontSize: "10px" }}
          >
            {t("common.ai.header.modeConfirm")}
          </button>
          <button
            type="button"
            title={t("common.ai.header.modeAutoTip")}
            onClick={() => onChangeExecutionMode("auto")}
            className={`px-1.5 h-[19px] rounded-[1px] cursor-pointer transition-colors ${
              executionMode === "auto"
                ? "bg-[var(--primary)]/20 text-[var(--primary)] font-medium"
                : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            }`}
            style={{ fontSize: "10px" }}
          >
            {t("common.ai.header.modeAuto")}
          </button>
        </div>

        {!standalone && onToggleWidthPreset && (
          <button
            type="button"
            title={t("common.ai.header.toggleWidth")}
            onClick={onToggleWidthPreset}
            className="hidden @min-[420px]:inline-flex p-1 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
          >
            <svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4">
              <path d="M5.5 4L2 8l3.5 4M10.5 4L14 8l-3.5 4" />
            </svg>
          </button>
        )}

        {!standalone && onPopout && (
          <button
            type="button"
            title={t("common.ai.header.popout")}
            onClick={onPopout}
            className="hidden @min-[420px]:inline-flex p-1 text-[var(--text-secondary)] hover:text-[var(--accent-cyan)] cursor-pointer"
          >
            <svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4">
              <path d="M9.5 2.5h4v4M13.5 2.5L7.5 8.5M12 9.5v3a1 1 0 0 1-1 1H3.5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h3" />
            </svg>
          </button>
        )}

        {standalone && onDockBack && (
          <button
            type="button"
            title={t("common.ai.header.dockBack")}
            onClick={onDockBack}
            className="p-1 text-[var(--text-secondary)] hover:text-[var(--accent-cyan)] cursor-pointer"
          >
            <svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4">
              <path d="M13.5 2.5l-6 6M11.5 8.5h-4v-4M12.5 9.5v3a1 1 0 0 1-1 1h-8a1 1 0 0 1-1-1v-8a1 1 0 0 1 1-1h3" />
            </svg>
          </button>
        )}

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
          className="hidden @min-[420px]:inline-flex p-1 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
        >
          <RhineIcon name="clipboard-text" size={13} />
        </button>
        <button
          type="button"
          title={t("common.ai.header.clearSession")}
          onClick={onClearSession}
          className="hidden @min-[420px]:inline-flex p-1 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
        >
          <RhineIcon name="trash" size={13} />
        </button>
        <button
          type="button"
          title={t("common.ai.header.settings")}
          onClick={onOpenSettings}
          className="hidden @min-[420px]:inline-flex p-1 text-[var(--text-secondary)] hover:text-[var(--primary)] cursor-pointer"
        >
          <RhineIcon name="gear-six" size={13} />
        </button>
        <div ref={moreRef} className="relative @min-[420px]:hidden">
          <button
            type="button"
            title={t("common.ai.header.moreActions")}
            aria-label={t("common.ai.header.moreActions")}
            aria-expanded={moreOpen}
            onClick={() => setMoreOpen((v) => !v)}
            className="p-1 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer leading-none"
          >
            ⋯
          </button>
          {moreOpen && (
            <div className="absolute right-0 top-full mt-1 z-50 min-w-[148px] py-1 rounded-[2px] border border-[var(--border)] bg-[var(--bg-elevated)] shadow-xl flex flex-col text-[12px]">
              {!standalone && onToggleWidthPreset && (
                <button type="button" onClick={() => { setMoreOpen(false); onToggleWidthPreset(); }} className="px-3 py-1.5 text-left hover:bg-[var(--bg-hover)] cursor-pointer">
                  {t("common.ai.header.toggleWidth")}
                </button>
              )}
              {!standalone && onPopout && (
                <button type="button" onClick={() => { setMoreOpen(false); onPopout(); }} className="px-3 py-1.5 text-left hover:bg-[var(--bg-hover)] cursor-pointer">
                  {t("common.ai.header.popout")}
                </button>
              )}
              <button type="button" onClick={() => { setMoreOpen(false); onExportMarkdown(); }} className="px-3 py-1.5 text-left hover:bg-[var(--bg-hover)] cursor-pointer">
                {t("common.ai.header.exportMarkdown")}
              </button>
              <button type="button" onClick={() => { setMoreOpen(false); onClearSession(); }} className="px-3 py-1.5 text-left hover:bg-[var(--bg-hover)] cursor-pointer">
                {t("common.ai.header.clearSession")}
              </button>
              <button type="button" onClick={() => { setMoreOpen(false); onOpenSettings(); }} className="px-3 py-1.5 text-left hover:bg-[var(--bg-hover)] cursor-pointer">
                {t("common.ai.header.settings")}
              </button>
            </div>
          )}
        </div>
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
