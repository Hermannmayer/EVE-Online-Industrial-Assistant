/**
 * 基于 Radix UI Dialog 的莱茵主题统一模态对话框骨架。
 * 支持底部 error 错误提示槽与 defaultReject 危险操作取消焦点保护。
 */

import React, { useEffect, useRef, useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { useTranslation } from "react-i18next";
import { safeStorageGet, safeStorageSet } from "../../lib/safeStorage";
import { RhineIcon } from "./RhineIcon";

const DIALOG_SIZES_KEY = "rhine_dialog_sizes";
const DIALOG_SIZES_MAX_ENTRIES = 40;

function normalizeDialogSizeKey(raw: string): string {
  return raw.replace(/（[^）]*）/g, "").replace(/\([^)]*\)/g, "").trim() || "default";
}

function readSavedDialogSize(
  key: string,
  minWidth: number,
  minHeight: number
): { width: number; height: number } | null {
  try {
    const raw = safeStorageGet(DIALOG_SIZES_KEY);
    if (!raw) return null;
    const map = JSON.parse(raw) as Record<string, { width?: number; height?: number }>;
    const entry = map?.[key];
    if (!entry || typeof entry.width !== "number" || typeof entry.height !== "number") return null;
    const maxW = Math.max(minWidth, Math.floor(window.innerWidth * 0.96));
    const maxH = Math.max(minHeight, Math.floor(window.innerHeight * 0.92));
    return {
      width: Math.min(maxW, Math.max(minWidth, Math.round(entry.width))),
      height: Math.min(maxH, Math.max(minHeight, Math.round(entry.height))),
    };
  } catch {
    return null;
  }
}

function writeSavedDialogSize(key: string, width: number, height: number): void {
  try {
    const raw = safeStorageGet(DIALOG_SIZES_KEY);
    const map = raw ? (JSON.parse(raw) as Record<string, { width: number; height: number }>) : {};
    if (key in map) delete map[key];
    map[key] = { width: Math.round(width), height: Math.round(height) };
    const keys = Object.keys(map);
    if (keys.length > DIALOG_SIZES_MAX_ENTRIES) {
      keys.slice(0, keys.length - DIALOG_SIZES_MAX_ENTRIES).forEach((k) => delete map[k]);
    }
    safeStorageSet(DIALOG_SIZES_KEY, JSON.stringify(map));
  } catch {
    // ignore storage quota errors
  }
}

interface RhineDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  subtitle?: string;
  sizeKey?: string;
  width?: number | string;
  height?: number | string;
  resizable?: boolean;
  minWidth?: number;
  minHeight?: number;
  bodyClassName?: string;
  error?: string;
  defaultReject?: boolean;
  footer?: React.ReactNode;
  children: React.ReactNode;
}

