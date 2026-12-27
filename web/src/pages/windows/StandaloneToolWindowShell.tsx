/**
 * 独立 OS 工具窗口通用壳（36px 顶栏/底栏、置顶切换、复制提示与 Esc 关闭）。
 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { closeToolWindow, copyToClipboard, formatBlueprintGameName, getToolOnTop, setToolOnTop, subscribeDesktopReady } from "../../lib/desktop";
import { RhineIcon } from "../../components/ui/RhineIcon";
import { RhineButton, WindowPinButton } from "../../components/ui/RhineControls";

export interface CopyFeedback {
  copyNotice: string;
  copyText: (text: string, label?: string) => Promise<void>;
  setNotice: (msg: string) => void;
}

/** 统一剪贴板复制反馈 hook：跳过空串与 "—"，3.5s 后自动清空提示。 */
export function useCopyFeedback(): CopyFeedback {
  const { t } = useTranslation();
  const [copyNotice, setCopyNotice] = useState("");
  const timerRef = useRef<number | null>(null);

  const scheduleClear = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
    }
    timerRef.current = window.setTimeout(() => {
      setCopyNotice("");
      timerRef.current = null;
    }, 3500);
  }, []);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
    };
  }, []);

  const setNotice = useCallback(
    (msg: string) => {
      setCopyNotice(msg);
      if (msg) scheduleClear();
    },
    [scheduleClear]
  );

  const copyText = useCallback(
    async (text: string, label?: string) => {
      const raw = String(text ?? "").trim();
      if (!raw || raw === "—") return;
      const normalized = raw.includes("\n") || raw.includes("\t") ? raw : formatBlueprintGameName(raw);
      const ok = await copyToClipboard(normalized);
      if (!ok) {
        setNotice(t("windows.shell.copyFailed"));
        return;
      }
      const display = label || normalized;
      const singleLine = display.replace(/\s+/g, " ").trim();
      const short = singleLine.length > 28 ? `${singleLine.slice(0, 28)}…` : singleLine;
      setNotice(t("windows.shell.copied", { text: short }));
    },
    [setNotice, t]
  );

  return { copyNotice, copyText, setNotice };
}

export interface StandaloneToolWindowShellProps {
  toolKey: string;
  title: string;
  subtitle?: string;
  defaultOnTop?: boolean;
  headerActions?: React.ReactNode;
  onRefresh?: () => void;
  statusText?: string;
  copyNotice?: string;
  footerActions?: React.ReactNode;
  children: React.ReactNode;
}

export const StandaloneToolWindowShell: React.FC<StandaloneToolWindowShellProps> = ({
  toolKey,
  title,
  subtitle,
  defaultOnTop = false,
  headerActions,
  onRefresh,
  statusText,
  copyNotice,
  footerActions,
  children,
}) => {
  const { t } = useTranslation();
  const [onTop, setOnTop] = useState(defaultOnTop);

  useEffect(() => {
    setOnTop(defaultOnTop);
  }, [defaultOnTop]);

  useEffect(() => {
    let active = true;
    const syncOnTop = () => {
      void getToolOnTop(toolKey).then((val) => {
        if (active && typeof val === "boolean") setOnTop(val);
      });
    };
    syncOnTop();
    const unsub = subscribeDesktopReady(syncOnTop);
    return () => {
      active = false;
      unsub();
    };
  }, [toolKey]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      const active = document.activeElement as HTMLElement | null;
      const tag = active?.tagName?.toUpperCase() ?? "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || active?.isContentEditable) {
        return;
      }
      if (document.querySelector('[role="menu"]')) {
        return;
      }
      e.preventDefault();
      void closeToolWindow(toolKey);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [toolKey]);

  const handleToggleOnTop = async () => {
    const next = !onTop;
    setOnTop(next);
    let ok = false;
    try {
      ok = await setToolOnTop(toolKey, next);
    } catch {
      ok = false;
    }
    if (!ok) {
      setOnTop(!next);
    }
  };

  return (
    <div className="h-screen w-screen flex flex-col overflow-hidden bg-[var(--bg-dark)] text-[var(--text-primary)] select-none">
      {/* 顶栏 36px */}
      <header className="desktop-drag-region h-9 shrink-0 flex items-center justify-between gap-2 px-3 bg-[var(--bg-surface)] border-b border-[var(--border)]">
        <div className="flex items-center gap-2 min-w-0">
          <img src="/assets/app.png" alt="" className="w-4 h-4 object-contain shrink-0" draggable={false} />
          <h1 className="text-[13px] font-semibold text-[var(--text-bright)] truncate">{title}</h1>
          {subtitle && (
            <span className="text-[11px] text-[var(--text-secondary)] truncate">{subtitle}</span>
          )}
        </div>
        <div className="no-drag flex items-center gap-1.5 shrink-0">
          {headerActions}
          {onRefresh && (
            <button
              type="button"
              onClick={onRefresh}
              title={t("windows.shell.refreshTitle")}
              className="inline-flex items-center gap-1 h-6 px-2 text-[11px] rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:border-[var(--primary)]/50 cursor-pointer"
            >
              <RhineIcon name="arrows-clockwise" size={12} />
              <span>{t("windows.shell.refresh")}</span>
            </button>
          )}
          <WindowPinButton
            compact
            pinned={onTop}
            onToggle={() => void handleToggleOnTop()}
            title={onTop ? t("windows.shell.unpin") : t("windows.shell.pin")}
          />
        </div>
      </header>

      {/* 内容区 */}
      <main className="flex-1 min-h-0 overflow-hidden flex flex-col">{children}</main>

      {/* 底栏 36px */}
      <footer className="h-9 shrink-0 flex items-center justify-between gap-2 px-3 bg-[var(--bg-surface)] border-t border-[var(--border)]">
        <div className="flex items-center gap-3 min-w-0 text-[11px]">
          {statusText && <span className="text-[var(--text-secondary)] truncate">{statusText}</span>}
          {copyNotice && (
            <span className="text-[var(--accent-yellow)] font-medium truncate">{copyNotice}</span>
          )}
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          {footerActions}
          <RhineButton size="compact" onClick={() => void closeToolWindow(toolKey)}>
            {t("windows.shell.close")}
          </RhineButton>
        </div>
      </footer>
    </div>
  );
};
