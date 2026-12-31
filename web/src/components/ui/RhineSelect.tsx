/**
 * Rhine-themed custom select dropdown with lightweight closed trigger and lazily mounted portal menu.
 */

import React, { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import i18n from "../../i18n";

export type RhineSelectDot = "highsec" | "lowsec" | "nullsec" | "warn" | "error";

const DOT_COLOR_MAP: Record<RhineSelectDot, string> = {
  highsec: "bg-emerald-500",
  lowsec: "bg-amber-400",
  nullsec: "bg-rose-500",
  warn: "bg-amber-400",
  error: "bg-red-500",
};

export interface RhineSelectOption {
  value: string;
  label: string;
  disabled?: boolean;
  group?: string;
  badgeDot?: RhineSelectDot;
  subtitle?: string;
  searchText?: string;
}

export interface RhineSelectProps {
  value: string;
  onChange: (value: string) => void;
  options: RhineSelectOption[];
  size?: "xs" | "compact" | "default";
  className?: string;
  menuClassName?: string;
  placeholder?: string;
  ariaLabel?: string;
  title?: string;
  id?: string;
  disabled?: boolean;
  stopPropagation?: boolean;
  searchable?: boolean;
  searchPlaceholder?: string;
  triggerLabel?: string;
  "data-testid"?: string;
}

function findNextEnabledIndex(options: RhineSelectOption[], start: number, step: 1 | -1): number {
  const len = options.length;
  if (len === 0) return -1;
  let idx = start;
  for (let i = 0; i < len; i += 1) {
    idx = (idx + step + len) % len;
    if (!options[idx]?.disabled) return idx;
  }
  return -1;
}

interface RhineSelectMenuProps {
  listboxId: string;
  options: RhineSelectOption[];
  value: string;
  size: "xs" | "compact" | "default";
  activeIndex: number;
  setActiveIndex: React.Dispatch<React.SetStateAction<number>>;
  rootRef: React.RefObject<HTMLDivElement | null>;
  triggerRef: React.RefObject<HTMLButtonElement | null>;
  menuClassName: string;
  stopPropagation: boolean;
  searchable: boolean;
  searchPlaceholder?: string;
  onSelect: (val: string) => void;
  onClose: (restoreFocus: boolean) => void;
}

const RhineSelectMenu: React.FC<RhineSelectMenuProps> = ({
  listboxId,
  options,
  value,
  size,
  activeIndex,
  setActiveIndex,
  rootRef,
  triggerRef,
  menuClassName,
  stopPropagation,
  searchable,
  searchPlaceholder,
  onSelect,
  onClose,
}) => {
  const menuRef = useRef<HTMLDivElement | null>(null);
  const optionRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const [query, setQuery] = useState("");
  const [menuStyle, setMenuStyle] = useState<React.CSSProperties>({
    position: "fixed",
    visibility: "hidden",
    zIndex: 9999,
    pointerEvents: "auto",
  });

  const filteredOptions = useMemo(() => {
    const kw = query.trim().toLowerCase();
    if (!kw) return options;
    return options.filter((opt) => {
      const hay = `${opt.label} ${opt.subtitle ?? ""} ${opt.searchText ?? ""} ${opt.value}`.toLowerCase();
      return hay.includes(kw);
    });
  }, [options, query]);

  const hasRichRows = useMemo(
    () => searchable || options.some((o) => Boolean(o.subtitle)),
    [options, searchable]
  );

  const groupedRows = useMemo(() => {
    const rows: Array<{ kind: "group"; label: string } | { kind: "option"; opt: RhineSelectOption; index: number }> = [];
    let lastGroup: string | undefined;
    filteredOptions.forEach((opt, index) => {
      if (opt.group && opt.group !== lastGroup) {
        rows.push({ kind: "group", label: opt.group });
        lastGroup = opt.group;
      }
      rows.push({ kind: "option", opt, index });
    });
    return rows;
  }, [filteredOptions]);

  const portalTarget = useMemo(() => {
    if (typeof document === "undefined") return null;
    return (triggerRef.current?.closest('[role="dialog"]') as HTMLElement | null) ?? document.body;
  }, [triggerRef]);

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
    const estHeight = Math.min(maxPreferred, Math.max(44, groupedRows.length * 28 + 10));
    const spaceBelow = viewportH - rect.bottom - gap - 8;
    const spaceAbove = rect.top - gap - 8;
    const openUp = spaceBelow < estHeight && spaceAbove > spaceBelow;
    const maxH = Math.max(88, Math.min(maxPreferred, openUp ? spaceAbove : spaceBelow));
    const minW = Math.max(rect.width, hasRichRows ? 260 : 96);
    const maxW = Math.min(340, viewportW - 16);
    const boundLeft = hostRect ? Math.max(8, hostRect.left + 8) : 8;
    const boundRight = hostRect ? Math.min(viewportW - 8, hostRect.right - 8) : viewportW - 8;
    const allowedMaxW = Math.min(maxW, Math.max(minW, boundRight - boundLeft));
    const measuredW = menuRef.current ? Math.ceil(menuRef.current.scrollWidth) + 2 : minW;
    const targetW = Math.min(allowedMaxW, Math.max(minW, measuredW));
    const preferredLeft = rect.left + targetW > boundRight ? rect.right - targetW : rect.left;
    const clampedLeft = Math.max(boundLeft, Math.min(preferredLeft, Math.max(boundLeft, boundRight - targetW)));

    setMenuStyle({
      position: "fixed",
      left: hostRect ? clampedLeft - hostRect.left : clampedLeft,
      minWidth: minW,
      maxWidth: allowedMaxW,
      maxHeight: maxH,
      zIndex: 9999,
      visibility: "visible",
      pointerEvents: "auto",
      ...(openUp
        ? { bottom: (hostRect ? hostRect.bottom : viewportH) - rect.top + gap }
        : { top: rect.bottom + gap - (hostRect ? hostRect.top : 0) }),
    });
  }, [groupedRows.length, triggerRef]);

  useLayoutEffect(() => {
    updateMenuPosition();
  }, [updateMenuPosition]);

  useEffect(() => {
    if (activeIndex >= 0) {
      optionRefs.current[activeIndex]?.scrollIntoView?.({ block: "nearest" });
    }
  }, [activeIndex]);

  useEffect(() => {
    const onDocMouseDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (
        rootRef.current &&
        !rootRef.current.contains(target) &&
        (!menuRef.current || !menuRef.current.contains(target))
      ) {
        onClose(false);
      }
    };
    const onDocKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation();
        onClose(true);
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
  }, [onClose, rootRef, updateMenuPosition]);

  const optionCls = size === "default" ? "px-2.5 py-1.5" : "px-2.5 py-1";

  return createPortal(
    <div
      ref={menuRef}
      id={listboxId}
      role="listbox"
      style={{
        ...menuStyle,
        fontSize: size === "default" ? "var(--fs-base)" : "var(--fs-sm)",
        boxShadow: "var(--surface-highlight), var(--shadow-popover)",
      }}
      onClick={stopPropagation ? (e) => e.stopPropagation() : undefined}
      onMouseDown={stopPropagation ? (e) => e.stopPropagation() : undefined}
      className={`w-max overflow-y-auto bg-[var(--bg-elevated)] border border-[var(--border-strong)] rounded-[var(--radius-panel)] py-0.5 ${menuClassName}`}
    >
      {searchable && (
        <div className="px-2 pt-1 pb-1.5 border-b border-[var(--border)] sticky top-0 bg-[var(--bg-elevated)] z-10">
          <input
            type="text"
            value={query}
            autoFocus
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.stopPropagation()}
            placeholder={searchPlaceholder ?? i18n.t("common.select.searchPlaceholder")}
            className="w-full h-[24px] px-2 text-[11px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
          />
        </div>
      )}
      {filteredOptions.length === 0 ? (
        <div className={`${optionCls} text-[var(--text-secondary)]`}>
          {i18n.t("common.select.empty")}
        </div>
      ) : (
        groupedRows.map((row, rowIdx) => {
          if (row.kind === "group") {
            return (
              <div
                key={`g-${rowIdx}-${row.label}`}
                style={{ fontSize: "var(--fs-xs)" }}
                className="px-2.5 pt-1.5 pb-0.5 font-semibold tracking-wide text-[var(--text-secondary)] select-none"
              >
                {row.label}
              </div>
            );
          }
          const { opt, index } = row;
          const selected = opt.value === value;
          const highlighted = index === activeIndex && !opt.disabled;
          return (
            <button
              key={`${opt.group ?? ""}:${opt.value}`}
              ref={(el) => {
                optionRefs.current[index] = el;
              }}
              type="button"
              role="option"
              aria-selected={selected}
              disabled={opt.disabled}
              onMouseEnter={() => {
                if (!opt.disabled) setActiveIndex(index);
              }}
              onClick={() => {
                if (opt.disabled) return;
                onSelect(opt.value);
              }}
              className={`w-full text-left ${optionCls} cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed ${
                selected
                  ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                  : highlighted
                  ? "bg-[var(--bg-hover)] text-[var(--text-bright)]"
                  : "text-[var(--text-primary)] hover:bg-[var(--bg-hover)]"
              }`}
            >
              <span className="flex items-center gap-1.5 min-w-0">
                {opt.badgeDot && (
                  <span className={`inline-block w-1.5 h-1.5 rounded-full shrink-0 ${DOT_COLOR_MAP[opt.badgeDot]}`} />
                )}
                <span className="truncate">{opt.label}</span>
              </span>
              {opt.subtitle && (
                <div className={`text-[10px] truncate pl-3 ${selected ? "opacity-85" : "text-[var(--text-secondary)]"}`}>
                  {opt.subtitle}
                </div>
              )}
            </button>
          );
        })
      )}
    </div>,
    portalTarget ?? document.body
  );
};

