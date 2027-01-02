/**
 * 独立 OS 子窗口统一莱茵无边框标题栏（与 AppShellTitleBar 1:1 视觉一致）。
 */

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { getDesktopApi, subscribeDesktopReady } from "../../lib/desktop";
import { RhineIcon } from "../ui/RhineIcon";
import { WindowPinButton } from "../ui/RhineControls";

interface ChildWindowTitleBarProps {
  title?: string;
  onMaximizedChange?: (maximized: boolean) => void;
}

export const ChildWindowTitleBar: React.FC<ChildWindowTitleBarProps> = ({
  title,
  onMaximizedChange,
}) => {
  const { t } = useTranslation();
  const [pinnedOnTop, setPinnedOnTop] = useState(false);
  const [maximized, setMaximized] = useState(false);
  const [resolvedTitle, setResolvedTitle] = useState(title || "");

  useEffect(() => {
    if (title) {
      setResolvedTitle(title);
      document.title = title;
    }
  }, [title]);

  useEffect(() => {
    let active = true;
    const syncState = () => {
      const api = getDesktopApi();
      if (!api?.current_window_get_state) return;
      void api
        .current_window_get_state()
        .then((res) => {
          if (!active || !res?.ok) return;
          setMaximized(Boolean(res.maximized));
          setPinnedOnTop(Boolean(res.on_top));
          onMaximizedChange?.(Boolean(res.maximized));
          if (!title && res.title) setResolvedTitle(res.title);
        })
        .catch(() => {});
    };
    syncState();
    const unsub = subscribeDesktopReady(syncState);
    const onResize = () => syncState();
    window.addEventListener("resize", onResize);
    return () => {
      active = false;
      unsub();
      window.removeEventListener("resize", onResize);
    };
  }, [title, onMaximizedChange]);

  const togglePin = async () => {
    const api = getDesktopApi();
    const next = !pinnedOnTop;
    setPinnedOnTop(next);
    if (!api?.current_window_set_on_top) return;
    try {
      const res = await api.current_window_set_on_top(next);
      if (res?.ok && typeof res.on_top === "boolean") setPinnedOnTop(res.on_top);
    } catch {
      setPinnedOnTop(!next);
    }
  };

  const minimize = () => {
    void getDesktopApi()?.current_window_minimize?.();
  };

  const toggleMaximize = async () => {
    const res = await getDesktopApi()?.current_window_toggle_maximize?.();
    if (res?.ok && typeof res.maximized === "boolean") {
      setMaximized(res.maximized);
      onMaximizedChange?.(res.maximized);
    }
  };

  const closeWin = () => {
    const api = getDesktopApi();
    if (api?.current_window_close) void api.current_window_close();
    else window.close();
  };

  const handleDoubleClick = (e: React.MouseEvent<HTMLElement>) => {
    const target = e.target as HTMLElement | null;
    if (target?.closest(".no-drag, button, input, select, a")) return;
    void toggleMaximize();
  };

  return (
    <header
      onDoubleClick={handleDoubleClick}
      style={{ height: "max(32px, calc(var(--fs-md) + 16px))" }}
      className="desktop-drag-region relative shrink-0 flex items-center justify-between bg-[var(--bg-surface)]/95 border-b border-[var(--border)] select-none"
    >
      <div
        className="absolute top-0 left-0 right-0 h-[2px] pointer-events-none"
        style={{
          background:
            "linear-gradient(90deg, var(--primary) 0%, color-mix(in srgb, var(--primary) 35%, transparent) 38%, transparent 100%)",
        }}
      />
      <div className="flex items-center gap-2 pl-3 min-w-0">
        <img src="/assets/app.png" alt="" className="w-4 h-4 object-contain shrink-0" draggable={false} />
        <span
          className="font-bold tracking-wide text-[var(--text-bright)] truncate"
          style={{ fontSize: "var(--fs-md)" }}
          title={resolvedTitle || t("app.title")}
        >
          {resolvedTitle || t("app.title")}
        </span>
        {pinnedOnTop && (
          <span
            className="px-1 py-0.2 rounded-[2px] font-mono font-bold bg-[var(--primary)]/20 text-[var(--primary)] border border-[var(--primary)]/50 shrink-0"
            style={{ fontSize: "calc(9px * var(--font-scale, 1))" }}
          >
            {t("controls.pinShort")}
          </span>
        )}
      </div>
      <div className="no-drag flex items-center h-full shrink-0">
        <div className="flex items-center px-1.5 h-full">
          <WindowPinButton
            compact
            pinned={pinnedOnTop}
            onToggle={() => void togglePin()}
            title={pinnedOnTop ? t("shell.unpin") : t("shell.pin")}
          />
        </div>
        <button
          type="button"
          title={t("shell.minimize")}
          onClick={minimize}
          className="h-full w-10 flex items-center justify-center cursor-default text-[var(--text-primary)] hover:bg-[var(--bg-hover)] transition-colors"
        >
          <RhineIcon name="minus" size={14} />
        </button>
        <button
          type="button"
          title={maximized ? t("shell.restore") : t("shell.maximize")}
          onClick={() => void toggleMaximize()}
          className="h-full w-10 flex items-center justify-center cursor-default text-[var(--text-primary)] hover:bg-[var(--bg-hover)] transition-colors"
        >
          <RhineIcon name={maximized ? "copy" : "square"} size={12} />
        </button>
        <button
          type="button"
          title={t("shell.close")}
          onClick={closeWin}
          className="h-full w-10 flex items-center justify-center cursor-default text-[var(--text-primary)] hover:bg-[var(--accent-red)] hover:text-white transition-colors"
        >
          <RhineIcon name="x" size={14} />
        </button>
      </div>
    </header>
  );
};
