/**
 * 合同页顶栏工具条：可持久化「我的星域」管理下拉与角色税率徽标。
 */

import React, { useEffect, useState, type Dispatch, type RefObject, type SetStateAction } from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge, RhineButton, RhineSearchField, RhineSelect } from "../../../components/ui/RhineControls";
import type { RegionSuggestItem, SavedRegion, TaxProfileInfo } from "../types";

export interface ContractToolbarProps {
  savedRegions: SavedRegion[];
  selectedRegionIds: number[];
  regionLabel: string;
  regionQuery: string;
  regionSuggests: RegionSuggestItem[];
  regionBoxRef: RefObject<HTMLDivElement | null>;
  charName: string;
  charOptions: string[];
  taxProfile: TaxProfileInfo;
  setRegionQuery: Dispatch<SetStateAction<string>>;
  setRegionSuggests: Dispatch<SetStateAction<RegionSuggestItem[]>>;
  addSavedRegion: (item: RegionSuggestItem, switchOnly?: boolean) => void;
  removeSavedRegion: (id: number) => void;
  toggleSelectRegion: (id: number) => void;
  selectOnlyRegion: (id: number) => void;
  selectAllSavedRegions: () => void;
  selectUniverseAll: () => void;
  setCharName: Dispatch<SetStateAction<string>>;
}

