/**
 * Unified accessible HelpPopover button (24x24px min hit target) with popover card shadow.
 */

import React, { useEffect, useRef, useState } from "react";

export interface HelpPopoverProps {
  label: string;
  children: React.ReactNode;
  align?: "left" | "right";
  className?: string;
  popoverClassName?: string;
}

export const HelpPopover: React.FC<HelpPopoverProps> = ({
  label,
  children,
  align = "left",
  className = "",
  popoverClassName = "w-72",
}) => {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("mousedown", onPointerDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("mousedown", onPointerDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  return (
    <div ref={rootRef} className={`relative inline-flex items-center shrink-0 ${className}`}>
      <button
        type="button"
        aria-label={label}
        aria-expanded={open}
        title={label}
        onClick={() => setOpen((v) => !v)}
        className="w-6 h-6 min-w-[24px] min-h-[24px] inline-flex items-center justify-center rounded-full border border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:border-[var(--border-strong)] cursor-pointer transition-colors font-semibold"
        style={{ fontSize: "var(--fs-sm)" }}
      >
        ?
      </button>
      {open && (
        <div
          role="dialog"
          aria-label={label}
          className={`absolute top-full mt-1.5 z-50 p-2.5 rounded-[var(--radius-panel)] border border-[var(--border-strong)] bg-[var(--bg-elevated)] text-[var(--text-primary)] leading-relaxed ${
            align === "right" ? "right-0" : "left-0"
          } ${popoverClassName}`}
          style={{
            fontSize: "var(--fs-sm)",
            boxShadow: "var(--surface-highlight), var(--shadow-popover)",
          }}
        >
          {children}
        </div>
      )}
    </div>
  );
};
