/**
 * 莱茵主题自定义下拉选择器：替代原生 <select>，统一使用 CSS 变量与键盘/外部点击关闭交互。
 */

import React, { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { RhineIcon } from "./RhineIcon";

export interface RhineSelectOption {
  value: string;
  label: string;
  disabled?: boolean;
}

export interface RhineSelectProps {
  value: string;
  onChange: (value: string) => void;
  options: RhineSelectOption[];
  size?: "compact" | "default";
  className?: string;
  menuClassName?: string;
  placeholder?: string;
  ariaLabel?: string;
  disabled?: boolean;
}

/**
 * 渲染莱茵主题下拉选择框。
 * @param props 选择值、选项列表、尺寸与无障碍标签等配置。
 */
export const RhineSelect: React.FC<RhineSelectProps> = ({
  value,
  onChange,
  options,
  size = "default",
  className = "",
  menuClassName = "",
  placeholder = "请选择",
  ariaLabel,
  disabled = false,
}) => {
  const [open, setOpen] = useState(false);
  const [menuStyle, setMenuStyle] = useState<React.CSSProperties>({
    position: "fixed",
    visibility: "hidden",
    zIndex: 9999,
    pointerEvents: "auto",
  });
  const rootRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const listboxId = useId();

  const selectedOption = options.find((opt) => opt.value === value);

  const portalTarget =
    (triggerRef.current?.closest('[role="dialog"]') as HTMLElement | null) ??
    (typeof document !== "undefined" ? document.body : null);

  const updateMenuPosition = useCallback(() => {
    const trigger = triggerRef.current;
    if (!trigger) return;
    const rect = trigger.getBoundingClientRect();
    const host = (trigger.closest('[role="dialog"]') as HTMLElement | null) ?? document.body;
    const isDialogHost = host !== document.body;
    const hostRect = isDialogHost ? host.getBoundingClientRect() : null;
    const viewportW = window.innerWidth;
    const viewportH = window.innerHeight;
    const gap = 4;
    const maxPreferred = 260;
    const estHeight = Math.min(maxPreferred, Math.max(44, options.length * 28 + 10));
    const spaceBelow = viewportH - rect.bottom - gap - 8;
    const spaceAbove = rect.top - gap - 8;
    const openUp = spaceBelow < estHeight && spaceAbove > spaceBelow;
    const maxH = Math.max(88, Math.min(maxPreferred, openUp ? spaceAbove : spaceBelow));
    const minW = Math.max(rect.width, 96);
    const maxW = Math.min(320, viewportW - 16);
    const clampedLeft = Math.max(8, Math.min(rect.left, viewportW - Math.min(minW, maxW) - 8));

    setMenuStyle({
      position: "fixed",
      left: hostRect ? clampedLeft - hostRect.left : clampedLeft,
      minWidth: minW,
      maxWidth: maxW,
      maxHeight: maxH,
      zIndex: 9999,
      visibility: "visible",
      pointerEvents: "auto",
      ...(openUp
        ? { bottom: (hostRect ? hostRect.bottom : viewportH) - rect.top + gap }
        : { top: rect.bottom + gap - (hostRect ? hostRect.top : 0) }),
    });
  }, [options.length]);

  useLayoutEffect(() => {
    if (open) updateMenuPosition();
  }, [open, updateMenuPosition]);

  useEffect(() => {
    if (!open) return;
    const onDocMouseDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (
        rootRef.current &&
        !rootRef.current.contains(target) &&
        (!menuRef.current || !menuRef.current.contains(target))
      ) {
        setOpen(false);
      }
    };
    const onDocKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation();
        setOpen(false);
      }
    };
    const onScrollOrResize = (e: Event) => {
      if (menuRef.current && e.target instanceof Node && menuRef.current.contains(e.target)) {
        return;
      }
      updateMenuPosition();
    };
    document.addEventListener("mousedown", onDocMouseDown);
    document.addEventListener("keydown", onDocKeyDown, true);
    window.addEventListener("resize", onScrollOrResize);
    window.addEventListener("scroll", onScrollOrResize, true);
    return () => {
      document.removeEventListener("mousedown", onDocMouseDown);
      document.removeEventListener("keydown", onDocKeyDown, true);
      window.removeEventListener("resize", onScrollOrResize);
      window.removeEventListener("scroll", onScrollOrResize, true);
    };
  }, [open, updateMenuPosition]);

  const sizeCls =
    size === "compact"
      ? "h-[24px] px-1.5 text-[11px]"
      : "h-[28px] px-2 text-[12px]";

  return (
    <div ref={rootRef} className={`relative inline-flex ${className}`}>
      <button
        ref={triggerRef}
        type="button"
        role="combobox"
        aria-label={ariaLabel}
        aria-expanded={open}
        aria-haspopup="listbox"
        aria-controls={listboxId}
        disabled={disabled}
        onClick={() => {
          if (!disabled) setOpen((v) => !v);
        }}
        className={`w-full inline-flex items-center justify-between gap-1.5 bg-[var(--bg-surface-light)] border rounded-[2px] text-[var(--text-primary)] outline-none transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed ${sizeCls} ${
          open
            ? "border-[var(--primary)]"
            : "border-[var(--border)] hover:border-[var(--primary)]/60"
        }`}
      >
        <span
          className={`truncate ${
            selectedOption ? "text-[var(--text-primary)]" : "text-[var(--text-secondary)]"
          }`}
        >
          {selectedOption ? selectedOption.label : placeholder}
        </span>
        <RhineIcon
          name={open ? "caret-up" : "caret-down"}
          size={size === "compact" ? 10 : 12}
          className="shrink-0 text-[var(--text-secondary)]"
        />
      </button>

      {open &&
        createPortal(
          <div
            ref={menuRef}
            id={listboxId}
            role="listbox"
            style={menuStyle}
            className={`w-max overflow-y-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl py-0.5 ${menuClassName}`}
          >
            {options.length === 0 ? (
              <div className="px-2.5 py-1.5 text-[11px] text-[var(--text-secondary)]">
                无可用选项
              </div>
            ) : (
              options.map((opt) => {
                const selected = opt.value === value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    role="option"
                    aria-selected={selected}
                    disabled={opt.disabled}
                    onClick={() => {
                      if (opt.disabled) return;
                      onChange(opt.value);
                      setOpen(false);
                    }}
                    className={`w-full text-left px-2.5 py-1 text-[11px] truncate transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed ${
                      selected
                        ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                        : "text-[var(--text-primary)] hover:bg-[var(--bg-hover)]"
                    }`}
                  >
                    {opt.label}
                  </button>
                );
              })
            )}
          </div>,
          portalTarget ?? document.body
        )}
    </div>
  );
};
