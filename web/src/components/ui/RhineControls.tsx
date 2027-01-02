/**
 * 莱茵基础交互控件集：RhineButton、RhineInput、RhineSearchField、RhineCard、RhineBadge、RhineSplitView。
 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useShellStore } from "../../stores/useShellStore";
import { isDesktopEnv, subscribeDesktopReady } from "../../lib/desktop";
import { RhineIcon } from "./RhineIcon";

export { HelpPopover, type HelpPopoverProps } from "./HelpPopover";
export { RhineSelect, type RhineSelectOption, type RhineSelectProps } from "./RhineSelect";
export { RhineTabs, type RhineTabItem, type RhineTabsProps } from "./RhineTabs";
export { ToolbarDivider } from "./ToolbarDivider";

/** 响应式检测当前是否运行在桌面壳环境中。 */
export function useIsDesktop(): boolean {
  const [desktop, setDesktop] = useState<boolean>(() => isDesktopEnv());
  useEffect(() => {
    if (isDesktopEnv()) {
      setDesktop(true);
      return;
    }
    return subscribeDesktopReady(() => setDesktop(true));
  }, []);
  return desktop;
}

export interface WindowPinButtonProps {
  pinned: boolean;
  onToggle: () => void;
  compact?: boolean;
  title?: string;
  className?: string;
}

/** 统一莱茵风格窗口置顶按钮，主窗标题栏与各独立工具窗共用。 */
export const WindowPinButton: React.FC<WindowPinButtonProps> = ({
  pinned,
  onToggle,
  compact = false,
  title,
  className = "",
}) => {
  const { t } = useTranslation();
  const resolvedTitle = title ?? (pinned ? t("controls.unpin") : t("controls.pin"));
  const stateCls = pinned
    ? "bg-[var(--primary)]/16 text-[var(--primary)] border border-[var(--primary)]/50 font-semibold"
    : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border border-[var(--border)] hover:text-[var(--text-bright)] hover:border-[var(--border-strong)]";
  const sizeCls = compact ? "min-h-[24px] h-6 px-2 gap-1" : "min-h-[26px] h-6 px-2.5 gap-1";
  return (
    <button
      type="button"
      onClick={onToggle}
      title={resolvedTitle}
      aria-pressed={pinned}
      style={{ fontSize: "var(--fs-sm)" }}
      className={`no-drag shrink-0 inline-flex items-center justify-center rounded-[var(--radius-control)] cursor-default transition-colors whitespace-nowrap ${sizeCls} ${stateCls} ${className}`}
    >
      <RhineIcon name="push-pin" size={compact ? 11 : 12} />
      <span>{compact ? (pinned ? t("controls.pinned") : t("controls.pinShort")) : pinned ? t("controls.pinned") : t("controls.pinShort")}</span>
    </button>
  );
};

interface RhineButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "default" | "primary" | "soft" | "danger" | "ghost";
  size?: "compact" | "default" | "large";
  icon?: string;
}

export const RhineButton: React.FC<RhineButtonProps> = ({
  variant = "default",
  size = "default",
  icon,
  children,
  className = "",
  style,
  ...rest
}) => {
  const pad =
    size === "compact" ? "min-h-[26px] px-2.5 py-0.5" : size === "large" ? "min-h-[34px] px-4 py-2" : "min-h-[28px] px-3 py-1";
  const fontSize =
    size === "compact" ? "var(--fs-sm)" : size === "large" ? "calc(14px * var(--font-scale, 1))" : "var(--fs-base)";
  const color =
    variant === "primary"
      ? "bg-[var(--primary)] text-[var(--text-on-primary)] border-[var(--primary)] hover:brightness-110 font-medium shadow-[inset_0_1px_0_rgba(255,255,255,0.22),0_1px_4px_rgba(0,0,0,0.28)]"
      : variant === "soft"
      ? "bg-[var(--primary)]/14 text-[var(--primary)] border-[var(--primary)]/40 hover:bg-[var(--primary)]/22 font-medium"
      : variant === "danger"
      ? "bg-[var(--bg-surface-light)] text-[var(--accent-red)] border-[var(--accent-red)]/50 hover:bg-[var(--accent-red)]/15"
      : variant === "ghost"
      ? "bg-transparent border-transparent text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:bg-[var(--bg-hover)]"
      : "bg-[var(--bg-surface-light)] text-[var(--text-primary)] border-[var(--border)] hover:bg-[var(--bg-hover)] hover:border-[var(--border-strong)]";
  return (
    <button
      type={rest.type ?? "button"}
      style={{ fontSize, ...style }}
      className={`no-drag inline-flex items-center justify-center gap-1.5 border rounded-[var(--radius-control)] transition-all duration-150 cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed active:scale-[0.98] whitespace-nowrap ${pad} ${color} ${className}`}
      {...rest}
    >
      {icon && <RhineIcon name={icon} size={size === "compact" ? 12 : 14} />}
      {children}
    </button>
  );
};

