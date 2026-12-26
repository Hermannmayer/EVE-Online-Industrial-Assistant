/** 市场贸易套利页左侧 170px 市场分类树。 */

import React from "react";
import { useTranslation } from "react-i18next";
import type { FlatTreeRow } from "../types";

interface TradeTreePanelProps {
  rows: FlatTreeRow[];
  selectedTreeId: number;
  onToggle: (id: number) => void;
  onSelect: (node: FlatTreeRow) => void;
  onClearSelection: () => void;
}

export const TradeTreePanel: React.FC<TradeTreePanelProps> = ({
  rows,
  selectedTreeId,
  onToggle,
  onSelect,
  onClearSelection,
}) => {
  const { t } = useTranslation();

  return (
    <aside className="w-[170px] shrink-0 h-full bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] flex flex-col min-h-0">
      <div className="flex items-center justify-between px-2 py-1 border-b border-[var(--border)] shrink-0">
        <span className="text-[11px] text-[var(--text-primary)] truncate">{t("trade.tree.title")}</span>
        <button
          type="button"
          onClick={onClearSelection}
          className={`text-[11px] cursor-pointer ${
            selectedTreeId >= 0 ? "text-[var(--primary)] hover:underline" : "text-[var(--text-secondary)]"
          }`}
        >
          {t("trade.tree.all")}
        </button>
      </div>
      <div className="flex-1 min-h-0 overflow-y-auto py-0.5">
        {rows.length === 0 ? (
          <div className="p-2 text-[11px] text-[var(--text-secondary)] text-center">{t("trade.tree.empty")}</div>
        ) : (
          rows.map((node) => {
            const selected = selectedTreeId === node.id;
            return (
              <div
                key={node.id}
                className={`flex items-center h-[22px] pr-1.5 text-[11px] cursor-pointer select-none transition-colors ${
                  selected
                    ? "bg-[var(--row-selected-bg)] text-[var(--text-bright)] border-l-2 border-[var(--primary)]"
                    : node.empty
                    ? "text-[var(--text-secondary)]/65 hover:bg-[var(--row-hover-bg)]"
                    : "text-[var(--text-primary)] hover:bg-[var(--row-hover-bg)]"
                }`}
              >
                <button
                  type="button"
                  className="w-4 h-full flex items-center justify-center shrink-0 text-[var(--text-secondary)] cursor-pointer"
                  onClick={(e) => {
                    e.stopPropagation();
                    if (node.hasChildren) onToggle(node.id);
                  }}
                >
                  {node.hasChildren ? (node.expanded ? "▾" : "▸") : ""}
                </button>
                <div
                  className="flex-1 truncate"
                  style={{ paddingLeft: node.depth * 10 }}
                  title={node.name}
                  onClick={() => onSelect(node)}
                >
                  {node.name}
                </div>
              </div>
            );
          })
        )}
      </div>
    </aside>
  );
};
