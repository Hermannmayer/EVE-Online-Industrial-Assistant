/** 工业计划表行右键菜单与表头列显隐菜单。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineContextMenu, type RhineMenuItem } from "../../../components/ui/RhineContextMenu";
import { PLAN_COLUMNS } from "../constants";
import type { HeaderMenuState, RowMenuState } from "../types";

export interface IndustryMenusProps {
  rowMenu: RowMenuState | null;
  rowMenuItems: RhineMenuItem[];
  onCloseRowMenu: () => void;
  headerMenu: HeaderMenuState | null;
  hiddenCols: Set<number>;
  onToggleHiddenColumn: (index: number) => void;
}

export const IndustryMenus: React.FC<IndustryMenusProps> = ({
  rowMenu,
  rowMenuItems,
  onCloseRowMenu,
  headerMenu,
  hiddenCols,
  onToggleHiddenColumn,
}) => {
  const { t } = useTranslation();
  return (
    <>
      {/* 行右键菜单（5 组，含「智能调整」二级子菜单） */}
      <RhineContextMenu
        open={Boolean(rowMenu)}
        x={rowMenu?.x ?? 0}
        y={rowMenu?.y ?? 0}
        items={rowMenuItems}
        onClose={onCloseRowMenu}
      />

      {/* 表头右键菜单（列显隐切换） */}
      {headerMenu && (
        <div
          className="fixed z-50 min-w-[160px] max-h-[75vh] overflow-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl py-1 text-[12px]"
          style={{
            left: Math.min(headerMenu.x, window.innerWidth - 176),
            top: Math.min(headerMenu.y, Math.max(8, window.innerHeight - 360)),
          }}
          onMouseDown={(e) => e.stopPropagation()}
        >
          <div className="px-3 py-1 text-[10px] text-[var(--text-secondary)] border-b border-[var(--border)]/50">
            {t("industry.menus.showHideColumns")}
          </div>
          {PLAN_COLUMNS.map((col) => {
            const checked = !hiddenCols.has(col.index);
            return (
              <label
                key={col.index}
                className="flex items-center gap-2 px-3 py-1 hover:bg-[var(--bg-hover)] cursor-pointer"
              >
                <input
                  type="checkbox"
                  checked={checked}
                  disabled={col.index === 3}
                  onChange={() => onToggleHiddenColumn(col.index)}
                  className="accent-[var(--primary)]"
                />
                <span>{t(col.title)}</span>
              </label>
            );
          })}
        </div>
      )}
    </>
  );
};