interface RhineInputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label?: string;
}

export const RhineInput: React.FC<RhineInputProps> = ({ label, className = "", style, ...rest }) => (
  <label
    className="inline-flex items-center gap-1.5 text-[var(--text-secondary)]"
    style={{ fontSize: "var(--fs-base)" }}
  >
    {label && <span className="shrink-0">{label}</span>}
    <input
      style={{ fontSize: "var(--fs-base)", ...style }}
      className={`bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[var(--text-primary)] outline-none focus:border-[var(--primary)] transition-colors ${className}`}
      {...rest}
    />
  </label>
);

interface RhineSearchFieldProps {
  value: string;
  onChange: (value: string) => void;
  onDebouncedChange?: (value: string) => void;
  onSubmit?: (value: string) => void;
  placeholder?: string;
  debounceMs?: number;
  className?: string;
  inputRef?: React.RefObject<HTMLInputElement | null>;
}

export const RhineSearchField: React.FC<RhineSearchFieldProps> = ({
  value,
  onChange,
  onDebouncedChange,
  onSubmit,
  placeholder,
  debounceMs = 200,
  className = "",
  inputRef,
}) => {
  const { t } = useTranslation();
  const timerRef = useRef<number | null>(null);
  const onDebouncedRef = useRef(onDebouncedChange);
  const mountedRef = useRef(false);
  const lastEmittedRef = useRef(value);

  useEffect(() => {
    onDebouncedRef.current = onDebouncedChange;
  }, [onDebouncedChange]);

  useEffect(() => {
    if (!mountedRef.current) {
      mountedRef.current = true;
      lastEmittedRef.current = value;
      return;
    }
    if (!onDebouncedRef.current) return;
    if (value === lastEmittedRef.current) return;
    if (timerRef.current) window.clearTimeout(timerRef.current);
    timerRef.current = window.setTimeout(() => {
      lastEmittedRef.current = value;
      onDebouncedRef.current?.(value);
    }, debounceMs);
    return () => {
      if (timerRef.current) window.clearTimeout(timerRef.current);
    };
  }, [value, debounceMs]);

  return (
    <div
      className={`relative inline-flex items-center bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] focus-within:border-[var(--primary)] transition-colors ${className}`}
    >
      <RhineIcon name="magnifying-glass" size={14} className="ml-2 text-[var(--text-secondary)]" />
      <input
        ref={inputRef}
        type="text"
        value={value}
        placeholder={placeholder ?? t("common.search.placeholder")}
        style={{ fontSize: "var(--fs-base)" }}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && onSubmit) {
            onSubmit(value);
          } else if (e.key === "Escape" && value) {
            e.stopPropagation();
            onChange("");
          }
        }}
        className="w-full bg-transparent px-2 py-1 text-[var(--text-primary)] outline-none placeholder:text-[var(--text-secondary)]/70"
      />
      {value && (
        <button
          type="button"
          onClick={() => onChange("")}
          className="mr-1.5 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
          aria-label={t("common.actions.clear")}
        >
          <RhineIcon name="x" size={12} />
        </button>
      )}
    </div>
  );
};

interface RhineCardProps {
  title?: string;
  extra?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  rhineFrame?: boolean;
}

