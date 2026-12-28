/**
 * 可制造物品浏览器的分类树面板：分类筛选、展开/收起与当前选中态。
 */

import { useTranslation } from "react-i18next";
import type { MfgTreeRow } from "./types";

export interface MfgTreePanelProps {
  nodes: MfgTreeRow[];
  selectedId: number | null;
  onSelect: (id: number, name: string) => void;
  onClear: () => void;
  onToggleExpand: (id: number) => void;
}

/** 渲染左树面板；选中节点与展开状态均由父组件持有。 */
export function MfgTreePanel({ nodes, selectedId, onSelect, onClear, onToggleExpand }: MfgTreePanelProps) {
  const { t } = useTranslation();
  return (
    <div className="w-full h-full bg-[var(--bg-surface)] border border-[var(--border)] flex flex-col min-h-0">
      <div className="flex items-center justify-between px-2 py-1 border-b border-[var(--border)] shrink-0">
        <span className="text-[11px] font-semibold text-[var(--text-primary)]">
          {t("windows.commerce.mfg.tree.title")}
        </span>
        <button
          type="button"
          onClick={onClear}
          className={`text-[11px] cursor-pointer ${
            selectedId !== null ? "text-[var(--primary)] hover:underline" : "text-[var(--text-secondary)]"
          }`}
        >
          {t("windows.common.all")}
        </button>
      </div>
      <div className="flex-1 min-h-0 overflow-y-auto py-0.5">
        {nodes.map((node) => {
          const selected = selectedId === node.id;
          return (
            <div
              key={node.id}
              className={`flex items-center h-[22px] pr-1.5 text-[11px] cursor-pointer select-none ${
                selected
                  ? "bg-[var(--row-selected-bg)] text-[var(--text-bright)] border-l-2 border-[var(--primary)]"
                  : node.empty
                  ? "text-[var(--text-secondary)]/60 hover:bg-[var(--row-hover-bg)]"
                  : "text-[var(--text-primary)] hover:bg-[var(--row-hover-bg)]"
              }`}
            >
              <button
                type="button"
                className="w-4 h-full flex items-center justify-center shrink-0 text-[var(--text-secondary)] cursor-pointer"
                onClick={(e) => {
                  e.stopPropagation();
                  if (node.hasChildren) {
                    onToggleExpand(node.id);
                  }
                }}
              >
                {node.hasChildren ? (node.expanded ? "▾" : "▸") : ""}
              </button>
              <div
                className="flex-1 truncate"
                style={{ paddingLeft: node.depth * 10 }}
                title={`${node.name}${node.empty ? t("windows.commerce.mfg.tree.emptySuffix") : ""}`}
                onClick={() => onSelect(node.id, node.name)}
              >
                {node.name}
              </div>
              {typeof node.count === "number" && (
                <span className="shrink-0 ml-1 tabular-nums text-[11px] text-[var(--text-muted)]">
                  {node.count}
                </span>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
