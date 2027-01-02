/**
 * Unified Rhine tab bar supporting full-width page tabs and inset segmented tabs.
 */

import React, { useRef, useState, useTransition } from "react";
import { RhineIcon } from "./RhineIcon";

export interface RhineTabItem<T extends string = string> {
  key: T;
  label: React.ReactNode;
  subtitle?: React.ReactNode;
  icon?: string;
  badge?: React.ReactNode;
  title?: string;
  disabled?: boolean;
}

export interface RhineTabsProps<T extends string = string> {
  items: ReadonlyArray<RhineTabItem<T>>;
  value: T;
  onChange: (key: T) => void;
  variant?: "page" | "segmented";
  ariaLabel?: string;
  className?: string;
}

/**
 * Render a full-width tablist with instant active feedback, non-blocking transition, and arrow-key navigation.
 */
export function RhineTabs<T extends string = string>({
  items,
  value,
  onChange,
  variant = "page",
  ariaLabel,
  className = "",
}: RhineTabsProps<T>): React.ReactElement {
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const [isPending, startTransition] = useTransition();
  const [pendingKey, setPendingKey] = useState<T | null>(null);
  const effectiveValue = isPending && pendingKey !== null ? pendingKey : value;

  const selectTab = (key: T) => {
    if (key === value) return;
    setPendingKey(key);
    startTransition(() => {
      onChange(key);
    });
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLButtonElement>, index: number) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight" && e.key !== "Home" && e.key !== "End") {
      return;
    }
    const enabledIndices = items
      .map((item, idx) => (item.disabled ? -1 : idx))
      .filter((idx) => idx >= 0);
    if (enabledIndices.length === 0) return;

    let nextIndex = index;
    if (e.key === "Home") {
      nextIndex = enabledIndices[0];
    } else if (e.key === "End") {
      nextIndex = enabledIndices[enabledIndices.length - 1];
    } else {
      const pos = enabledIndices.indexOf(index);
      const step = e.key === "ArrowRight" ? 1 : -1;
      const wrapped = (Math.max(pos, 0) + step + enabledIndices.length) % enabledIndices.length;
      nextIndex = enabledIndices[wrapped];
    }

    if (nextIndex !== index) {
      e.preventDefault();
      selectTab(items[nextIndex].key);
      tabRefs.current[nextIndex]?.focus();
    }
  };

  const isPage = variant === "page";
  const containerCls = isPage
    ? "w-full flex items-stretch overflow-x-auto overflow-y-hidden border-b border-[var(--border)] bg-[var(--bg-surface)] shrink-0"
    : "w-full flex items-stretch overflow-x-auto overflow-y-hidden gap-0.5 p-0.5 rounded-[var(--radius-panel)] bg-[var(--bg-surface-light)] border border-[var(--border)] shrink-0";

  return (
    <div role="tablist" aria-orientation="horizontal" aria-label={ariaLabel} className={`${containerCls} ${className}`}>
      {items.map((item, index) => {
        const active = item.key === effectiveValue;
        const tabCls = isPage
          ? `flex-1 min-w-fit shrink-0 flex items-center justify-center gap-1.5 px-3 py-2 border-b-2 transition-colors cursor-pointer whitespace-nowrap disabled:opacity-45 disabled:cursor-not-allowed ${
              active
                ? "border-[var(--primary)] bg-[var(--bg-surface-light)]/55 text-[var(--text-bright)] font-semibold"
                : "border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)]/45"
            }`
          : `flex-1 min-w-fit shrink-0 relative flex items-center justify-center gap-1.5 h-8 px-2.5 rounded-[var(--radius-control)] transition-colors cursor-pointer whitespace-nowrap disabled:opacity-45 disabled:cursor-not-allowed ${
              active
                ? "bg-[var(--bg-elevated)] text-[var(--text-bright)] font-semibold border border-[var(--border)] shadow-xs before:content-[''] before:absolute before:inset-x-0 before:top-0 before:h-[2px] before:bg-[var(--primary)]"
                : "border border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)]/50"
            }`;

        return (
          <button
            key={item.key}
            ref={(el) => {
              tabRefs.current[index] = el;
            }}
            type="button"
            role="tab"
            aria-selected={active}
            tabIndex={active ? 0 : -1}
            disabled={item.disabled}
            title={item.title}
            style={{ fontSize: isPage ? "var(--fs-md)" : "var(--fs-base)" }}
            onClick={() => {
              if (!item.disabled) selectTab(item.key);
            }}
            onKeyDown={(e) => handleKeyDown(e, index)}
            className={tabCls}
          >
            {item.icon && <RhineIcon name={item.icon} size={isPage ? 14 : 13} className="shrink-0" />}
            {item.subtitle ? (
              <span className="flex flex-col items-center leading-tight min-w-0">
                <span className="flex items-center gap-1.5 max-w-full">
                  <span className="truncate">{item.label}</span>
                  {item.badge}
                </span>
                <span
                  style={{ fontSize: "var(--fs-xs)" }}
                  className={`font-normal truncate max-w-full ${
                    active ? "text-[var(--text-secondary)]" : "opacity-75"
                  }`}
                >
                  {item.subtitle}
                </span>
              </span>
            ) : (
              <>
                <span className="truncate">{item.label}</span>
                {item.badge}
              </>
            )}
          </button>
        );
      })}
    </div>
  );
}