export const RhineCard: React.FC<RhineCardProps> = ({ title, extra, children, className = "", rhineFrame = false }) => (
  <div
    style={{ boxShadow: "var(--surface-highlight), var(--shadow-panel)" }}
    className={`bg-[var(--bg-surface)]/92 border border-[var(--border)] rounded-[var(--radius-panel)] flex flex-col min-h-0 ${
      rhineFrame ? "rhine-frame" : ""
    } ${className}`}
  >
    {(title || extra) && (
      <div className="flex items-center justify-between gap-2 px-3 py-2 border-b border-[var(--border-subtle)] bg-[var(--bg-surface-light)]/50 shrink-0">
        <div
          className="flex items-center gap-1.5 min-w-0 flex-1 font-semibold tracking-wide text-[var(--text-secondary)]"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          <span className="inline-block w-1.5 h-1.5 rounded-full bg-[var(--primary)] shrink-0" />
          <span className="min-w-0 truncate" title={title}>
            {title}
          </span>
        </div>
        {extra && <div className="flex items-center gap-1.5 shrink-0">{extra}</div>}
      </div>
    )}
    <div className="flex-1 min-h-0">{children}</div>
  </div>
);

interface RhineBadgeProps {
  children: React.ReactNode;
  tone?: "primary" | "green" | "red" | "yellow" | "cyan" | "purple" | "neutral";
  dot?: boolean;
  className?: string;
}

export const RhineBadge: React.FC<RhineBadgeProps> = ({ children, tone = "neutral", dot = false, className = "" }) => {
  const toneCls: Record<string, string> = dot
    ? {
        primary: "border-transparent text-[var(--primary)] bg-[var(--primary)]/10",
        green: "border-transparent text-[var(--accent-green)] bg-[var(--accent-green)]/10",
        red: "border-transparent text-[var(--accent-red)] bg-[var(--accent-red)]/10",
        yellow: "border-transparent text-[var(--accent-yellow)] bg-[var(--accent-yellow)]/10",
        cyan: "border-transparent text-[var(--accent-cyan)] bg-[var(--accent-cyan)]/10",
        purple: "border-transparent text-[var(--accent-purple)] bg-[var(--accent-purple)]/10",
        neutral: "border-transparent text-[var(--text-secondary)] bg-[var(--bg-surface-light)]/80",
      }
    : {
        primary: "border-[var(--primary)]/40 text-[var(--primary)] bg-[var(--primary)]/10",
        green: "border-[var(--accent-green)]/40 text-[var(--accent-green)] bg-[var(--accent-green)]/10",
        red: "border-[var(--accent-red)]/40 text-[var(--accent-red)] bg-[var(--accent-red)]/10",
        yellow: "border-[var(--accent-yellow)]/40 text-[var(--accent-yellow)] bg-[var(--accent-yellow)]/10",
        cyan: "border-[var(--accent-cyan)]/40 text-[var(--accent-cyan)] bg-[var(--accent-cyan)]/10",
        purple: "border-[var(--accent-purple)]/40 text-[var(--accent-purple)] bg-[var(--accent-purple)]/10",
        neutral: "border-[var(--border)] text-[var(--text-secondary)] bg-[var(--bg-surface-light)]",
      };
  const dotColor: Record<string, string> = {
    primary: "bg-[var(--primary)]",
    green: "bg-[var(--accent-green)]",
    red: "bg-[var(--accent-red)]",
    yellow: "bg-[var(--accent-yellow)]",
    cyan: "bg-[var(--accent-cyan)]",
    purple: "bg-[var(--accent-purple)]",
    neutral: "bg-[var(--text-secondary)]",
  };
  return (
    <span
      style={{ fontSize: "var(--fs-sm)" }}
      className={`inline-flex items-center gap-1.5 px-1.5 py-0.5 border rounded-[var(--radius-control)] whitespace-nowrap ${toneCls[tone]} ${className}`}
    >
      {dot && <span aria-hidden="true" className={`w-1.5 h-1.5 rounded-full shrink-0 ${dotColor[tone]}`} />}
      {children}
    </span>
  );
};

interface RhineSplitViewProps {
  direction?: "horizontal" | "vertical";
  initialRatio?: number;
  persistKey?: string;
  minRatio?: number;
  maxRatio?: number;
  minFirstPx?: number;
  maxFirstPx?: number;
  first: React.ReactNode;
  second: React.ReactNode;
  className?: string;
}

