/** 全物品浏览器区域，展示搜索、市场分类树与物品数据表。 */

import React, { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { RhineButton, RhineCard, RhineSearchField, WindowPinButton } from "../../../components/ui/RhineControls";
import { RhineDataTable } from "../../../components/table/RhineDataTable";
import { TRADE_HUBS } from "../../../theme/tokens";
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
  const standalone = props.standalone ?? false;
  const itemColumns = useMemo(() => allItemCols(t), [t]);

  return (
    <div className={`flex flex-col h-full gap-1.5 min-h-0 ${standalone ? "p-2.5 bg-[var(--bg-dark)] text-[var(--text-primary)]" : ""}`}>
      {standalone && (
        <div className="flex items-center justify-between gap-2 pb-1.5 border-b border-[var(--border)] shrink-0">
          <div className="flex items-center gap-2">
            <img src="/assets/app.png" alt="" className="w-4 h-4 object-contain shrink-0" draggable={false} />
            <h1 className="text-[14px] font-semibold">{t("query.allItems.title")}</h1>
            {onTop && (
              <span className="px-1 rounded-[2px] font-mono font-bold text-[10px] bg-[var(--primary)]/20 text-[var(--primary)] border border-[var(--primary)]/50">
                PIN
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            <label className="inline-flex items-center gap-1.5 text-[12px] text-[var(--text-secondary)]">
              <span>{t("query.common.region")}</span>
              <select
                value={region}
                onChange={(e) => setRegion(e.target.value)}
                className="w-[100px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[12px]"
              >
                {TRADE_HUBS.map((h) => (
                  <option key={h.name} value={h.name}>
                    {h.name}
                  </option>
                ))}
              </select>
            </label>
            <WindowPinButton pinned={onTop} onToggle={() => void toggleTop()} />
          </div>
        </div>
      )}

      <div className="flex items-center gap-2 shrink-0 flex-wrap">
        <span className="text-[11px] text-[var(--text-secondary)]">{t("query.allItems.search")}</span>
        <RhineSearchField
          value={allSearch}
          onChange={setAllSearch}
          placeholder={t("query.allItems.searchPlaceholder")}
          className="w-64"
        />
        <span className="text-[11px] text-[var(--text-secondary)] ml-1">{t("query.allItems.category")}</span>
        <select
          value={selectedCategory}
          onChange={(e) => setSelectedCategory(e.target.value)}
          className="w-[190px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
        >
          {prodCategories.length === 0 ? (
            <option value="all">{t("query.allItems.all")}</option>
          ) : (
            prodCategories.map((c) => (
              <option key={c.key} value={c.key}>
                {c.label}
              </option>
            ))
          )}
        </select>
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

      <div className="flex-1 min-h-0 flex gap-1">
        <div className="w-[180px] min-w-[130px] max-w-[260px] shrink-0 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] overflow-auto">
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
                    setTreeExpanded((prev) => {
                      const next = new Set(prev);
                      if (next.has(node.id)) next.delete(node.id);
                      else next.add(node.id);
                      return next;
                    });
                  }}
                  className="w-4 h-full flex items-center justify-center text-[var(--text-secondary)] shrink-0 cursor-pointer"
                >
                  {node.hasChildren ? (node.expanded ? "▾" : "▸") : ""}
                </button>
                <button
                  type="button"
                  onClick={() => setSelectedGroupId(node.id)}
                  style={{ paddingLeft: `${node.depth * 10}px` }}
                  className="flex-1 min-w-0 text-left truncate cursor-pointer"
                  title={node.name}
                >
                  {node.name}
                </button>
              </div>
            );
          })}
        </div>

        <RhineCard className="flex-1 min-w-0 min-h-0" rhineFrame>
          <RhineDataTable
            data={allItems}
            columns={itemColumns}
            persistKey="query_all_items_v2"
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
