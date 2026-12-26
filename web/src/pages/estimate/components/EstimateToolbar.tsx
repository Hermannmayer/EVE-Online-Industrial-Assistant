/** 估价页工具栏与折叠粘贴区：价格/人物/精炼口径切换、行勾选快捷状态与清单粘贴。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { TRADE_HUBS } from "../../../theme/tokens";
import { RhineBadge, RhineButton, RhineInput } from "../../../components/ui/RhineControls";
import { REFINE_MODES } from "../format";

export interface EstimateToolbarProps {
  loading: boolean;
  pasteOpen: boolean;
  rawText: string;
  rowsCount: number;
  hub: string;
  discount: number;
  characters: string[];
  charName: string;
  isPlayerFacility: boolean;
  matchedCount: number;
  selectedCount: number;
  unmatchedCount: number;
  refineFailed: number;
  statusMsg: string;
  onPasteFromClipboard: () => Promise<void>;
  onClearAll: () => void;
  onTogglePaste: () => void;
  onRawTextChange: (value: string) => void;
  onRunParse: (text: string) => Promise<void>;
  onClosePaste: () => void;
  onHubChange: (hub: string) => void;
  onDiscountChange: (raw: string) => void;
  onDiscountCommit: () => void;
  onRefreshPrices: () => Promise<void>;
  onAskAi: () => void;
  onCharNameChange: (name: string) => void;
  onFacilityChange: (isPlayer: boolean) => void;
  onToggleSelectAll: () => void;
}

export function EstimateToolbar({
  loading,
  pasteOpen,
  rawText,
  rowsCount,
  hub,
  discount,
  characters,
  charName,
  isPlayerFacility,
  matchedCount,
  selectedCount,
  unmatchedCount,
  refineFailed,
  statusMsg,
  onPasteFromClipboard,
  onClearAll,
  onTogglePaste,
  onRawTextChange,
  onRunParse,
  onClosePaste,
  onHubChange,
  onDiscountChange,
  onDiscountCommit,
  onRefreshPrices,
  onAskAi,
  onCharNameChange,
  onFacilityChange,
  onToggleSelectAll,
}: EstimateToolbarProps) {
  const { t } = useTranslation();

  return (
    <>
      {/* ── 段 1：工具栏（两行三组，1:1 对齐 EstimatePage.qml）── */}
      <div className="shrink-0 flex flex-col gap-1.5">
        {/* 行 1：数据进出 + 取价口径 */}
        <div className="flex items-center gap-3 flex-wrap">
          <div className="flex items-center gap-2">
            <RhineButton
              size="large"
              variant="primary"
              disabled={loading}
              onClick={() => void onPasteFromClipboard()}
            >
              {loading ? t("estimate.toolbar.calcInProgress") : t("estimate.toolbar.pasteFromClipboard")}
            </RhineButton>
            <RhineButton
              disabled={rowsCount === 0}
              onClick={onClearAll}
            >
              {t("estimate.toolbar.clear")}
            </RhineButton>
            <RhineButton
              size="compact"
              variant={pasteOpen ? "primary" : "ghost"}
              onClick={onTogglePaste}
            >
              {pasteOpen ? t("estimate.toolbar.collapsePaste") : t("estimate.toolbar.manualPaste")}
            </RhineButton>
            <span
              className="text-[12px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-help select-none"
              title={t("estimate.toolbar.helpTitle")}
            >
              {t("estimate.toolbar.helpLink")}
            </span>
          </div>

          <div className="flex-1" />

          <div className="flex items-center gap-4 flex-wrap">
            <label className="inline-flex items-center gap-1.5 text-[12px] text-[var(--text-secondary)]">
              <span>{t("estimate.toolbar.priceHub")}</span>
              <select
                value={hub}
                onChange={(e) => onHubChange(e.target.value)}
                className="w-[132px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
              >
                {TRADE_HUBS.map((h) => (
                  <option key={h.name} value={h.name}>
                    {t(`estimate.hubs.${h.name}`)}
                  </option>
                ))}
              </select>
            </label>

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
                if (e.key === "Enter") onDiscountCommit();
              }}
              className="w-[84px] tabular-nums"
            />

            <RhineButton
              disabled={loading || rowsCount === 0}
              onClick={() => void onRefreshPrices()}
            >
              {t("estimate.toolbar.refreshPrices")}
            </RhineButton>
            <RhineButton
              icon="star"
              disabled={rowsCount === 0}
              onClick={onAskAi}
            >
              {t("estimate.toolbar.aiAdvice")}
            </RhineButton>
          </div>
        </div>

        {/* 行 2：精炼口径 + 行勾选快捷状态 */}
        <div className="flex items-center gap-4 flex-wrap text-[12px]">
          <label className="inline-flex items-center gap-1.5 text-[var(--text-secondary)]">
            <span>{t("estimate.toolbar.character")}</span>
            <select
              value={charName}
              onChange={(e) => onCharNameChange(e.target.value)}
              className="w-[140px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
            >
              {characters.length === 0 ? (
                <option value="">{t("estimate.toolbar.defaultSkills")}</option>
              ) : (
                characters.map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))
              )}
            </select>
          </label>

          <label className="inline-flex items-center gap-1.5 text-[var(--text-secondary)]">
            <span>{t("estimate.toolbar.refineFacility")}</span>
            <select
              value={isPlayerFacility ? "player" : "station"}
              onChange={(e) => onFacilityChange(e.target.value === "player")}
              className="w-[104px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
            >
              {REFINE_MODES.map((m) => (
                <option key={m.key} value={m.isPlayer ? "player" : "station"}>
                  {t(`estimate.refineMode.${m.key}`)}
                </option>
              ))}
            </select>
          </label>

          {matchedCount > 0 && (
            <button
              type="button"
              onClick={onToggleSelectAll}
              className="px-1.5 py-0.5 text-[11px] rounded-[2px] border border-[var(--border)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:border-[var(--primary)]/50 cursor-pointer"
            >
              {selectedCount === matchedCount ? t("estimate.toolbar.deselectAll") : t("estimate.toolbar.selectAllMatched")} ({selectedCount}/{matchedCount})
            </button>
          )}

          {unmatchedCount > 0 && (
            <RhineBadge tone="yellow">{t("estimate.toolbar.unmatchedBadge", { count: unmatchedCount })}</RhineBadge>
          )}
          {refineFailed > 0 && (
            <RhineBadge tone="red">{t("estimate.toolbar.refineFailedBadge", { count: refineFailed })}</RhineBadge>
          )}

          <div className="flex-1" />
          {statusMsg && <span className="text-[11px] text-[var(--text-secondary)] truncate">{statusMsg}</span>}
        </div>
      </div>

      {/* ── 段 2：折叠式粘贴触发与提示区（默认不常驻占高）── */}
      {pasteOpen && (
        <div className="shrink-0 p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] flex flex-col gap-1.5">
          <textarea
            value={rawText}
            onChange={(e) => onRawTextChange(e.target.value)}
            onKeyDown={(e) => {
              if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                e.preventDefault();
                void onRunParse(rawText);
              }
            }}
            placeholder={t("estimate.toolbar.pastePlaceholder")}
            className="h-20 w-full bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] p-2 text-[12px] outline-none focus:border-[var(--primary)] selectable resize-none"
          />
          <div className="flex items-center justify-end gap-2">
            <RhineButton size="compact" onClick={onClosePaste}>
              {t("estimate.dialogs.common.cancel")}
            </RhineButton>
            <RhineButton size="compact" variant="primary" disabled={loading || !rawText.trim()} onClick={() => void onRunParse(rawText)}>
              {t("estimate.toolbar.parseAndAppraise")}
            </RhineButton>
          </div>
        </div>
      )}
    </>
  );
}
