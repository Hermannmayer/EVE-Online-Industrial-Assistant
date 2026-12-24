/**
 * 统一莱茵风格右键菜单组件（1:1 对齐 ui_qml/qml/components/FMenu.qml 与 FMenuItem.qml）。
 * 通过 Portal 挂载到 body，支持视口边缘防溢出 clamp、二级子菜单悬停展开与自动翻转、
 * 勾选/禁用/危险/分隔线/图标/快捷键提示，以及点击外部/Esc/滚动/失焦自动关闭。
 */

import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { RhineIcon } from "./RhineIcon";

export interface RhineMenuItem {
  key: string;
  label?: string;
  icon?: string;
  shortcut?: string;
  checked?: boolean;
  danger?: boolean;
  disabled?: boolean;
  divider?: boolean;
  children?: RhineMenuItem[];
  onClick?: () => void;
}

export interface RhineContextMenuProps {
  open: boolean;
  x: number;
  y: number;
  items: RhineMenuItem[];
  onClose: () => void;
}

const VIEWPORT_MARGIN = 8;

function clampPosition(x: number, y: number, w: number, h: number): { left: number; top: number } {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  return {
    left: Math.min(Math.max(VIEWPORT_MARGIN, x), Math.max(VIEWPORT_MARGIN, vw - w - VIEWPORT_MARGIN)),
    top: Math.min(Math.max(VIEWPORT_MARGIN, y), Math.max(VIEWPORT_MARGIN, vh - h - VIEWPORT_MARGIN)),
  };
}

interface MenuPanelProps {
  items: RhineMenuItem[];
  x: number;
  y: number;
  anchorRect?: DOMRect | null;
  isSubMenu?: boolean;
  onClose: () => void;
  panelRef?: React.RefObject<HTMLDivElement | null>;
}

