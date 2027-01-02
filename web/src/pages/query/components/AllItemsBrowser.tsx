/** 全物品浏览器区域，展示搜索、市场分类树与物品数据表。 */

import React, { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { closeToolWindow } from "../../../lib/desktop";
import { RhineButton, RhineCard, RhineSearchField, RhineSelect, WindowPinButton } from "../../../components/ui/RhineControls";
import { RhineDataTable } from "../../../components/table/RhineDataTable";
import { MarketSourceSelect } from "../../../components/commerce/MarketSourceSelect";
import { useInventoryAwareness } from "../../../hooks/useInventoryAwareness";
import type { AllItemsBrowserProps } from "../types";
import { useAllItemsBrowser } from "../hooks/useAllItemsBrowser";
import { allItemCols } from "./columns";

export const AllItemsBrowser: React.FC<AllItemsBrowserProps> = (props) => {
  const { t } = useTranslation();
  const browser = useAllItemsBrowser(props);
  const {
    region,
    setRegion,
    onTop,
    toggleTop,
    treeExpanded,
    setTreeExpanded,
    selectedGroupId,
    setSelectedGroupId,
    prodCategories,
    selectedCategory,
    setSelectedCategory,
    allSearch,
    setAllSearch,
    allItems,
    busy,
    visibleTree,
    handleRowClick,
  } = browser;

  const TREE_WIDTH_KEY = "eve_all_items_tree_width";
  const TREE_COLLAPSED_KEY = "eve_all_items_tree_collapsed";
  const [treeWidth, setTreeWidth] = useState<number>(() => {
    try {
      const n = Number(localStorage.getItem(TREE_WIDTH_KEY));
      return Number.isFinite(n) && n >= 140 && n <= 420 ? n : 200;
    } catch {
      return 200;
    }
  });
  const [treeCollapsed, setTreeCollapsed] = useState<boolean>(() => {
    try {
      return localStorage.getItem(TREE_COLLAPSED_KEY) === "1";
    } catch {
      return false;
    }
  });
  const [resizingTree, setResizingTree] = useState(false);
  const dragStartRef = useRef<{ x: number; width: number } | null>(null);

  useEffect(() => {
    try {
      localStorage.setItem(TREE_WIDTH_KEY, String(treeWidth));
    } catch {
      // ignore storage errors
    }
  }, [treeWidth]);

  useEffect(() => {
    try {
      localStorage.setItem(TREE_COLLAPSED_KEY, treeCollapsed ? "1" : "0");
    } catch {
      // ignore storage errors
    }
  }, [treeCollapsed]);

  useEffect(() => {
    if (!resizingTree) return;
    const onMove = (e: MouseEvent) => {
      if (!dragStartRef.current) return;
      const next = Math.max(140, Math.min(420, dragStartRef.current.width + (e.clientX - dragStartRef.current.x)));
      setTreeWidth(next);
    };
    const onUp = () => {
      dragStartRef.current = null;
      setResizingTree(false);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    return () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
  }, [resizingTree]);

  const toggleNodeExpand = (nodeId: number) => {
    setTreeExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(nodeId)) next.delete(nodeId);
      else next.add(nodeId);
      return next;
    });
  };
  const standalone = props.standalone ?? false;

  useEffect(() => {
    if (!standalone) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      const active = document.activeElement as HTMLElement | null;
      const tag = active?.tagName?.toUpperCase() ?? "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || active?.isContentEditable) return;
      if (document.querySelector('[role="dialog"], [aria-modal="true"], [role="menu"]')) return;
      e.preventDefault();
      void closeToolWindow("all-items");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [standalone]);

  const { awarenessMap } = useInventoryAwareness();
  const itemColumns = useMemo(() => allItemCols(t, awarenessMap), [t, awarenessMap]);
  const defaultColumnVisibility = useMemo(() => ({ en_name: false }), []);

  return (
    <div className={`flex flex-col h-full gap-1.5 min-h-0 ${standalone ? "p-2.5 bg-[var(--bg-dark)] text-[var(--text-primary)]" : ""}`}>
      {standalone && (
        <div className="flex items-center justify-between gap-2 pb-1.5 border-b border-[var(--border)] shrink-0">
          <div className="flex items-center gap-2">
            <img src="/assets/app.png" alt="" className="w-4 h-4 object-contain shrink-0" draggable={false} />
            <h1 className="text-[14px] font-semibold">{t("query.allItems.title")}</h1>
            {onTop && (
              <span className="px-1 rounded-[2px] font-mono font-bold text-[10px] bg-[var(--primary)]/20 text-[var(--primary)] border border-[var(--primary)]/50">
                {t("controls.pinShort")}
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            <label className="inline-flex items-center gap-1.5 text-[12px] text-[var(--text-secondary)] whitespace-nowrap">
              <span>{t("query.common.region")}</span>
              <MarketSourceSelect
                size="compact"
                value={region}
                onChange={(val) => setRegion(val)}
                valueMode="hub_or_source_id"
                className="min-w-[136px] max-w-[180px]"
              />
            </label>
            <WindowPinButton pinned={onTop} onToggle={() => void toggleTop()} />
          </div>
        </div>
      )}

      <div className="flex items-center gap-2 shrink-0 flex-wrap">
        {treeCollapsed && (
          <RhineButton size="compact" onClick={() => setTreeCollapsed(false)}>
            {t("query.allItems.expandTree")}
          </RhineButton>
        )}
        <span className="text-[11px] text-[var(--text-secondary)]">{t("query.allItems.search")}</span>
        <RhineSearchField
          value={allSearch}
          onChange={setAllSearch}
          placeholder={t("query.allItems.searchPlaceholder")}
          className="w-64"
        />
        <span className="text-[11px] text-[var(--text-secondary)] ml-1">{t("query.allItems.category")}</span>
        <RhineSelect
          size="compact"
          value={selectedCategory}
          onChange={setSelectedCategory}
          options={
            prodCategories.length === 0
              ? [{ value: "all", label: t("query.allItems.all") }]
              : prodCategories.map((c) => ({ value: c.key, label: c.label }))
          }
          className="w-[190px]"
        />
        {selectedGroupId !== null && (
          <RhineButton size="compact" onClick={() => setSelectedGroupId(null)}>
            {t("query.allItems.clearGroup")}
          </RhineButton>
        )}
        <div className="flex-1" />
        <span className="text-[11px] text-[var(--text-secondary)] tabular-nums">
          {busy ? t("query.allItems.loading") : t("query.allItems.count", { count: allItems.length })}
        </span>
      </div>

      <div className={`flex-1 min-h-0 flex ${resizingTree ? "select-none" : ""}`}>
        {!treeCollapsed && (
          <>
            <div
              style={{ width: `${treeWidth}px` }}
              className="shrink-0 flex flex-col bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] min-h-0 overflow-hidden"
            >
              <div className="flex items-center justify-between gap-1 px-1.5 py-1 border-b border-[var(--border)]/70 shrink-0 bg-[var(--bg-surface-light)]/50">
                <button
                  type="button"
                  disabled={treeExpanded.size === 0}
                  onClick={() => setTreeExpanded(new Set())}
                  className="text-[10px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] disabled:opacity-40 cursor-pointer bg-transparent border-0 px-1"
                  title={t("query.allItems.collapseAll")}
                >
                  {t("query.allItems.collapseAll")}
                </button>
                <button
                  type="button"
                  onClick={() => setTreeCollapsed(true)}
                  className="text-[10px] text-[var(--text-secondary)] hover:text-[var(--primary)] cursor-pointer bg-transparent border-0 px-1"
                  title={t("query.allItems.collapseTree")}
                >
                  « {t("query.allItems.collapseTree")}
                </button>
              </div>
              <div className="flex-1 min-h-0 overflow-auto">
                <button
                  type="button"
                  onClick={() => setSelectedGroupId(null)}
                  className={`w-full text-left px-2 py-1 text-[11px] cursor-pointer hover:bg-[var(--bg-hover)] ${
                    selectedGroupId === null ? "bg-[var(--primary)]/15 text-[var(--primary)] font-medium" : "text-[var(--text-primary)]"
                  }`}
                >
                  {t("query.allItems.allGroups")}
                </button>
                {visibleTree.map((node) => {
                  const active = selectedGroupId === node.id;
                  return (
                    <div
                      key={node.id}
                      className={`flex items-center text-[11px] h-[22px] pr-1.5 cursor-pointer hover:bg-[var(--bg-hover)] ${
                        active ? "bg-[var(--primary)]/15 text-[var(--primary)] font-medium" : "text-[var(--text-primary)]"
                      }`}
                    >
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          if (!node.hasChildren) return;
                          toggleNodeExpand(node.id);
                        }}
                        className="w-4 h-full flex items-center justify-center text-[var(--text-secondary)] shrink-0 cursor-pointer bg-transparent border-0 p-0"
                      >
                        {node.hasChildren ? (node.expanded ? "▾" : "▸") : ""}
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedGroupId(node.id);
                          if (node.hasChildren) toggleNodeExpand(node.id);
                        }}
                        style={{ paddingLeft: `${node.depth * 10}px` }}
                        className="flex-1 min-w-0 text-left truncate cursor-pointer bg-transparent border-0 p-0 text-inherit"
                        title={node.name}
                      >
                        {node.name}
                      </button>
                    </div>
                  );
                })}
              </div>
            </div>
            <div
              role="separator"
              aria-orientation="vertical"
              title={t("query.allItems.resizeTree")}
              onMouseDown={(e) => {
                e.preventDefault();
                dragStartRef.current = { x: e.clientX, width: treeWidth };
                setResizingTree(true);
              }}
              className="w-1.5 shrink-0 cursor-col-resize hover:bg-[var(--primary)]/40 active:bg-[var(--primary)]/60 transition-colors"
            />
          </>
        )}

        <RhineCard className="flex-1 min-w-0 min-h-0" rhineFrame>
          <RhineDataTable
            data={allItems}
            columns={itemColumns}
            persistKey="query_all_items_v3"
            defaultColumnVisibility={defaultColumnVisibility}
            rowHeight={28}
            getRowId={(r) => String(r.type_id)}
            emptyText={t("query.allItems.empty")}
            onRowClick={handleRowClick}
          />
        </RhineCard>
      </div>
    </div>
  );
};