/**
 * Render a Rhine-themed select combobox; keeps closed state ultra-light for dense virtualized tables.
 */
export const RhineSelect: React.FC<RhineSelectProps> = ({
  value,
  onChange,
  options,
  size = "default",
  className = "",
  menuClassName = "",
  placeholder,
  ariaLabel,
  title,
  id,
  disabled = false,
  stopPropagation = false,
  searchable = false,
  searchPlaceholder,
  triggerLabel,
  "data-testid": dataTestId,
}) => {
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const listboxId = useId();

  const selectedIndex = options.findIndex((opt) => opt.value === value);
  const selectedOption = selectedIndex >= 0 ? options[selectedIndex] : undefined;
  const resolvedPlaceholder = placeholder ?? i18n.t("common.select.placeholder");

  const openMenu = useCallback(() => {
    if (disabled) return;
    const initial =
      selectedIndex >= 0 && !options[selectedIndex]?.disabled
        ? selectedIndex
        : findNextEnabledIndex(options, -1, 1);
    setActiveIndex(initial);
    setOpen(true);
  }, [disabled, options, selectedIndex]);

  const closeMenu = useCallback((restoreFocus = false) => {
    setOpen(false);
    setActiveIndex(-1);
    if (restoreFocus) {
      triggerRef.current?.focus();
    }
  }, []);

  const handleSelect = useCallback(
    (val: string) => {
      onChange(val);
      closeMenu(true);
    },
    [closeMenu, onChange]
  );

  const handleKeyDown = (e: React.KeyboardEvent<HTMLButtonElement>) => {
    if (stopPropagation) e.stopPropagation();
    if (disabled) return;

    if (!open) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp" || e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        openMenu();
      }
      return;
    }

    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActiveIndex((prev) => findNextEnabledIndex(options, prev, 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActiveIndex((prev) => findNextEnabledIndex(options, prev < 0 ? 0 : prev, -1));
    } else if (e.key === "Home") {
      e.preventDefault();
      setActiveIndex(findNextEnabledIndex(options, -1, 1));
    } else if (e.key === "End") {
      e.preventDefault();
      setActiveIndex(findNextEnabledIndex(options, options.length, -1));
    } else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      const target = activeIndex >= 0 ? options[activeIndex] : undefined;
      if (target && !target.disabled) {
        handleSelect(target.value);
      }
    } else if (e.key === "Tab") {
      closeMenu(false);
    }
  };

  const sizeCls =
    size === "xs"
      ? "h-[24px] px-1.5"
      : size === "compact"
      ? "h-[26px] px-2"
      : "h-[28px] px-2.5";
  const arrowSize = size === "default" ? 12 : 10;

  return (
    <div
      ref={rootRef}
      className={`relative inline-flex min-w-0 ${className}`}
      onClick={stopPropagation ? (e) => e.stopPropagation() : undefined}
      onMouseDown={stopPropagation ? (e) => e.stopPropagation() : undefined}
    >
      <button
        ref={triggerRef}
        id={id}
        data-testid={dataTestId}
        type="button"
        role="combobox"
        aria-label={ariaLabel}
        aria-expanded={open}
        aria-haspopup="listbox"
        aria-controls={open ? listboxId : undefined}
        title={title}
        disabled={disabled}
        onClick={(e) => {
          if (stopPropagation) e.stopPropagation();
          if (disabled) return;
          if (open) closeMenu(false);
          else openMenu();
        }}
        onKeyDown={handleKeyDown}
        className={`w-full min-w-0 inline-flex items-center justify-between gap-1.5 bg-[var(--bg-surface-light)] border rounded-[2px] text-[var(--text-primary)] outline-none cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed ${sizeCls} ${
          open ? "border-[var(--primary)]" : "border-[var(--border)] hover:border-[var(--primary)]/60"
        }`}
      >
        <span
          className={`flex items-center gap-1.5 min-w-0 truncate ${
            selectedOption ? "text-[var(--text-primary)]" : "text-[var(--text-secondary)]"
          }`}
        >
          {selectedOption?.badgeDot && (
            <span className={`inline-block w-1.5 h-1.5 rounded-full shrink-0 ${DOT_COLOR_MAP[selectedOption.badgeDot]}`} />
          )}
          <span className="truncate">{triggerLabel ?? (selectedOption ? selectedOption.label : resolvedPlaceholder)}</span>
        </span>
        <svg
          aria-hidden="true"
          viewBox="0 0 12 12"
          width={arrowSize}
          height={arrowSize}
          fill="none"
          className={`shrink-0 text-[var(--text-secondary)] ${open ? "rotate-180" : ""}`}
        >
          <path
            d="M2.5 4.5L6 8L9.5 4.5"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </button>

      {open && (
        <RhineSelectMenu
          listboxId={listboxId}
          options={options}
          value={value}
          size={size}
          activeIndex={activeIndex}
          setActiveIndex={setActiveIndex}
          rootRef={rootRef}
          triggerRef={triggerRef}
          menuClassName={menuClassName}
          stopPropagation={stopPropagation}
          searchable={searchable}
          searchPlaceholder={searchPlaceholder}
          onSelect={handleSelect}
          onClose={closeMenu}
        />
      )}
    </div>
  );
};