const MenuPanel: React.FC<MenuPanelProps> = ({
  items,
  x,
  y,
  anchorRect,
  isSubMenu = false,
  onClose,
  panelRef,
}) => {
  const innerRef = useRef<HTMLDivElement | null>(null);
  const resolvedRef = panelRef ?? innerRef;

  const [pos, setPos] = useState<{ left: number; top: number }>(() =>
    clampPosition(x, y, 184, Math.min(items.length * 30 + 8, 360))
  );
  const [openSubKey, setOpenSubKey] = useState<string | null>(null);
  const [subAnchorRect, setSubAnchorRect] = useState<DOMRect | null>(null);
  const closeSubTimerRef = useRef<number | null>(null);

  const clearSubTimer = useCallback(() => {
    if (closeSubTimerRef.current !== null) {
      window.clearTimeout(closeSubTimerRef.current);
      closeSubTimerRef.current = null;
    }
  }, []);

  useEffect(() => () => clearSubTimer(), [clearSubTimer]);

  useLayoutEffect(() => {
    const el = resolvedRef.current;
    const w = el ? el.getBoundingClientRect().width : 184;
    const h = el ? el.getBoundingClientRect().height : 200;
    if (isSubMenu && anchorRect) {
      const vw = window.innerWidth;
      const rightX = anchorRect.right + 2;
      const leftX = anchorRect.left - w - 2;
      const targetX = rightX + w + VIEWPORT_MARGIN <= vw ? rightX : Math.max(VIEWPORT_MARGIN, leftX);
      const targetY = anchorRect.top - 4;
      setPos(clampPosition(targetX, targetY, w, h));
    } else {
      setPos(clampPosition(x, y, w, h));
    }
  }, [x, y, isSubMenu, anchorRect, items.length, resolvedRef]);

  const activeSubItem = openSubKey
    ? items.find((it) => it.key === openSubKey && it.children && it.children.length > 0)
    : undefined;

  return (
    <div
      ref={resolvedRef}
      role="menu"
      data-rhine-context-menu=""
      className="fixed z-[200] min-w-[184px] max-w-[320px] max-h-[75vh] overflow-y-auto p-1 rounded-[2px] bg-[var(--bg-elevated)] border border-[color-mix(in_srgb,var(--primary)_52%,transparent)] shadow-2xl rhine-frame"
      style={{
        left: pos.left,
        top: pos.top,
        fontSize: "var(--fs-base)",
        animation: "rhine-menu-enter 120ms cubic-bezier(0.22, 1, 0.36, 1)",
      }}
      onMouseDown={(e) => e.stopPropagation()}
      onClick={(e) => e.stopPropagation()}
      onContextMenu={(e) => {
        e.preventDefault();
        e.stopPropagation();
      }}
    >
      {items.map((item, idx) => {
        if (item.divider) {
          return (
            <div
              key={item.key || `div-${idx}`}
              role="separator"
              className="my-1 border-t border-[var(--border)]/70"
            />
          );
        }

        const hasChildren = Boolean(item.children && item.children.length > 0);
        const isCheckable = typeof item.checked === "boolean";
        const isSubOpen = openSubKey === item.key && hasChildren;

        const baseColor = item.danger
          ? "text-[var(--accent-red)]"
          : isSubOpen
          ? "text-[var(--text-bright)] font-semibold"
          : "text-[var(--text-primary)]";

        return (
          <button
            key={item.key || `${item.label}-${idx}`}
            type="button"
            role={isCheckable ? "menuitemcheckbox" : "menuitem"}
            aria-checked={isCheckable ? item.checked : undefined}
            aria-haspopup={hasChildren ? "menu" : undefined}
            aria-expanded={hasChildren ? isSubOpen : undefined}
            disabled={item.disabled}
            onMouseEnter={(e) => {
              if (item.disabled) return;
              clearSubTimer();
              if (hasChildren) {
                setSubAnchorRect(e.currentTarget.getBoundingClientRect());
                setOpenSubKey(item.key);
              } else {
                setOpenSubKey(null);
              }
            }}
            onMouseLeave={() => {
              if (!hasChildren) return;
              clearSubTimer();
              closeSubTimerRef.current = window.setTimeout(() => {
                setOpenSubKey((prev) => (prev === item.key ? null : prev));
              }, 160);
            }}
            onClick={() => {
              if (item.disabled) return;
              if (hasChildren && !item.onClick) return;
              onClose();
              item.onClick?.();
            }}
            className={[
              "group relative w-full min-h-[28px] px-2.5 py-1 rounded-[2px] flex items-center gap-2 text-left cursor-default transition-colors",
              "border border-transparent",
              item.disabled
                ? "opacity-45"
                : "hover:bg-[var(--row-hover-bg)] hover:border-[color-mix(in_srgb,var(--primary)_35%,transparent)] hover:text-[var(--text-bright)] hover:font-semibold",
              isSubOpen && !item.disabled
                ? "bg-[var(--row-hover-bg)] border-[color-mix(in_srgb,var(--primary)_35%,transparent)]"
                : "",
              baseColor,
            ]
              .filter(Boolean)
              .join(" ")}
          >
            {/* 莱茵悬停左侧 3px 主色竖条 */}
            {!item.disabled && (
              <span
                aria-hidden="true"
                className={`pointer-events-none absolute left-0 top-1 bottom-1 w-[3px] rounded-[1px] bg-[var(--primary)] transition-opacity ${
                  isSubOpen ? "opacity-100" : "opacity-0 group-hover:opacity-100"
                }`}
              />
            )}

            {/* 勾选框 */}
            {isCheckable && (
              <span
                aria-hidden="true"
                className={`shrink-0 w-[14px] h-[14px] rounded-[2px] flex items-center justify-center border transition-colors ${
                  item.checked
                    ? "bg-[var(--primary)] border-[var(--primary)] text-[var(--text-on-primary)]"
                    : "bg-transparent border-[var(--border)] group-hover:border-[var(--primary)]"
                }`}
              >
                {item.checked && <RhineIcon name="check" size={10} />}
              </span>
            )}

            {/* 图标 */}
            {!isCheckable && item.icon && (
              <RhineIcon
                name={item.icon}
                size={13}
                className={
                  item.danger
                    ? "text-[var(--accent-red)]"
                    : "text-[var(--text-secondary)] group-hover:text-[var(--primary)]"
                }
              />
            )}

            <span className="flex-1 min-w-0 truncate">{item.label}</span>

            {item.shortcut && (
              <span
                className="shrink-0 ml-2 font-mono text-[var(--text-secondary)]"
                style={{ fontSize: "var(--fs-xs)" }}
              >
                {item.shortcut}
              </span>
            )}

            {hasChildren && (
              <RhineIcon
                name="caret-right"
                size={11}
                className="shrink-0 ml-1 text-[var(--text-secondary)] group-hover:text-[var(--primary)]"
              />
            )}
          </button>
        );
      })}

      {/* 二级子菜单（Portal 渲染避免被 overflow-y-auto 裁剪） */}
      {activeSubItem &&
        activeSubItem.children &&
        createPortal(
          <div
            onMouseEnter={clearSubTimer}
            onMouseLeave={() => {
              clearSubTimer();
              closeSubTimerRef.current = window.setTimeout(() => {
                setOpenSubKey(null);
              }, 160);
            }}
          >
            <MenuPanel
              items={activeSubItem.children}
              x={0}
              y={0}
              anchorRect={subAnchorRect}
              isSubMenu
              onClose={onClose}
            />
          </div>,
          document.body
        )}
    </div>
  );
};

export const RhineContextMenu: React.FC<RhineContextMenuProps> = ({ open, x, y, items, onClose }) => {
  const rootPanelRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;

    const handleMouseDown = (e: MouseEvent) => {
      const target = e.target as HTMLElement | null;
      if (target?.closest("[data-rhine-context-menu]")) return;
      onClose();
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    const handleScroll = (e: Event) => {
      const target = e.target as HTMLElement | null;
      if (target?.closest?.("[data-rhine-context-menu]")) return;
      onClose();
    };
    const handleBlur = () => onClose();

    window.addEventListener("mousedown", handleMouseDown, true);
    window.addEventListener("keydown", handleKeyDown);
    window.addEventListener("scroll", handleScroll, true);
    window.addEventListener("blur", handleBlur);
    return () => {
      window.removeEventListener("mousedown", handleMouseDown, true);
      window.removeEventListener("keydown", handleKeyDown);
      window.removeEventListener("scroll", handleScroll, true);
      window.removeEventListener("blur", handleBlur);
    };
  }, [open, onClose]);

  if (!open || items.length === 0) return null;

  return createPortal(
    <MenuPanel items={items} x={x} y={y} onClose={onClose} panelRef={rootPanelRef} />,
    document.body
  );
};
