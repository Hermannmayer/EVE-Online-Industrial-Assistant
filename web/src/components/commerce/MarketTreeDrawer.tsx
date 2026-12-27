/**
 * 可折叠市场分类树抽屉（同源于 reference.db.market_tree），供蹲站做市与跨区跑商复用。
 */

import React, { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../../lib/api";

export interface MarketTreeNodeItem {
  id: number;
  parent_id: number | null;
  name: string;
}

export interface MarketTreeDrawerProps {
  open: boolean;
  selectedGroupId: number | null;
  onSelect: (id: number | null, name?: string) => void;
  onClose: () => void;
}

export const MarketTreeDrawer: React.FC<MarketTreeDrawerProps> = ({
  open,
  selectedGroupId,
  onSelect,
  onClose,
}) => {
  const { t } = useTranslation();
  const [nodes, setNodes] = useState<MarketTreeNodeItem[]>([]);
  const [expanded, setExpanded] = useState<Set<number>>(new Set());
  const [filterText, setFilterText] = useState("");

  useEffect(() => {
    if (!open || nodes.length > 0) return;
    void apiGet<{ items?: MarketTreeNodeItem[] }>("/api/commerce/trade/market-tree").then((res) => {
      setNodes(res.items || []);
    });
  }, [open, nodes.length]);

  const childrenMap = useMemo(() => {
    const map = new Map<number | null, MarketTreeNodeItem[]>();
    for (const n of nodes) {
      const p = n.parent_id ?? null;
      const list = map.get(p) || [];
      list.push(n);
      map.set(p, list);
    }
    return map;
  }, [nodes]);

  const flatRows = useMemo(() => {
    const kw = filterText.trim().toLowerCase();
    if (kw) {
      return nodes
        .filter((n) => n.name.toLowerCase().includes(kw))
        .slice(0, 150)
        .map((node) => ({ node, depth: 0, hasChildren: false }));
    }
    const out: { node: MarketTreeNodeItem; depth: number; hasChildren: boolean }[] = [];
    const walk = (parentId: number | null, depth: number) => {
      const list = childrenMap.get(parentId) || [];
      for (const n of list) {
        const kids = childrenMap.get(n.id) || [];
        out.push({ node: n, depth, hasChildren: kids.length > 0 });
        if (kids.length > 0 && expanded.has(n.id)) {
          walk(n.id, depth + 1);
        }
      }
    };
    walk(null, 0);
    return out;
  }, [nodes, childrenMap, expanded, filterText]);

  if (!open) return null;

  const toggleExpand = (id: number) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  return (
    <div className="w-[240px] shrink-0 h-full flex flex-col border border-[var(--border)] bg-[var(--bg-surface)] rounded-[2px] overflow-hidden">
      <div className="flex items-center justify-between px-2.5 py-2 border-b border-[var(--border)]">
        <span className="text-[12px] font-semibold">{t("commerce.tree.title", { defaultValue: "市场分类树" })}</span>
        <button
          type="button"
          onClick={onClose}
          className="text-[11px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          {t("commerce.tree.close", { defaultValue: "收起" })}
        </button>
      </div>
      <div className="p-2 border-b border-[var(--border)]/60 flex gap-1.5">
        <input
          type="text"
          value={filterText}
          onChange={(e) => setFilterText(e.target.value)}
          placeholder={t("commerce.tree.search", { defaultValue: "过滤分类…" })}
          className="flex-1 min-w-0 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[11px] outline-none focus:border-[var(--primary)]"
        />
        {selectedGroupId !== null && (
          <button
            type="button"
            onClick={() => onSelect(null)}
            className="px-1.5 text-[11px] border border-[var(--border)] rounded-[2px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            {t("commerce.tree.all", { defaultValue: "全部" })}
          </button>
        )}
      </div>
      <div className="flex-1 min-h-0 overflow-auto py-1">
        {flatRows.map(({ node, depth, hasChildren }) => {
          const active = selectedGroupId === node.id;
          return (
            <div
              key={node.id}
              style={{ paddingLeft: `${8 + depth * 12}px` }}
              className={`flex items-center gap-1 pr-2 py-1 text-[12px] cursor-pointer hover:bg-[var(--row-hover-bg)] ${
                active ? "bg-[var(--row-selected-bg)] text-[var(--primary)] font-semibold" : "text-[var(--text-primary)]"
              }`}
            >
              {hasChildren ? (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    toggleExpand(node.id);
                  }}
                  className="w-4 text-center text-[10px] text-[var(--text-secondary)] cursor-pointer"
                >
                  {expanded.has(node.id) ? "▾" : "▸"}
                </button>
              ) : (
                <span className="w-4" />
              )}
              <button
                type="button"
                onClick={() => onSelect(node.id, node.name)}
                className="flex-1 text-left truncate cursor-pointer"
                title={node.name}
              >
                {node.name}
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
};
