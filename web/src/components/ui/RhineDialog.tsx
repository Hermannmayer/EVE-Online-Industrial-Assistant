/**
 * 基于 Radix UI Dialog 的莱茵主题统一模态对话框骨架。
 */

import React from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { RhineIcon } from "./RhineIcon";

interface RhineDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  subtitle?: string;
  width?: number | string;
  height?: number | string;
  footer?: React.ReactNode;
  children: React.ReactNode;
}

export const RhineDialog: React.FC<RhineDialogProps> = ({
  open,
  onOpenChange,
  title,
  subtitle,
  width = 760,
  height = "auto",
  footer,
  children,
}) => (
  <Dialog.Root open={open} onOpenChange={onOpenChange}>
    <Dialog.Portal>
      <Dialog.Overlay className="fixed inset-0 z-50 bg-black/55 backdrop-blur-[2px]" />
      <Dialog.Content
        className="fixed z-50 top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] shadow-2xl flex flex-col max-w-[95vw] max-h-[92vh] rhine-frame outline-none"
        style={{ width, height }}
      >
        <div className="rhine-scanbar w-full shrink-0" />
        <div className="flex items-center justify-between px-4 py-2.5 bg-[var(--bg-surface)] border-b border-[var(--border)] shrink-0">
          <div className="flex items-center gap-2 min-w-0">
            <span className="inline-block w-2 h-2 bg-[var(--primary)] shrink-0" />
            <Dialog.Title className="text-[13px] font-semibold text-[var(--text-bright)] truncate">
              {title}
            </Dialog.Title>
            {subtitle && (
              <span className="text-[11px] text-[var(--text-secondary)] truncate">{subtitle}</span>
            )}
          </div>
          <Dialog.Close asChild>
            <button
              type="button"
              className="p-1 text-[var(--text-secondary)] hover:text-[var(--accent-red)] hover:bg-[var(--bg-hover)] rounded-[2px] cursor-pointer"
              aria-label="关闭"
            >
              <RhineIcon name="x" size={14} />
            </button>
          </Dialog.Close>
        </div>
        <div className="flex-1 min-h-0 overflow-auto p-4">{children}</div>
        {footer && (
          <div className="flex items-center justify-end gap-2 px-4 py-2.5 bg-[var(--bg-surface)] border-t border-[var(--border)] shrink-0">
            {footer}
          </div>
        )}
      </Dialog.Content>
    </Dialog.Portal>
  </Dialog.Root>
);