export const RhineDialog: React.FC<RhineDialogProps> = ({
  open,
  onOpenChange,
  title,
  subtitle,
  sizeKey,
  width = 760,
  height = "auto",
  resizable = true,
  minWidth = 420,
  minHeight = 260,
  bodyClassName = "flex-1 min-h-0 overflow-auto p-4",
  error,
  defaultReject = false,
  footer,
  children,
}) => {
  const { t } = useTranslation();
  const contentRef = useRef<HTMLDivElement>(null);
  const [maximized, setMaximized] = useState(false);
  const [customSize, setCustomSize] = useState<{ width: number; height: number } | null>(null);
  const resolvedSizeKey = normalizeDialogSizeKey(sizeKey ?? title);

  useEffect(() => {
    if (open && resizable) {
      setCustomSize(readSavedDialogSize(resolvedSizeKey, minWidth, minHeight));
    } else if (!open) {
      setMaximized(false);
    }
  }, [open, resizable, resolvedSizeKey, minWidth, minHeight]);

  const resizeCleanupRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    return () => {
      resizeCleanupRef.current?.();
      resizeCleanupRef.current = null;
    };
  }, []);

  const startResize = (dir: "e" | "s" | "se", e: React.PointerEvent) => {
    if (!resizable || !contentRef.current) return;
    e.preventDefault();
    e.stopPropagation();
    resizeCleanupRef.current?.();
    const rect = contentRef.current.getBoundingClientRect();
    const startX = e.clientX;
    const startY = e.clientY;
    const startW = rect.width;
    const startH = rect.height;
    let latestW = startW;
    let latestH = startH;
    setMaximized(false);

    const onMove = (ev: PointerEvent) => {
      const dx = ev.clientX - startX;
      const dy = ev.clientY - startY;
      const maxW = Math.max(minWidth, Math.floor(window.innerWidth * 0.96));
      const maxH = Math.max(minHeight, Math.floor(window.innerHeight * 0.92));
      latestW = dir === "s" ? startW : Math.min(maxW, Math.max(minWidth, Math.round(startW + dx * 2)));
      latestH = dir === "e" ? startH : Math.min(maxH, Math.max(minHeight, Math.round(startH + dy * 2)));
      setCustomSize({ width: latestW, height: latestH });
    };

    const cleanup = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      resizeCleanupRef.current = null;
    };

    const onUp = () => {
      cleanup();
      writeSavedDialogSize(resolvedSizeKey, latestW, latestH);
    };

    resizeCleanupRef.current = cleanup;
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  };

  const handleOpenAutoFocus = (event: Event) => {
    if (!defaultReject || !contentRef.current) return;
    const cancelBtn = contentRef.current.querySelector<HTMLButtonElement>("[data-rhine-cancel]");
    if (cancelBtn) {
      event.preventDefault();
      cancelBtn.focus();
    }
  };

  const contentStyle: React.CSSProperties = maximized
    ? { width: "94vw", height: "88vh" }
    : customSize
    ? { width: customSize.width, height: customSize.height }
    : { width, height };

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/55 backdrop-blur-[2px]" />
        <Dialog.Content
          ref={contentRef}
          onOpenAutoFocus={handleOpenAutoFocus}
          className="fixed z-50 top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] shadow-2xl flex flex-col max-w-[96vw] max-h-[92vh] rhine-frame outline-none"
          style={contentStyle}
        >
          <div className="rhine-scanbar w-full shrink-0" />
          <div
            className="flex items-center justify-between px-4 py-2.5 bg-[var(--bg-surface)] border-b border-[var(--border)] shrink-0 select-none"
            onDoubleClick={() => resizable && setMaximized((m) => !m)}
          >
            <div className="flex items-center gap-2 min-w-0">
              <span className="inline-block w-2 h-2 bg-[var(--primary)] shrink-0" />
              <Dialog.Title
                className="font-semibold text-[var(--text-bright)] truncate"
                style={{ fontSize: "var(--fs-md)" }}
              >
                {title}
              </Dialog.Title>
              {subtitle && (
                <span
                  className="text-[var(--text-secondary)] truncate"
                  style={{ fontSize: "var(--fs-sm)" }}
                >
                  {subtitle}
                </span>
              )}
            </div>
            <div className="flex items-center gap-1 shrink-0">
              {resizable && (
                <button
                  type="button"
                  onClick={() => setMaximized((m) => !m)}
                  className="p-1 text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:bg-[var(--bg-hover)] rounded-[2px] cursor-pointer"
                  aria-label={maximized ? t("common.dialog.restoreSize") : t("shell.maximize")}
                  title={maximized ? t("common.dialog.restoreSize") : t("shell.maximize")}
                >
                  {maximized ? (
                    <svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
                      <rect x="2.5" y="5.5" width="8" height="8" rx="0.5" />
                      <path d="M5.5 5.5V3a.5.5 0 0 1 .5-.5h7a.5.5 0 0 1 .5.5v7a.5.5 0 0 1-.5.5h-2.5" />
                    </svg>
                  ) : (
                    <svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
                      <rect x="2.5" y="2.5" width="11" height="11" rx="0.5" />
                    </svg>
                  )}
                </button>
              )}
              <Dialog.Close asChild>
                <button
                  type="button"
                  data-rhine-dialog-close=""
                  className="p-1 text-[var(--text-secondary)] hover:text-[var(--accent-red)] hover:bg-[var(--bg-hover)] rounded-[2px] cursor-pointer"
                  aria-label={t("shell.close")}
                >
                  <RhineIcon name="x" size={14} />
                </button>
              </Dialog.Close>
            </div>
          </div>
          <div className={bodyClassName}>{children}</div>
          {error && (
            <div
              role="alert"
              className="px-4 py-1.5 text-[var(--accent-red)] break-words shrink-0 bg-[var(--bg-dark)]"
              style={{ fontSize: "var(--fs-base)" }}
            >
              {error}
            </div>
          )}
          {footer && (
            <div className="flex items-center justify-end gap-2 px-4 py-2.5 bg-[var(--bg-surface)] border-t border-[var(--border)]/80 shrink-0">
              {footer}
            </div>
          )}
          {resizable && !maximized && (
            <>
              <div
                onPointerDown={(e) => startResize("e", e)}
                className="absolute top-0 right-0 bottom-3 w-1.5 cursor-ew-resize hover:bg-[var(--primary)]/30 transition-colors"
                aria-hidden="true"
              />
              <div
                onPointerDown={(e) => startResize("s", e)}
                className="absolute left-0 right-3 bottom-0 h-1.5 cursor-ns-resize hover:bg-[var(--primary)]/30 transition-colors"
                aria-hidden="true"
              />
              <div
                onPointerDown={(e) => startResize("se", e)}
                title={t("common.dialog.resizeHint")}
                className="absolute right-0 bottom-0 w-3.5 h-3.5 cursor-nwse-resize flex items-end justify-end p-0.5 text-[var(--text-secondary)]/70 hover:text-[var(--primary)]"
                aria-hidden="true"
              >
                <svg width="9" height="9" viewBox="0 0 10 10" fill="none" stroke="currentColor" strokeWidth="1.2">
                  <path d="M9 1L1 9M9 5L5 9" />
                </svg>
              </div>
            </>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
};