export const ContractToolbar: React.FC<ContractToolbarProps> = ({
  savedRegions,
  selectedRegionIds,
  regionLabel,
  regionQuery,
  regionSuggests,
  regionBoxRef,
  charName,
  charOptions,
  taxProfile,
  setRegionQuery,
  setRegionSuggests,
  addSavedRegion,
  removeSavedRegion,
  toggleSelectRegion,
  selectOnlyRegion,
  selectAllSavedRegions,
  selectUniverseAll,
  setCharName,
}) => {
  const { t, i18n } = useTranslation();
  const isEn = i18n.resolvedLanguage === "en-US";
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    if (!menuOpen) return;
    const onDown = (e: MouseEvent) => {
      if (regionBoxRef.current && !regionBoxRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    };
    window.addEventListener("mousedown", onDown);
    return () => window.removeEventListener("mousedown", onDown);
  }, [menuOpen, regionBoxRef]);

  const savedIdSet = new Set(savedRegions.map((r) => r.region_id));
  const selectedIdSet = new Set(selectedRegionIds);

  const displayRegionText = (() => {
    if (selectedRegionIds.length === 0) return t("contract.region.allUniverse");
    if (selectedRegionIds.length === 1) {
      const found = savedRegions.find((r) => r.region_id === selectedRegionIds[0]);
      if (found) {
        if (isEn) return found.en_name || found.name;
        return found.en_name ? `${found.name} (${found.en_name})` : found.name;
      }
      return regionLabel || String(selectedRegionIds[0]);
    }
    return t("contract.region.selectedCount", { count: selectedRegionIds.length });
  })();

  return (
    <div className="flex items-center gap-2 px-3 pt-2 pb-1 shrink-0 flex-wrap text-[12px]">
      <span className="text-[var(--text-secondary)]">{t("contract.toolbar.regionLabel")}</span>

      <div ref={regionBoxRef} className="relative">
        <button
          type="button"
          onClick={() => setMenuOpen((v) => !v)}
          className="inline-flex items-center justify-between gap-2 min-w-[168px] max-w-[240px] h-[28px] px-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] hover:border-[var(--primary)]/60 rounded-[2px] text-[12px] text-[var(--text-primary)] cursor-pointer transition-colors"
        >
          <span className="truncate font-medium">{displayRegionText}</span>
          <span className="text-[10px] text-[var(--text-secondary)] shrink-0">
            {menuOpen ? "▲" : "▼"}
          </span>
        </button>

        {menuOpen && (
          <div className="absolute left-0 top-full mt-1 z-50 w-[330px] bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl flex flex-col overflow-hidden">
            <div className="p-2 border-b border-[var(--border)]/70 bg-[var(--bg-surface-light)]/50">
              <RhineSearchField
                value={regionQuery}
                onChange={setRegionQuery}
                placeholder={t("contract.toolbar.searchRegionPlaceholder")}
                className="w-full"
              />
              {regionQuery.trim() && (
                <div className="mt-1.5 max-h-[160px] overflow-y-auto border border-[var(--border)]/60 rounded-[2px] bg-[var(--bg-surface)] divide-y divide-[var(--border)]/40">
                  {regionSuggests.length === 0 ? (
                    <div className="px-2.5 py-2 text-[11px] text-[var(--text-secondary)]">
                      {t("contract.toolbar.noMatchingRegion")}
                    </div>
                  ) : (
                    regionSuggests.map((s) => {
                      const alreadySaved = savedIdSet.has(s.region_id);
                      return (
                        <div
                          key={s.region_id}
                          className="flex items-center justify-between gap-1.5 px-2 py-1 text-[11px] hover:bg-[var(--bg-hover)]"
                        >
                          <div className="min-w-0 truncate">
                            {isEn ? (
                              <span className="text-[var(--text-primary)] font-medium">{s.en_name || s.name}</span>
                            ) : (
                              <>
                                <span className="text-[var(--text-primary)] font-medium">{s.name}</span>
                                <span className="text-[var(--text-secondary)] ml-1">({s.en_name})</span>
                              </>
                            )}
                          </div>
                          <div className="flex items-center gap-1 shrink-0">
                            {!alreadySaved && (
                              <button
                                type="button"
                                onClick={() => {
                                  addSavedRegion(s, false);
                                  setRegionQuery("");
                                  setRegionSuggests([]);
                                }}
                                className="px-1.5 py-0.5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] hover:border-[var(--primary)] text-[10px] cursor-pointer"
                              >
                                {t("contract.toolbar.addBtn")}
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() => {
                                addSavedRegion(s, true);
                                setRegionQuery("");
                                setRegionSuggests([]);
                                setMenuOpen(false);
                              }}
                              className="px-1.5 py-0.5 rounded-[2px] border border-[var(--primary)]/60 bg-[var(--primary)]/15 text-[var(--primary)] hover:bg-[var(--primary)]/25 text-[10px] cursor-pointer"
                            >
                              {alreadySaved ? t("contract.toolbar.switchBtn") : t("contract.toolbar.addAndSwitchBtn")}
                            </button>
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>
              )}
            </div>

            <div className="px-2.5 py-1 text-[10px] text-[var(--text-secondary)] bg-[var(--bg-surface)] border-b border-[var(--border)]/50 flex items-center justify-between">
              <span>{t("contract.toolbar.myRegionsHint")}</span>
              <span className="tabular-nums">
                {selectedRegionIds.length === 0 ? t("contract.region.allUniverse") : `${selectedRegionIds.length}/${savedRegions.length}`}
              </span>
            </div>

            <div className="max-h-[240px] overflow-y-auto divide-y divide-[var(--border)]/30">
              {savedRegions.map((r) => {
                const checked = selectedIdSet.has(r.region_id);
                return (
                  <div
                    key={r.region_id}
                    className={`flex items-center justify-between gap-2 px-2.5 py-1.5 text-[12px] hover:bg-[var(--bg-hover)] transition-colors ${
                      checked ? "bg-[var(--primary)]/8" : ""
                    }`}
                  >
                    <label className="flex items-center gap-2 min-w-0 flex-1 cursor-pointer select-none">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleSelectRegion(r.region_id)}
                        className="accent-[var(--primary)] shrink-0 cursor-pointer"
                      />
                      {isEn ? (
                        <span className="truncate font-medium">{r.en_name || r.name}</span>
                      ) : (
                        <>
                          <span className="truncate font-medium">{r.name}</span>
                          {r.en_name && (
                            <span className="text-[11px] text-[var(--text-secondary)] truncate">
                              ({r.en_name})
                            </span>
                          )}
                        </>
                      )}
                    </label>
                    <div className="flex items-center gap-1 shrink-0">
                      <button
                        type="button"
                        onClick={() => {
                          selectOnlyRegion(r.region_id);
                          setMenuOpen(false);
                        }}
                        className="px-1.5 py-0.5 rounded-[2px] border border-[var(--border)] text-[10px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:border-[var(--primary)] cursor-pointer"
                      >
                        {t("contract.toolbar.onlyThis")}
                      </button>
                      {!r.isDefault && (
                        <button
                          type="button"
                          title={t("contract.toolbar.removeRegionTip")}
                          onClick={() => removeSavedRegion(r.region_id)}
                          className="w-[18px] h-[18px] rounded-[2px] text-[12px] leading-none text-[var(--text-secondary)] hover:text-[var(--accent-red)] hover:bg-[var(--accent-red)]/10 cursor-pointer"
                        >
                          ×
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>

            <div className="flex items-center justify-between gap-2 px-2.5 py-1.5 border-t border-[var(--border)] bg-[var(--bg-surface-light)]/50">
              <div className="flex items-center gap-1.5">
                <RhineButton size="compact" onClick={() => selectAllSavedRegions()}>
                  {t("contract.toolbar.selectAllSaved")}
                </RhineButton>
                <RhineButton
                  size="compact"
                  variant={selectedRegionIds.length === 0 ? "primary" : "default"}
                  onClick={() => {
                    selectUniverseAll();
                    setMenuOpen(false);
                  }}
                >
                  {t("contract.region.allUniverse")}
                </RhineButton>
              </div>
              <RhineButton size="compact" onClick={() => setMenuOpen(false)}>
                {t("contract.toolbar.done")}
              </RhineButton>
            </div>
          </div>
        )}
      </div>

      <span className="w-[1px] h-4 bg-[var(--border)] mx-0.5" />

      <RhineSelect
        ariaLabel={t("contract.toolbar.taxCharAria")}
        value={charName}
        onChange={setCharName}
        options={[
          { value: "", label: t("contract.toolbar.defaultTaxChar") },
          ...charOptions.map((name) => ({ value: name, label: name })),
        ]}
        className="min-w-[132px] max-w-[155px]"
      />

      <RhineBadge tone="cyan">
        {t("contract.toolbar.taxBadge", { pct: (taxProfile.sales_tax_rate * 100).toFixed(2) })}
      </RhineBadge>
      <RhineBadge tone="neutral">
        {t("contract.toolbar.brokerBadge", { pct: (taxProfile.broker_fee_rate * 100).toFixed(2) })}
      </RhineBadge>
    </div>
  );
};