export const RhineSplitView: React.FC<RhineSplitViewProps> = ({
  direction = "horizontal",
  initialRatio = 0.5,
  persistKey,
  minRatio = 0.18,
  maxRatio = 0.82,
  minFirstPx,
  maxFirstPx,
  first,
  second,
  className = "",
}) => {
  const { t } = useTranslation();
  const getUiLayout = useShellStore((s) => s.getUiLayout);
  const setUiLayout = useShellStore((s) => s.setUiLayout);
  const layoutKey = persistKey ? `split.${persistKey}` : "";
  const persistedVal = useShellStore((s) => (layoutKey ? s.uiLayout[layoutKey] : undefined));

  const clampRatio = useCallback(
    (raw: number, totalPx?: number) => {
      let lo = minRatio;
      let hi = maxRatio;
      if (totalPx && totalPx > 0) {
        if (typeof minFirstPx === "number" && minFirstPx > 0) {
          lo = Math.max(lo, minFirstPx / totalPx);
        }
        if (typeof maxFirstPx === "number" && maxFirstPx > 0) {
          hi = Math.min(hi, maxFirstPx / totalPx);
        }
      }
      if (lo > hi) return Math.min(Math.max(raw, minRatio), maxRatio);
      return Math.min(hi, Math.max(lo, raw));
    },
    [minRatio, maxRatio, minFirstPx, maxFirstPx]
  );

  const [ratio, setRatio] = useState(() => {
    if (!persistKey) return clampRatio(initialRatio);
    try {
      const local = Number(localStorage.getItem(`rhine_split_${persistKey}`));
      if (!Number.isNaN(local) && local >= 0.05 && local <= 0.95) return clampRatio(local);
    } catch {
      // ignore storage errors
    }
    const remote = getUiLayout<number | null>(layoutKey, null);
    if (typeof remote === "number" && Number.isFinite(remote) && remote >= 0.05 && remote <= 0.95) {
      return clampRatio(remote);
    }
    return clampRatio(initialRatio);
  });

  const rootRef = useRef<HTMLDivElement>(null);
  const dragging = useRef(false);

  const persistRatio = useCallback(
    (val: number) => {
      if (!persistKey) return;
      try {
        localStorage.setItem(`rhine_split_${persistKey}`, String(val));
      } catch {
        // ignore storage errors
      }
      setUiLayout(layoutKey, val);
    },
    [persistKey, layoutKey, setUiLayout]
  );

  useEffect(() => {
    if (!persistKey || dragging.current) return;
    if (typeof persistedVal === "number" && Number.isFinite(persistedVal) && persistedVal >= 0.05 && persistedVal <= 0.95) {
      const clamped = clampRatio(persistedVal);
      setRatio(clamped);
      try {
        localStorage.setItem(`rhine_split_${persistKey}`, String(clamped));
      } catch {
        // ignore storage errors
      }
    }
  }, [persistKey, persistedVal, clampRatio]);

  const isRow = direction === "horizontal";

  const onMouseDown = (e: React.MouseEvent) => {
    e.preventDefault();
    dragging.current = true;
    let latest = ratio;
    const onMove = (ev: MouseEvent) => {
      if (!dragging.current || !rootRef.current) return;
      const rect = rootRef.current.getBoundingClientRect();
      const totalPx = isRow ? rect.width : rect.height;
      const raw = totalPx > 0 ? (isRow ? (ev.clientX - rect.left) / totalPx : (ev.clientY - rect.top) / totalPx) : ratio;
      latest = clampRatio(raw, totalPx);
      setRatio(latest);
    };
    const onUp = () => {
      dragging.current = false;
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
      persistRatio(latest);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  return (
    <div ref={rootRef} className={`flex ${isRow ? "flex-row" : "flex-col"} w-full h-full min-h-0 min-w-0 ${className}`}>
      <div style={{ flex: `0 0 ${(ratio * 100).toFixed(2)}%` }} className="min-w-0 min-h-0 overflow-hidden">
        {first}
      </div>
      <div
        onMouseDown={onMouseDown}
        onDoubleClick={() => {
          setRatio(initialRatio);
          persistRatio(initialRatio);
        }}
        title={t("common.controls.splitResizeHint")}
        className={`shrink-0 flex items-center justify-center group ${
          isRow ? "w-1.5 cursor-col-resize" : "h-1.5 cursor-row-resize"
        }`}
      >
        <div
          className={`bg-[var(--border)] group-hover:bg-[var(--primary)] transition-colors ${
            isRow ? "w-[1px] h-full" : "h-[1px] w-full"
          }`}
        />
      </div>
      <div className="flex-1 min-w-0 min-h-0 overflow-hidden">{second}</div>
    </div>
  );
};
