/** 工业计划表操作条：快速添加/粘贴批量添加、更多新增、筛选、双栏密度、刷新与批量工具。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { openToolWindow } from "../../../lib/desktop";
import { RhineButton, RhineSearchField, RhineSelect } from "../../../components/ui/RhineControls";
import { CATEGORY_OPTIONS, STATUS_OPTIONS, STATUS_OPTION_KEYS } from "../constants";
import type { SuggestHit, TableMode } from "../types";

export interface IndustryToolbarAddGroup {
  quickQuery: string;
  onQuickQueryChange: (value: string) => void;
  quickHits: SuggestHit[];
  onSuggest: (q: string) => Promise<void>;
  onQuickAdd: (nameOrHit: string | SuggestHit) => void;
  onPasteAdd: (raw: string) => Promise<void>;
  moreAddOpen: boolean;
  setMoreAddOpen: React.Dispatch<React.SetStateAction<boolean>>;
  onOpenAddDialog: () => void;
  onOpenResearch: () => void;
  onOpenStartableFill: () => void;
}

export interface IndustryToolbarFilterGroup {
  statusFilter: string;
  onStatusFilterChange: (value: string) => void;
  categoryFilter: string;
  onCategoryFilterChange: (value: string) => void;
  tableMode: TableMode;
  onToggleTableMode: () => void;
  allExpandableGroupIdsLength: number;
  hasExpandedAny: boolean;
  onToggleExpandAll: () => void;
  workbenchOpen: boolean;
  onToggleWorkbenchOpen: () => void;
}

export interface IndustryToolbarBatchGroup {
  refreshing: boolean;
  onRefresh: () => void;
  batchMenuOpen: boolean;
  setBatchMenuOpen: React.Dispatch<React.SetStateAction<boolean>>;
  onAutoBindAll: () => void;
  onAutoAssignChars: () => void;
  onBatchDecomposeMothers: () => void;
  onBatchParallel: () => void;
}

export interface IndustryPlanToolbarProps {
  add: IndustryToolbarAddGroup;
  filters: IndustryToolbarFilterGroup;
  batch: IndustryToolbarBatchGroup;
}

export const IndustryPlanToolbar: React.FC<IndustryPlanToolbarProps> = ({
  add,
  filters,
  batch,
}) => {
  const {
    quickQuery,
    onQuickQueryChange,
    quickHits,
    onSuggest,
    onQuickAdd,
    onPasteAdd,
    moreAddOpen,
    setMoreAddOpen,
    onOpenAddDialog,
    onOpenResearch,
    onOpenStartableFill,
  } = add;
  const {
    statusFilter,
    onStatusFilterChange,
    categoryFilter,
    onCategoryFilterChange,
    tableMode,
    onToggleTableMode,
    allExpandableGroupIdsLength,
    hasExpandedAny,
    onToggleExpandAll,
    workbenchOpen,
    onToggleWorkbenchOpen,
  } = filters;
  const {
    refreshing,
    onRefresh,
    batchMenuOpen,
    setBatchMenuOpen,
    onAutoBindAll,
    onAutoAssignChars,
    onBatchDecomposeMothers,
    onBatchParallel,
  } = batch;
  const { t } = useTranslation();
  const statusLabel = t(STATUS_OPTION_KEYS[statusFilter] ?? statusFilter);
  const categoryLabel = t(
    CATEGORY_OPTIONS.find((o) => o.value === categoryFilter)?.label ?? categoryFilter
  );
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5 px-3 py-1.5 shrink-0 text-[12px]">
      {/* 组 1：新增计划 */}
      <div className="flex items-center gap-1.5 flex-wrap">
        <div
          className="relative"
          onPaste={(e) => {
            const raw = e.clipboardData?.getData("text") || "";
            if (!raw.includes("\n")) return;
            e.preventDefault();
            void onPasteAdd(raw);
          }}
        >
          <RhineSearchField
            value={quickQuery}
            onChange={onQuickQueryChange}
            debounceMs={120}
            onDebouncedChange={(q) => void onSuggest(q)}
            onSubmit={(q) => void onQuickAdd(q)}
            placeholder={t("industry.toolbar.searchPlaceholder")}
            className="w-52"
          />
          {quickHits.length > 0 && (
            <div className="absolute left-0 top-full mt-1 z-40 w-80 max-h-64 overflow-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl">
              {quickHits.map((h) => {
                const hitLabel =
                  h.zh_name && h.en_name ? `${h.zh_name} (${h.en_name})` : h.zh_name || h.en_name;
                return (
                  <button
                    key={h.type_id}
                    type="button"
                    onClick={() => void onQuickAdd(h)}
                    title={hitLabel}
                    className="w-full text-left px-2.5 py-1.5 text-[12px] hover:bg-[var(--bg-hover)] flex items-center justify-between cursor-pointer border-b border-[var(--border)]/30 last:border-b-0"
                  >
                    <span className="truncate" title={hitLabel}>
                      {h.zh_name || h.en_name}
                      {h.en_name && h.zh_name ? (
                        <span className="text-[var(--text-secondary)] ml-1">({h.en_name})</span>
                      ) : null}
                    </span>
                    <span className="text-[10px] text-[var(--primary)] ml-2 shrink-0">{t("industry.toolbar.addSuggestion")}</span>
                  </button>
                );
              })}
            </div>
          )}
        </div>
        <RhineButton
          size="compact"
          variant="primary"
          onClick={() => void onQuickAdd(quickQuery)}
          title={t("industry.toolbar.add")}
        >
          {t("industry.toolbar.add")}
        </RhineButton>
        <div className="relative">
          <RhineButton
            size="compact"
            icon="plus"
            onClick={() => setMoreAddOpen((v) => !v)}
            title={t("industry.toolbar.moreAdd")}
          >
            {t("industry.toolbar.moreAdd")}
          </RhineButton>
          {moreAddOpen && (
            <div
              className="fixed inset-0 z-30"
              onClick={() => setMoreAddOpen(false)}
            />
          )}
          {moreAddOpen && (
            <div className="absolute left-0 top-full mt-1 z-40 w-40 bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl py-1 text-[12px]">
              <button
                type="button"
                onClick={() => {
                  setMoreAddOpen(false);
                  onOpenAddDialog();
                }}
                title={t("industry.toolbar.detailedAdd")}
                className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)]"
              >
                {t("industry.toolbar.detailedAdd")}
              </button>
              <button
                type="button"
                onClick={() => {
                  setMoreAddOpen(false);
                  onOpenResearch();
                }}
                title={t("industry.toolbar.researchAdd")}
                className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)]"
              >
                {t("industry.toolbar.researchAdd")}
              </button>
              <button
                type="button"
                onClick={() => {
                  setMoreAddOpen(false);
                  void openToolWindow("manufacturable", "/window/manufacturable", t("industry.toolbar.manufacturableWindowTitle"), 1040, 680, true);
                }}
                title={t("industry.toolbar.addFromAll")}
                className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)]"
              >
                {t("industry.toolbar.addFromAll")}
              </button>
              <button
                type="button"
                onClick={() => {
                  setMoreAddOpen(false);
                  onOpenStartableFill();
                }}
                title={t("industry.toolbar.fillFromInventory")}
                className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)]"
              >
                {t("industry.toolbar.fillFromInventory")}
              </button>
            </div>
          )}
        </div>
      </div>

      {/* 组 2：筛选与双栏密度 */}
      <div className="flex items-center gap-1.5 flex-wrap">
        <RhineSelect
          size="compact"
          value={statusFilter}
          onChange={onStatusFilterChange}
          title={statusLabel}
          options={STATUS_OPTIONS.map((opt) => ({
            value: opt,
            label: t(STATUS_OPTION_KEYS[opt] ?? opt),
          }))}
          className="min-w-[116px] w-auto"
        />
        <RhineSelect
          size="compact"
          value={categoryFilter}
          onChange={onCategoryFilterChange}
          title={categoryLabel}
          options={CATEGORY_OPTIONS.map((opt) => ({
            value: opt.value,
            label: t(opt.label),
          }))}
          className="min-w-[116px] w-auto"
        />
        <RhineButton
          size="compact"
          onClick={onToggleTableMode}
          title={t("industry.toolbar.toggleTableModeTip")}
        >
          {tableMode === "auto" ? t("industry.toolbar.densityAuto") : tableMode === "full" ? t("industry.toolbar.densityFull") : t("industry.toolbar.densityCompact")}
        </RhineButton>
        {allExpandableGroupIdsLength > 0 && (
          <RhineButton
            size="compact"
            onClick={onToggleExpandAll}
            title={t("industry.toolbar.toggleExpandAllTip")}
          >
            {hasExpandedAny ? t("industry.toolbar.collapseSteps") : t("industry.toolbar.expandSteps")}
          </RhineButton>
        )}
        <RhineButton
          size="compact"
          variant={workbenchOpen ? "primary" : "default"}
          onClick={onToggleWorkbenchOpen}
          title={workbenchOpen ? t("industry.toolbar.hideWorkbench") : t("industry.toolbar.showWorkbench")}
        >
          {workbenchOpen ? t("industry.toolbar.hideWorkbench") : t("industry.toolbar.showWorkbench")}
        </RhineButton>
      </div>

      {/* 组 3：刷新 + 批量工具 */}
      <div className="flex items-center gap-1.5 flex-wrap">
        <RhineButton
          size="compact"
          icon="arrows-clockwise"
          disabled={refreshing}
          onClick={onRefresh}
          title={refreshing ? t("industry.toolbar.refreshing") : t("industry.common.refresh")}
        >
          {refreshing ? t("industry.toolbar.refreshing") : t("industry.common.refresh")}
        </RhineButton>
        <div className="relative">
          <RhineButton
            size="compact"
            onClick={() => setBatchMenuOpen((v) => !v)}
            title={t("industry.toolbar.batchTools")}
          >
            {t("industry.toolbar.batchTools")}
          </RhineButton>
          {batchMenuOpen && (
            <div className="fixed inset-0 z-30" onClick={() => setBatchMenuOpen(false)} />
          )}
          {batchMenuOpen && (
            <div className="absolute right-0 top-full mt-1 z-40 w-44 bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl py-1 text-[12px]">
              <button
                type="button"
                onClick={() => {
                  setBatchMenuOpen(false);
                  onAutoBindAll();
                }}
                title={t("industry.toolbar.autoBindAll")}
                className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)] text-[var(--primary)] font-medium"
              >
                {t("industry.toolbar.autoBindAll")}
              </button>
              <button
                type="button"
                onClick={() => {
                  setBatchMenuOpen(false);
                  onAutoAssignChars();
                }}
                title={t("industry.toolbar.autoAssignChars")}
                className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)]"
              >
                {t("industry.toolbar.autoAssignChars")}
              </button>
              <div className="my-1 border-t border-[var(--border)]/50" />
              <button
                type="button"
                onClick={() => {
                  setBatchMenuOpen(false);
                  onBatchDecomposeMothers();
                }}
                title={t("industry.toolbar.batchDecompose")}
                className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)]"
              >
                {t("industry.toolbar.batchDecompose")}
              </button>
              <button
                type="button"
                onClick={() => {
                  setBatchMenuOpen(false);
                  onBatchParallel();
                }}
                title={t("industry.toolbar.batchParallel")}
                className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)]"
              >
                {t("industry.toolbar.batchParallel")}
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
