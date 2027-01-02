/** 估价页工具栏与可折叠手动输入区：价格/人物/精炼口径切换、折扣倍率快捷档、历史回看与拖放解析。 */

import React, { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { TRADE_HUBS } from "../../../theme/tokens";
import { RhineBadge, RhineButton, RhineInput, RhineSelect } from "../../../components/ui/RhineControls";
import { HelpPopover } from "../../../components/ui/HelpPopover";
import { MarketSourceSelect } from "../../../components/commerce/MarketSourceSelect";
import { isImeEnter } from "../../../lib/ime";
import { DISCOUNT_PRESETS, fmtHistoryTime, fmtShortIsk, formatSourceLabel, REFINE_MODES } from "../format";
import type { EstimateHistoryEntry } from "../types";

export interface EstimateToolbarPasteGroup {
  loading: boolean;
  pasteOpen: boolean;
  rawText: string;
  onPasteFromClipboard: () => Promise<void>;
  onClearAll: () => void;
  onTogglePaste: () => void;
  onRawTextChange: (value: string) => void;
  onRunParse: (text: string) => Promise<void>;
  onClosePaste: () => void;
  history: EstimateHistoryEntry[];
  onSelectHistory: (entry: EstimateHistoryEntry) => Promise<void>;
  onClearHistory: () => void;
}

export interface EstimateToolbarParamsGroup {
  hub: string;
  discount: number;
  characters: string[];
  charName: string;
  isPlayerFacility: boolean;
  onHubChange: (hub: string) => void;
  onDiscountChange: (raw: string) => void;
  onDiscountCommit: () => void;
  onDiscountPreset: (value: number) => void;
  onCharNameChange: (name: string) => void;
  onFacilityChange: (isPlayer: boolean) => void;
}

export interface EstimateToolbarStatsGroup {
  rowsCount: number;
  matchedCount: number;
  selectedCount: number;
  unmatchedCount: number;
  refineFailed: number;
  sourceFormat: string;
  fitMeta?: { ship_name: string; fit_name: string } | null;
  fitMultiplier?: number;
  onFitMultiplierChange?: (raw: string) => void;
  onOpenDoctrinePlan?: () => void;
  mergedGroups: number;
  statusMsg: string;
  onToggleSelectAll: () => void;
  onAskAi: () => void;
}

export interface EstimateToolbarProps {
  paste: EstimateToolbarPasteGroup;
  params: EstimateToolbarParamsGroup;
  stats: EstimateToolbarStatsGroup;
}

export function EstimateToolbar({
  paste,
  params,
  stats,
}: EstimateToolbarProps) {
  const {
    loading,
    pasteOpen,
    rawText,
    onPasteFromClipboard,
    onClearAll,
    onTogglePaste,
    onRawTextChange,
    onRunParse,
    onClosePaste,
    history,
    onSelectHistory,
    onClearHistory,
  } = paste;
  const {
    hub,
    discount,
    characters,
    charName,
    isPlayerFacility,
    onHubChange,
    onDiscountChange,
    onDiscountCommit,
    onDiscountPreset,
    onCharNameChange,
    onFacilityChange,
  } = params;
  const {
    rowsCount,
    matchedCount,
    selectedCount,
    unmatchedCount,
    refineFailed,
    sourceFormat,
    fitMeta,
    fitMultiplier = 1,
    onFitMultiplierChange,
    onOpenDoctrinePlan,
    mergedGroups,
    statusMsg,
    onToggleSelectAll,
    onAskAi,
  } = stats;
  const { t } = useTranslation();
  const [dragActive, setDragActive] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const historyRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!historyOpen) return;
    const onDocMouseDown = (e: MouseEvent) => {
      if (historyRef.current && !historyRef.current.contains(e.target as Node)) {
        setHistoryOpen(false);
      }
    };
    const onDocKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setHistoryOpen(false);
    };
    document.addEventListener("mousedown", onDocMouseDown);
    document.addEventListener("keydown", onDocKeyDown);
    return () => {
      document.removeEventListener("mousedown", onDocMouseDown);
      document.removeEventListener("keydown", onDocKeyDown);
    };
  }, [historyOpen]);

  const hubOptions = useMemo(
    () => TRADE_HUBS.map((h) => ({ value: h.name, label: t(`estimate.hubs.${h.name}`) })),
    [t]
  );

  const charOptions = useMemo(() => {
    if (characters.length === 0) {
      return [{ value: "", label: t("estimate.toolbar.defaultSkills") }];
    }
    return characters.map((name) => ({ value: name, label: name }));
  }, [characters, t]);

  const facilityOptions = useMemo(
    () =>
      REFINE_MODES.map((m) => ({
        value: m.isPlayer ? "player" : "station",
        label: t(`estimate.refineMode.${m.key}`),
      })),
    [t]
  );

  const sourceLabel = formatSourceLabel(sourceFormat);

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    const file = e.dataTransfer.files?.[0];
    if (file) {
      const reader = new FileReader();
      reader.onload = () => {
        const content = String(reader.result || "");
        if (content.trim()) {
          onRawTextChange(content);
          void onRunParse(content);
        }
      };
      reader.readAsText(file);
      return;
    }
    const droppedText = e.dataTransfer.getData("text/plain");
    if (droppedText && droppedText.trim()) {
      onRawTextChange(droppedText);
      void onRunParse(droppedText);
    }
  };

  return (
    <>
      {/* ── 段 1：工具栏（两行三组）── */}
      <div className="shrink-0 flex flex-col gap-1.5">
        {/* 行 1：数据进出 + 取价口径 */}
        <div className="flex items-center gap-3 flex-wrap">
          <div className="flex items-center gap-2 flex-wrap">
            <RhineButton
              size="large"
              variant="primary"
              disabled={loading}
              onClick={() => void onPasteFromClipboard()}
            >
              {loading ? t("estimate.toolbar.calcInProgress") : t("estimate.toolbar.pasteFromClipboard")}
            </RhineButton>
            <RhineButton
              size="compact"
              variant={pasteOpen ? "primary" : "ghost"}
              onClick={onTogglePaste}
            >
              {t("estimate.toolbar.manualInput")}
            </RhineButton>
            <RhineButton
              disabled={rowsCount === 0}
              onClick={onClearAll}
            >
              {t("estimate.toolbar.clear")}
            </RhineButton>
            <div ref={historyRef} className="relative">
              <RhineButton
                size="compact"
                variant={historyOpen ? "primary" : "ghost"}
                onClick={() => setHistoryOpen((v) => !v)}
              >
                {t("estimate.toolbar.history")}{history.length > 0 ? ` (${history.length})` : ""}
              </RhineButton>
              {historyOpen && (
                <div className="absolute left-0 top-full mt-1 z-50 w-[340px] max-w-[calc(100vw-24px)] max-h-[300px] overflow-y-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl p-1 flex flex-col gap-0.5">
                  <div className="flex items-center justify-between px-2 py-1 border-b border-[var(--border)] text-[11px] text-[var(--text-secondary)]">
                    <span>{t("estimate.toolbar.recentHistoryTitle")}</span>
                    {history.length > 0 && (
                      <button
                        type="button"
                        onClick={() => onClearHistory()}
                        className="text-[var(--accent-red)] hover:underline cursor-pointer"
                      >
                        {t("estimate.toolbar.clear")}
                      </button>
                    )}
                  </div>
                  {history.length === 0 ? (
                    <div className="px-2 py-3 text-center text-[11px] text-[var(--text-secondary)]">
                      {t("estimate.toolbar.noHistory")}
                    </div>
                  ) : (
                    history.map((entry) => (
                      <button
                        key={entry.id}
                        type="button"
                        onClick={() => {
                          setHistoryOpen(false);
                          void onSelectHistory(entry);
                        }}
                        className="w-full text-left px-2 py-1.5 rounded-[2px] hover:bg-[var(--bg-hover)] transition-colors cursor-pointer flex flex-col gap-0.5"
                      >
                        <div className="flex items-center justify-between gap-2 text-[11px]">
                          <span className="text-[var(--text-primary)] tabular-nums">
                            {fmtHistoryTime(entry.ts)} · {t("estimate.toolbar.historyRowCount", { matched: entry.matchedCount, total: entry.rowCount })}
                          </span>
                          {entry.sourceFormat && (
                            <span className="text-[10px] text-[var(--accent-cyan)] truncate">
                              {formatSourceLabel(entry.sourceFormat)}
                            </span>
                          )}
                        </div>
                        <div className="flex items-center justify-between gap-2 text-[10px] tabular-nums text-[var(--text-secondary)]">
                          <span>{t("estimate.toolbar.sellShort", { value: fmtShortIsk(entry.sellTotal) })}</span>
                          <span>{t("estimate.toolbar.buyShort", { value: fmtShortIsk(entry.buyTotal) })}</span>
                          <span className="truncate max-w-[140px] opacity-80">
                            {entry.rawText.split(/\r?\n/)[0]}
                          </span>
                        </div>
                      </button>
                    ))
                  )}
                </div>
              )}
            </div>
            <HelpPopover label={t("estimate.toolbar.helpLink")}>
              <div className="whitespace-pre-line text-[11px]">{t("estimate.toolbar.helpTitle")}</div>
            </HelpPopover>
          </div>

          <div className="flex-1" />

          <div className="flex items-center gap-3 flex-wrap">
            <div className="inline-flex items-center gap-1.5 text-[12px] text-[var(--text-secondary)]">
              <span>{t("estimate.toolbar.priceHub")}</span>
              <MarketSourceSelect
                ariaLabel={t("estimate.toolbar.priceHub")}
                value={hub}
                onChange={(val) => onHubChange(val)}
                valueMode="hub_or_source_id"
                className="w-[144px]"
              />
            </div>

            <RhineInput
              label={t("estimate.toolbar.discount")}
              type="number"
              step={0.01}
              min={0.01}
              max={10}
              value={discount}
              onChange={(e) => onDiscountChange(e.target.value)}
              onBlur={() => onDiscountCommit()}
              onKeyDown={(e) => {
                if (!isImeEnter(e) && e.key === "Enter") onDiscountCommit();
              }}
              className="w-[78px] tabular-nums"
            />

            <div className="inline-flex items-center gap-1">
              {DISCOUNT_PRESETS.map((preset) => {
                const active = Math.abs(discount - preset.value) < 0.001;
                return (
                  <button
                    key={preset.label}
                    type="button"
                    title={t("estimate.toolbar.discountPresetTitle")}
                    onClick={() => onDiscountPreset(preset.value)}
                    className={`h-[24px] px-2 text-[11px] rounded-[var(--radius-control)] border tabular-nums transition-colors cursor-pointer ${
                      active
                        ? "border-[var(--primary)]/50 bg-[var(--primary)]/16 text-[var(--primary)] font-medium"
                        : "border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:border-[var(--primary)]/50"
                    }`}
                  >
                    {preset.label}
                  </button>
                );
              })}
            </div>

            <RhineButton
              icon="star"
              disabled={rowsCount === 0}
              onClick={onAskAi}
            >
              {t("estimate.toolbar.aiAdvice")}
            </RhineButton>
          </div>
        </div>

        {/* 行 2：精炼口径 + 来源/合并徽标 + 行勾选快捷状态 */}
        <div className="flex items-center gap-3 flex-wrap text-[12px]">
          <div className="inline-flex items-center gap-1.5 text-[var(--text-secondary)]">
            <span>{t("estimate.toolbar.character")}</span>
            <RhineSelect
              ariaLabel={t("estimate.toolbar.character")}
              value={charName}
              onChange={onCharNameChange}
              options={charOptions}
              className="w-[140px]"
            />
          </div>

          <div className="inline-flex items-center gap-1.5 text-[var(--text-secondary)]">
            <span>{t("estimate.toolbar.refineFacility")}</span>
            <RhineSelect
              ariaLabel={t("estimate.toolbar.refineFacility")}
              value={isPlayerFacility ? "player" : "station"}
              onChange={(val) => onFacilityChange(val === "player")}
              options={facilityOptions}
              className="w-[110px]"
            />
          </div>

          {matchedCount > 0 && (
            <button
              type="button"
              onClick={onToggleSelectAll}
              className="px-1.5 py-0.5 text-[11px] rounded-[2px] border border-[var(--border)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:border-[var(--primary)]/50 cursor-pointer"
            >
              {selectedCount === matchedCount ? t("estimate.toolbar.deselectAll") : t("estimate.toolbar.selectAllMatched")} ({selectedCount}/{matchedCount})
            </button>
          )}

          {sourceLabel && (
            <RhineBadge tone="cyan">{t("estimate.toolbar.sourceBadge", { label: sourceLabel })}</RhineBadge>
          )}
          {sourceFormat.toLowerCase() === "eft" && (
            <div className="inline-flex items-center gap-1.5">
              {fitMeta?.fit_name && (
                <RhineBadge tone="green">{fitMeta.fit_name}</RhineBadge>
              )}
              <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
                <span>×</span>
                <input
                  type="number"
                  min={1}
                  max={999}
                  aria-label={t("estimate.doctrine.fitSetsLabel")}
                  value={fitMultiplier}
                  onChange={(e) => onFitMultiplierChange?.(e.target.value)}
                  className="w-[54px] h-[22px] px-1 text-right tabular-nums bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
                />
                <span>{t("estimate.doctrine.setsUnit")}</span>
              </label>
              <RhineButton
                size="compact"
                variant="soft"
                disabled={matchedCount === 0}
                onClick={() => onOpenDoctrinePlan?.()}
              >
                {t("estimate.doctrine.openPlanBtn")}
              </RhineButton>
            </div>
          )}
          {mergedGroups > 0 && (
            <RhineBadge tone="neutral">{t("estimate.toolbar.mergedGroupsBadge", { count: mergedGroups })}</RhineBadge>
          )}
          {unmatchedCount > 0 && (
            <RhineBadge tone="yellow">{t("estimate.toolbar.unmatchedBadge", { count: unmatchedCount })}</RhineBadge>
          )}
          {refineFailed > 0 && (
            <RhineBadge tone="red">{t("estimate.toolbar.refineFailedBadge", { count: refineFailed })}</RhineBadge>
          )}

          <div className="flex-1" />
          {statusMsg && (
            <span className="text-[11px] text-[var(--text-secondary)] truncate" title={statusMsg}>
              {statusMsg}
            </span>
          )}
        </div>
      </div>

      {/* ── 段 2：可折叠手动输入区（点击「手动输入」展开，支持 Ctrl+Enter 与拖入文本/文件）── */}
      {pasteOpen && (
        <div
          onDragOver={(e) => {
            e.preventDefault();
            if (!dragActive) setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={handleDrop}
          className={`shrink-0 px-2 py-1.5 bg-[var(--bg-surface)] border rounded-[2px] flex flex-col gap-1.5 transition-colors ${
            dragActive ? "border-[var(--primary)] bg-[var(--primary)]/10" : "border-[var(--border)]"
          }`}
        >
          <div className="flex items-center justify-between gap-2 text-[11px] text-[var(--text-secondary)]">
            <span>{t("estimate.toolbar.manualInputHint")}</span>
            <div className="flex items-center gap-1.5">
              {rawText && (
                <RhineButton size="compact" variant="ghost" onClick={() => onRawTextChange("")}>
                  {t("estimate.toolbar.clearText")}
                </RhineButton>
              )}
              <RhineButton size="compact" onClick={onClosePaste}>
                {t("estimate.toolbar.collapse")}
              </RhineButton>
              <RhineButton
                size="compact"
                variant="primary"
                disabled={loading || !rawText.trim()}
                onClick={() => void onRunParse(rawText)}
              >
                {t("estimate.toolbar.parseAndAppraise")}
              </RhineButton>
            </div>
          </div>
          <textarea
            value={rawText}
            onChange={(e) => onRawTextChange(e.target.value)}
            onKeyDown={(e) => {
              if (isImeEnter(e)) return;
              if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                e.preventDefault();
                if (!loading && rawText.trim()) {
                  void onRunParse(rawText);
                }
              }
            }}
            placeholder={t("estimate.toolbar.pastePlaceholder")}
            className="h-24 w-full bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] p-2 text-[12px] outline-none focus:border-[var(--primary)] selectable resize-none"
          />
        </div>
      )}
    </>
  );
}
