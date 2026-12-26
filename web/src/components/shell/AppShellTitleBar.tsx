/**
 * 主壳层标题栏：应用标识、置顶标记与窗口控制按钮。
 */

import React from "react";
import { RhineIcon } from "../ui/RhineIcon";
import { WindowPinButton } from "../ui/RhineControls";

interface AppShellTitleBarProps {
  pinnedOnTop: boolean;
  maximized: boolean;
  onTogglePin: () => void;
  onMinimize: () => void;
  onMaximize: () => void;
  onClose: () => void;
  onMouseDown: (e: React.MouseEvent<HTMLElement>) => void;
  onDoubleClick: (e: React.MouseEvent<HTMLElement>) => void;
}

export const AppShellTitleBar: React.FC<AppShellTitleBarProps> = ({
  pinnedOnTop,
  maximized,
  onTogglePin,
  onMinimize,
  onMaximize,
  onClose,
  onMouseDown,
  onDoubleClick,
}) => (
  <header
    onMouseDown={onMouseDown}
    onDoubleClick={onDoubleClick}
    style={{ height: "max(32px, calc(var(--fs-md) + 16px))" }}
    className="relative shrink-0 flex items-center justify-between bg-[var(--bg-surface)]/90 select-none"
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
      >
        EVE 商人助手
      </span>
      {pinnedOnTop && (
        <span
          className="px-1 py-0.2 rounded-[2px] font-mono font-bold bg-[var(--primary)]/20 text-[var(--primary)] border border-[var(--primary)]/50 shrink-0"
          style={{ fontSize: "calc(9px * var(--font-scale, 1))" }}
        >
          PIN
        </span>
      )}
      <span
        className="font-mono tracking-[0.12em] shrink-0"
        style={{
          fontSize: "calc(9px * var(--font-scale, 1))",
          color: "color-mix(in srgb, var(--primary) 72%, transparent)",
        }}
      >
        // RHINE LAB TERMINAL
      </span>
    </div>
    <div className="no-drag flex items-center h-full shrink-0">
      <div className="flex items-center px-1.5 h-full">
        <WindowPinButton
          compact
          pinned={pinnedOnTop}
          onToggle={onTogglePin}
          title={pinnedOnTop ? "取消窗口置顶" : "窗口置顶（点击切换开/关）"}
        />
      </div>
      <button
        type="button"
        title="最小化"
        onClick={onMinimize}
        className="h-full w-10 flex items-center justify-center cursor-default text-[var(--text-primary)] hover:bg-[var(--bg-hover)] transition-colors"
      >
        <RhineIcon name="minus" size={14} />
      </button>
      <button
        type="button"
        title={maximized ? "还原" : "最大化"}
        onClick={onMaximize}
        className="h-full w-10 flex items-center justify-center cursor-default text-[var(--text-primary)] hover:bg-[var(--bg-hover)] transition-colors"
      >
        <RhineIcon name={maximized ? "copy" : "square"} size={12} />
      </button>
      <button
        type="button"
        title="关闭"
        onClick={onClose}
        className="h-full w-10 flex items-center justify-center cursor-default text-[var(--text-primary)] hover:bg-[var(--accent-red)] hover:text-white transition-colors"
      >
        <RhineIcon name="x" size={14} />
      </button>
    </div>
  </header>
);
