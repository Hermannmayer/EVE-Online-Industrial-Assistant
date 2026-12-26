/** 查询页工具栏，展示物品搜索、全物品入口、快捷操作与区域选择。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { RhineButton, RhineSearchField } from "../../../components/ui/RhineControls";
import { TRADE_HUBS } from "../../../theme/tokens";
import type { SuggestItem } from "../types";

interface QueryToolbarProps {
  showAllItems: boolean;
  onAllItems: () => void;
  queryText: string;
  onQueryTextChange: (value: string) => void;
  onDebouncedQueryChange: (value: string) => void;
  onSubmitSearch: () => void;
  searchInputRef: React.RefObject<HTMLInputElement | null>;
  onSearchFocus: () => void;
  onSearchBlur: () => void;
  dropdownList: SuggestItem[];
  suggestions: SuggestItem[];
  onSelectItem: (item: SuggestItem) => void;
  onClear: () => void;
  onOpenSearchDialog: () => void;
  selectedId: number | null;
  onCompare: () => void;
  onAdvice: () => void;
  onAddToWatchlist: () => void;
  onAskAi: () => void;
  region: string;
  onRegionChange: (region: string) => void;
}

export const QueryToolbar: React.FC<QueryToolbarProps> = ({
  showAllItems,
  onAllItems,
  queryText,
  onQueryTextChange,
  onDebouncedQueryChange,
  onSubmitSearch,
  searchInputRef,
  onSearchFocus,
  onSearchBlur,
  dropdownList,
  suggestions,
  onSelectItem,
  onClear,
  onOpenSearchDialog,
  selectedId,
  onCompare,
  onAdvice,
  onAddToWatchlist,
  onAskAi,
  region,
  onRegionChange,
}) => {
  const { t } = useTranslation();

  return (
    <div className="flex items-center gap-2 shrink-0 flex-wrap">
      <RhineButton
        variant={showAllItems ? "primary" : "default"}
        onClick={onAllItems}
        title={showAllItems ? t("query.toolbar.back") : t("query.toolbar.allItems")}
      >
        {showAllItems ? t("query.toolbar.back") : t("query.toolbar.allItems")}
      </RhineButton>

      {!showAllItems && (
        <div className="relative flex-1 min-w-[220px] max-w-[520px]">
          <div
            onFocus={onSearchFocus}
            onBlur={onSearchBlur}
            title={queryText || t("query.toolbar.searchPlaceholder")}
          >
            <RhineSearchField
              inputRef={searchInputRef}
              value={queryText}
              onChange={onQueryTextChange}
              debounceMs={120}
              onDebouncedChange={onDebouncedQueryChange}
              onSubmit={onSubmitSearch}
              placeholder={t("query.toolbar.searchPlaceholder")}
              className="w-full"
            />
          </div>

          {dropdownList.length > 0 && (
            <div className="absolute left-0 top-full mt-1 z-40 w-full min-w-[280px] max-h-72 overflow-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl">
              {suggestions.length === 0 && (
                <div className="px-2.5 py-1 text-[10px] text-[var(--text-secondary)] border-b border-[var(--border)]">
                  {t("query.toolbar.recent")}
                </div>
              )}
              {dropdownList.map((s) => {
                const itemLabel = s.zh_name || s.name || s.en_name;
                return (
                  <button
                    key={s.type_id}
                    type="button"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => onSelectItem(s)}
                    title={itemLabel}
                    className="w-full text-left px-2.5 py-1.5 text-[12px] hover:bg-[var(--bg-hover)] flex items-center gap-2 cursor-pointer border-b border-[var(--border)]/25 last:border-b-0"
                  >
                    <ItemIcon typeId={s.type_id} url={s.icon_url} size={16} />
                    <span className="truncate flex-1" title={itemLabel}>{itemLabel}</span>
                    <span className="text-[10px] text-[var(--text-secondary)] font-mono shrink-0">#{s.type_id}</span>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      )}

      <RhineButton size="compact" onClick={onClear} title={t("query.toolbar.clear")}>
        {t("query.toolbar.clear")}
      </RhineButton>

      <RhineButton size="compact" onClick={onOpenSearchDialog} title={t("query.toolbar.quickSearch")}>
        {t("query.toolbar.quickSearch")}
      </RhineButton>

      <div className="flex-1" />

      <RhineButton size="compact" onClick={onCompare} title={t("query.toolbar.compare")}>
        {t("query.toolbar.compare")}
      </RhineButton>

      {selectedId && !showAllItems && (
        <>
          <RhineButton size="compact" onClick={onAdvice} title={t("query.toolbar.advice")}>
            {t("query.toolbar.advice")}
          </RhineButton>
          <RhineButton
            size="compact"
            onClick={() => void onAddToWatchlist()}
            title={t("query.toolbar.watch")}
          >
            {t("query.toolbar.watch")}
          </RhineButton>
          <RhineButton size="compact" icon="star" onClick={onAskAi} title={t("query.toolbar.askAi")}>
            {t("query.toolbar.askAi")}
          </RhineButton>
        </>
      )}

      <label className="inline-flex items-center gap-1.5 text-[12px] text-[var(--text-primary)]">
        <span>{t("query.common.region")}</span>
        <select
          value={region}
          onChange={(e) => onRegionChange(e.target.value)}
          title={region}
          className="w-[104px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] outline-none focus:border-[var(--primary)]"
        >
          {TRADE_HUBS.map((h) => (
            <option key={h.name} value={h.name}>
              {h.name}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
};
