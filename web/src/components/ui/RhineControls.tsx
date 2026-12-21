/**
 * 莱茵基础交互控件集：RhineButton、RhineInput、RhineSearchField、RhineCard、RhineSection、RhineBadge、RhineSplitView。
 */

import React, { useEffect, useRef, useState } from "react";
import { RhineIcon } from "./RhineIcon";

interface RhineButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "default" | "primary" | "danger" | "ghost";
  size?: "compact" | "default" | "large";
  icon?: string;
}

export const RhineButton: React.FC<RhineButtonProps> = ({
  variant = "default",
  size = "default",
  icon,
  children,
  className = "",
  ...rest
}) => {
  const pad =
    size === "compact" ? "px-2 py-0.5 text-[11px]" : size === "large" ? "px-4 py-2 text-[14px]" : "px-3 py-1 text-[12px]";
  const color =
    variant === "primary"
      ? "bg-[var(--primary)] text-[var(--text-on-primary)] border-[var(--primary)] hover:brightness-110 font-medium"
      : variant === "danger"
      ? "bg-[var(--bg-surface-light)] text-[var(--accent-red)] border-[var(--accent-red)]/50 hover:bg-[var(--accent-red)]/15"
      : variant === "ghost"
      ? "bg-transparent border-transparent text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:bg-[var(--bg-hover)]"
      : "bg-[var(--bg-surface-light)] text-[var(--text-primary)] border-[var(--border)] hover:bg-[var(--bg-hover)] hover:border-[var(--primary)]/50";
  return (
    <button
      type={rest.type ?? "button"}
      className={`no-drag inline-flex items-center justify-center gap-1.5 border rounded-[2px] transition-all duration-150 cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed active:scale-[0.98] ${pad} ${color} ${className}`}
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

export const RhineInput: React.FC<RhineInputProps> = ({ label, className = "", ...rest }) => (
  <label className="inline-flex items-center gap-1.5 text-[12px] text-[var(--text-secondary)]">
    {label && <span className="shrink-0">{label}</span>}
    <input
      className={`bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)] transition-colors ${className}`}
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
}

export const RhineSearchField: React.FC<RhineSearchFieldProps> = ({
  value,
  onChange,
  onDebouncedChange,
  onSubmit,
  placeholder = "搜索...",
  debounceMs = 200,
  className = "",
}) => {
  const timerRef = useRef<number | null>(null);
  useEffect(() => {
    if (!onDebouncedChange) return;
    if (timerRef.current) window.clearTimeout(timerRef.current);
    timerRef.current = window.setTimeout(() => onDebouncedChange(value), debounceMs);
    return () => {
      if (timerRef.current) window.clearTimeout(timerRef.current);
    };
  }, [value, debounceMs, onDebouncedChange]);

  return (
    <div
      className={`relative inline-flex items-center bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] focus-within:border-[var(--primary)] transition-colors ${className}`}
    >
      <RhineIcon name="magnifying-glass" size={14} className="ml-2 text-[var(--text-secondary)]" />
      <input
        type="text"
        value={value}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && onSubmit) {
            onSubmit(value);
          } else if (e.key === "Escape" && value) {
            e.stopPropagation();
            onChange("");
          }
        }}
        className="w-full bg-transparent px-2 py-1 text-[12px] text-[var(--text-primary)] outline-none placeholder:text-[var(--text-secondary)]/70"
      />
      {value && (
        <button
          type="button"
          onClick={() => onChange("")}
          className="mr-1.5 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
          aria-label="清空"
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
    className={`bg-[var(--bg-surface)]/92 border border-[var(--border)] rounded-[2px] flex flex-col min-h-0 ${
      rhineFrame ? "rhine-frame" : ""
    } ${className}`}
  >
    {(title || extra) && (
      <div className="flex items-center justify-between gap-2 px-3 py-1.5 border-b border-[var(--border)]/80 bg-[var(--bg-surface-light)]/55 shrink-0">
        <div className="flex items-center gap-1.5 text-[11px] font-semibold tracking-wider uppercase text-[var(--text-secondary)]">
          <span className="inline-block w-1.5 h-1.5 bg-[var(--primary)]" />
          {title}
        </div>
        {extra && <div className="flex items-center gap-1.5">{extra}</div>}
      </div>
    )}
    <div className="flex-1 min-h-0">{children}</div>
  </div>
);

interface RhineBadgeProps {
  children: React.ReactNode;
  tone?: "primary" | "green" | "red" | "yellow" | "cyan" | "purple" | "neutral";
  className?: string;
}

export const RhineBadge: React.FC<RhineBadgeProps> = ({ children, tone = "neutral", className = "" }) => {
  const toneCls: Record<string, string> = {
    primary: "border-[var(--primary)]/50 text-[var(--primary)] bg-[var(--primary)]/10",
    green: "border-[var(--accent-green)]/50 text-[var(--accent-green)] bg-[var(--accent-green)]/10",
    red: "border-[var(--accent-red)]/50 text-[var(--accent-red)] bg-[var(--accent-red)]/10",
    yellow: "border-[var(--accent-yellow)]/50 text-[var(--accent-yellow)] bg-[var(--accent-yellow)]/10",
    cyan: "border-[var(--accent-cyan)]/50 text-[var(--accent-cyan)] bg-[var(--accent-cyan)]/10",
    purple: "border-[var(--accent-purple)]/50 text-[var(--accent-purple)] bg-[var(--accent-purple)]/10",
    neutral: "border-[var(--border)] text-[var(--text-secondary)] bg-[var(--bg-surface-light)]",
  };
  return (
    <span className={`inline-flex items-center px-1.5 py-0.5 text-[11px] border rounded-[2px] ${toneCls[tone]} ${className}`}>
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
  first,
  second,
  className = "",
}) => {
  const [ratio, setRatio] = useState(() => {
    if (!persistKey) return initialRatio;
    try {
      const saved = Number(localStorage.getItem(`rhine_split_${persistKey}`));
      if (!Number.isNaN(saved) && saved >= 0.12 && saved <= 0.88) return saved;
    } catch {
      // ignore storage errors
    }
    return initialRatio;
  });
  useEffect(() => {
    if (!persistKey) return;
    try {
      localStorage.setItem(`rhine_split_${persistKey}`, String(ratio));
    } catch {
      // ignore storage errors
    }
  }, [persistKey, ratio]);
  const rootRef = useRef<HTMLDivElement>(null);
  const dragging = useRef(false);

  const isRow = direction === "horizontal";

  const onMouseDown = (e: React.MouseEvent) => {
    e.preventDefault();
    dragging.current = true;
    const onMove = (ev: MouseEvent) => {
      if (!dragging.current || !rootRef.current) return;
      const rect = rootRef.current.getBoundingClientRect();
      const raw = isRow ? (ev.clientX - rect.left) / rect.width : (ev.clientY - rect.top) / rect.height;
      setRatio(Math.min(maxRatio, Math.max(minRatio, raw)));
    };
    const onUp = () => {
      dragging.current = false;
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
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
        onDoubleClick={() => setRatio(initialRatio)}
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
