/** 关注列表面板顶部搜索与添加关注工具条。 */

import React from "react";
import { useTranslation } from "react-i18next";
import type { RefObject } from "react";
import { RhineBadge, RhineButton, RhineInput, RhineSearchField } from "../../../../components/ui/RhineControls";
import type { HubOption, PickedItem, SuggestItem } from "../../types/watchlist";

export interface WatchlistToolbarProps {
  searchText: string;
  suggests: SuggestItem[];
  suggestOpen: boolean;
  pickedItem: PickedItem | null;
  hubs: HubOption[];
  addRegion: string;
  addNote: string;
  addHint: string;
  adding: boolean;
  searchWrapRef: RefObject<HTMLDivElement | null>;
  onSearchChange: (value: string) => void;
  onPickSuggestion: (item: SuggestItem) => void;
  onAddRegionChange: (value: string) => void;
  onAddNoteChange: (value: string) => void;
  onAdd: () => Promise<void>;
}

export const WatchlistToolbar: React.FC<WatchlistToolbarProps> = ({
  searchText,
  suggests,
  suggestOpen,
  pickedItem,
  hubs,
  addRegion,
  addNote,
  addHint,
  adding,
  searchWrapRef,
  onSearchChange,
  onPickSuggestion,
  onAddRegionChange,
  onAddNoteChange,
  onAdd,
}) => {
  const { t } = useTranslation();
  return (
  <div className="shrink-0 flex flex-wrap items-center gap-2 px-2.5 py-2 bg-[var(--bg-surface)]/92 border border-[var(--border)] rounded-[2px]">
    <div ref={searchWrapRef} className="relative">
      <RhineSearchField
        value={searchText}
        onChange={onSearchChange}
        onSubmit={() => void onAdd()}
        placeholder={t("monitor.watchlist.searchPlaceholder")}
        debounceMs={150}
        className="w-64"
      />
      {suggestOpen && suggests.length > 0 && (
        <div className="absolute left-0 top-full mt-1 w-80 max-h-60 overflow-auto z-40 bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-xl py-1">
          {suggests.map((s) => {
            const label = s.zh_name || s.name || s.text || s.en_name || `Type #${s.type_id}`;
            return (
              <button
                key={s.type_id}
                type="button"
                onClick={() => onPickSuggestion(s)}
                className="w-full text-left px-2.5 py-1.5 hover:bg-[var(--bg-hover)] flex items-center justify-between gap-2 cursor-pointer"
                style={{ fontSize: "var(--fs-base)" }}
              >
                <span className="truncate text-[var(--text-primary)]">{label}</span>
                <span className="text-[var(--text-secondary)] shrink-0 tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
                  #{s.type_id}
                </span>
              </button>
            );
          })}
        </div>
      )}
    </div>

    {pickedItem && (
      <RhineBadge tone="primary">
        {t("monitor.watchlist.picked", { name: pickedItem.name })}
      </RhineBadge>
    )}

    <label className="inline-flex items-center gap-1.5 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-base)" }}>
      <span>{t("monitor.watchlist.regionLabel")}</span>
      <select
        value={addRegion}
        onChange={(e) => onAddRegionChange(e.target.value)}
        className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
        style={{ fontSize: "var(--fs-base)" }}
      >
        {hubs.map((h) => (
          <option key={h.region_id} value={h.name}>
            {h.name}
          </option>
        ))}
      </select>
    </label>

    <RhineInput
      label={t("monitor.watchlist.note")}
      value={addNote}
      onChange={(e) => onAddNoteChange(e.target.value)}
      placeholder={t("monitor.watchlist.optional")}
      className="w-36"
      onKeyDown={(e) => {
        if (e.key === "Enter") void onAdd();
      }}
    />

    <RhineButton variant="primary" disabled={adding} onClick={() => void onAdd()}>
      {adding ? t("monitor.watchlist.adding") : t("monitor.watchlist.add")}
    </RhineButton>

    {addHint && (
      <span className="text-[var(--accent-yellow)]" style={{ fontSize: "var(--fs-sm)" }}>
        {addHint}
      </span>
    )}
  </div>
  );
};
