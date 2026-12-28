/**
 * 剪贴板库存导入审查弹窗：渲染预览表、右键菜单及配套确认弹窗。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { fmtNum } from "../../../lib/api";
import { TRADE_HUBS } from "../../../theme/tokens";
import { readFromClipboard } from "../../../lib/desktop";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineBadge, RhineButton, RhineInput, RhineSelect } from "../../ui/RhineControls";
import { RhineContextMenu, type RhineMenuItem } from "../../ui/RhineContextMenu";
import { useTableVirtualizer } from "../../table/useTableVirtualizer";
import { ImportChangeDialog } from "./ImportChangeDialog";
import { HangarPickDialog } from "./HangarPickDialog";
import { useImportReviewController } from "./useImportReviewController";
import { getHangarDisplayLabel, type ImportReviewDialogProps } from "./types";

const HUB_LABEL_KEYS: Record<string, string> = {
  Jita: "dialogs.storage.importReview.hubs.jita",
  Amarr: "dialogs.storage.importReview.hubs.amarr",
  Dodixie: "dialogs.storage.importReview.hubs.dodixie",
  Rens: "dialogs.storage.importReview.hubs.rens",
  Hek: "dialogs.storage.importReview.hubs.hek",
};

export const ImportReviewDialog: React.FC<ImportReviewDialogProps> = (props) => {
  const { t } = useTranslation();
  const {
    open, onOpenChange, hangars,
    hangarId, setHangarId, mode, setMode,
    hub, setHub, discount, setDiscount,
    onlyChanged, setOnlyChanged, rawText, setRawText,
    rows, setRows, unmatched, loading, applying, error,
    selectedIds, setSelectedIds, lastSelIdxRef, menuPos, setMenuPos,
    pickSourceHangar, setPickSourceHangar,
    confirmClearOpen, setConfirmClearOpen,
    changeDialogState, setChangeDialogState,
    runPreview, visibleRows, checkedCount, missingCheckedCount, summaryText,
    applyMarketPricesToSelected, deleteSelectedRows, filterNoChangeRows,
    handlePickedFromHangar, executeApply, handleApplyClick,
    otherHangars, handleRowSelect,
  } = useImportReviewController(props);
  const { scrollRef, indices, topPad, bottomPad } = useTableVirtualizer(visibleRows.length, { estimateSize: 36 });

  return (
    <>
      <RhineDialog
        open={open}
        onOpenChange={onOpenChange}
        title={
          mode === "full"
            ? t("dialogs.storage.importReview.titleFull")
            : t("dialogs.storage.importReview.titleIncremental")
        }
        subtitle={
          mode === "full"
            ? t("dialogs.storage.importReview.subtitleFull")
            : t("dialogs.storage.importReview.subtitleIncremental")
        }
        width={940}
        height={640}
        error={error}
        footer={
          <>
            <RhineButton onClick={() => onOpenChange(false)}>
              {t("dialogs.storage.importReview.cancel")}
            </RhineButton>
            <RhineButton
              variant="primary"
              disabled={applying || checkedCount === 0}
              onClick={handleApplyClick}
            >
              {applying
                ? t("dialogs.storage.importReview.applying")
                : t("dialogs.storage.importReview.confirmImport", { count: checkedCount })}
            </RhineButton>
          </>
        }
      >
        <div className="flex flex-col h-full gap-2.5" style={{ fontSize: "var(--fs-base)" }}>
          {/* 工具栏第 1 行 */}
          <div className="flex items-center gap-2 flex-wrap shrink-0">
            <RhineSelect
              size="compact"
              value={String(hangarId)}
              onChange={(val) => setHangarId(Number(val))}
              options={hangars.map((h) => ({
                value: String(h.id),
                label: t("dialogs.storage.importReview.hangarOption", {
                  hangar: getHangarDisplayLabel(h),
                }),
              }))}
              className="min-w-[160px]"
            />

            <div className="inline-flex border border-[var(--border)] rounded-[2px] overflow-hidden">
              <button
                type="button"
                onClick={() => {
                  setMode("incremental");
                  if (rawText.trim()) void runPreview(rawText, "incremental");
                }}
                style={{ fontSize: "var(--fs-sm)" }}
                className={`px-2.5 py-1 cursor-pointer ${
                  mode === "incremental"
                    ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-medium"
                    : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)]"
                }`}
              >
                {t("dialogs.storage.importReview.modeIncremental")}
              </button>
              <button
                type="button"
                onClick={() => {
                  setMode("full");
                  if (rawText.trim()) void runPreview(rawText, "full");
                }}
                style={{ fontSize: "var(--fs-sm)" }}
                className={`px-2.5 py-1 cursor-pointer ${
                  mode === "full"
                    ? "bg-[var(--accent-yellow)] text-[#0d1015] font-medium"
                    : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)]"
                }`}
              >
                {t("dialogs.storage.importReview.modeFull")}
              </button>
            </div>

            <RhineSelect
              size="compact"
              value={hub}
              onChange={(val) => {
                setHub(val);
                if (rawText.trim()) void runPreview(rawText, mode, val);
              }}
              options={TRADE_HUBS.map((h) => ({
                value: h.name,
                label: t("dialogs.storage.importReview.hubOption", {
                  hub: t(HUB_LABEL_KEYS[h.name] ?? "dialogs.storage.importReview.tradeHub"),
                }),
              }))}
              className="min-w-[140px]"
            />

            <RhineButton
              size="compact"
              onClick={async () => {
                const clip = (await readFromClipboard()) || rawText;
                setRawText(clip);
                await runPreview(clip);
              }}
            >
              {t("dialogs.storage.importReview.readClipboard")}
            </RhineButton>
            <RhineButton size="compact" variant="primary" disabled={loading} onClick={() => void runPreview()}>
              {loading
                ? t("dialogs.storage.importReview.parsing")
                : t("dialogs.storage.importReview.refreshPreview")}
            </RhineButton>
            {unmatched.length > 0 && (
              <RhineBadge tone="yellow">
                {t("dialogs.storage.importReview.unrecognized", { count: unmatched.length })}
              </RhineBadge>
            )}
          </div>

          {/* 工具栏第 2 行 */}
          <div className="flex items-center gap-2 flex-wrap shrink-0">
            <RhineButton
              size="compact"
              onClick={() => setRows((prev) => prev.map((r) => ({ ...r, checked: true })))}
            >
              {t("dialogs.storage.importReview.selectAll")}
            </RhineButton>
            <RhineButton
              size="compact"
              onClick={() => setRows((prev) => prev.map((r) => ({ ...r, checked: false })))}
            >
              {t("dialogs.storage.importReview.clearSelection")}
            </RhineButton>
            <label className="inline-flex items-center gap-1.5 cursor-pointer text-[var(--text-primary)] ml-1">
              <input
                type="checkbox"
                checked={onlyChanged}
                onChange={(e) => setOnlyChanged(e.target.checked)}
                className="accent-[var(--primary)]"
              />
              <span style={{ fontSize: "var(--fs-sm)" }}>
                {t("dialogs.storage.importReview.onlyChanged")}
              </span>
            </label>
            <div className="flex-1" />
            <RhineInput
              label={t("dialogs.storage.importReview.materialMultiplier")}
              type="number"
              min={0.1}
              max={10}
              step={0.05}
              value={discount}
              onChange={(e) => setDiscount(Math.min(10, Math.max(0.1, Number(e.target.value) || 1.0)))}
              className="w-20 text-right tabular-nums"
            />
          </div>

          <textarea
            value={rawText}
            onChange={(e) => setRawText(e.target.value)}
            placeholder={t("dialogs.storage.importReview.placeholder")}
            style={{ fontSize: "var(--fs-base)" }}
            className="h-20 shrink-0 w-full bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] p-2 outline-none focus:border-[var(--primary)] resize-none selectable"
          />

          <div ref={scrollRef} className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
            <table className="w-full border-collapse" style={{ fontSize: "var(--fs-base)" }}>
              <thead className="sticky top-0 z-10 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[var(--text-secondary)]">
                <tr>
                  <th className="p-1.5 w-9 text-center">
                    {t("dialogs.storage.importReview.columnSelect")}
                  </th>
                  <th className="p-1.5 w-10 text-center">
                    {t("dialogs.storage.importReview.columnIcon")}
                  </th>
                  <th className="p-1.5 text-left font-medium">
                    {t("dialogs.storage.importReview.columnName")}
                  </th>
                  <th className="p-1.5 text-right font-medium w-24">
                    {t("dialogs.storage.importReview.columnCurrentQty")}
                  </th>
                  <th className="p-1.5 text-right font-medium w-24">
                    {t("dialogs.storage.importReview.columnDelta")}
                  </th>
                  <th className="p-1.5 text-right font-medium w-28">
                    {t("dialogs.storage.importReview.columnFinalQty")}
                  </th>
                  <th className="p-1.5 text-right font-medium w-32">
                    {t("dialogs.storage.importReview.columnCost")}
                  </th>
                </tr>
              </thead>
              <tbody>
                {visibleRows.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="p-8 text-center text-[var(--text-secondary)]">
                      {rows.length > 0
                        ? t("dialogs.storage.importReview.emptyFiltered")
                        : t("dialogs.storage.importReview.empty")}
                    </td>
                  </tr>
                ) : (
                  <>
                    {topPad > 0 && (
                      <tr aria-hidden="true">
                        <td colSpan={7} style={{ height: topPad, padding: 0, border: 0 }} />
                      </tr>
                    )}
                    {indices.map((idx) => {
                      const r = visibleRows[idx];
                      const isSelected = selectedIds.has(r.type_id);
                    const deltaCls =
                      r.delta > 0
                        ? "text-[var(--accent-green)]"
                        : r.delta < 0
                        ? "text-[var(--accent-red)]"
                        : "text-[var(--text-secondary)]";
                    return (
                      <tr
                        key={r.type_id}
                        onClick={(ev) => handleRowSelect(ev, r, idx)}
                        onContextMenu={(ev) => {
                          ev.preventDefault();
                          if (!selectedIds.has(r.type_id)) {
                            setSelectedIds(new Set([r.type_id]));
                            lastSelIdxRef.current = idx;
                          }
                          setMenuPos({ x: ev.clientX, y: ev.clientY });
                        }}
                        style={{
                          backgroundColor: isSelected
                            ? "var(--row-selected-bg)"
                            : idx % 2 === 1
                            ? "var(--row-stripe-bg)"
                            : undefined,
                        }}
                        className="border-b border-[var(--border)]/40 hover:bg-[var(--row-hover-bg)]"
                      >
                        <td className="p-1 text-center" onClick={(e) => e.stopPropagation()}>
                          <input
                            type="checkbox"
                            checked={r.checked}
                            className="accent-[var(--primary)]"
                            onChange={(e) =>
                              setRows((prev) =>
                                prev.map((it) =>
                                  it.type_id === r.type_id ? { ...it, checked: e.target.checked } : it
                                )
                              )
                            }
                          />
                        </td>
                        <td className="p-1 text-center">
                          <img
                            src={`/api/icons/${r.type_id}.png`}
                            alt=""
                            className="w-6 h-6 mx-auto object-contain"
                            loading="lazy"
                            onError={(e) => {
                              (e.currentTarget as HTMLImageElement).style.visibility = "hidden";
                            }}
                          />
                        </td>
                        <td className="p-1.5 max-w-[300px]">
                          <div className="flex items-center gap-1.5 min-w-0">
                            <span className="truncate">{r.name}</span>
                            {r.missing && (
                              <RhineBadge tone="red">
                                {t("dialogs.storage.importReview.badgeToClear")}
                              </RhineBadge>
                            )}
                            {r.source_hangar_id && (
                              <RhineBadge tone="cyan">
                                {t("dialogs.storage.importReview.badgeCrossHangar", {
                                  hangar: r.source_hangar_label,
                                })}
                              </RhineBadge>
                            )}
                            {r.merged_note && (
                              <span
                                className="text-[var(--text-secondary)] truncate"
                                style={{ fontSize: "var(--fs-xs)" }}
                              >
                                {r.merged_note}
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="p-1.5 text-right tabular-nums text-[var(--text-secondary)]">
                          {fmtNum(r.old_qty)}
                        </td>
                        <td className={`p-1.5 text-right tabular-nums font-medium ${deltaCls}`}>
                          {r.delta > 0 ? `+${fmtNum(r.delta)}` : fmtNum(r.delta)}
                        </td>
                        <td className="p-1 text-right" onClick={(e) => e.stopPropagation()}>
                          <input
                            type="number"
                            min={0}
                            value={r.new_qty}
                            onChange={(e) => {
                              const val = Math.max(0, Math.round(Number(e.target.value) || 0));
                              setRows((prev) =>
                                prev.map((it) =>
                                  it.type_id === r.type_id
                                    ? {
                                        ...it,
                                        new_qty: val,
                                        import_qty: mode === "full" ? val : Math.max(0, val - it.old_qty),
                                        delta: val - it.old_qty,
                                      }
                                    : it
                                )
                              );
                            }}
                            className="w-24 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums"
                          />
                        </td>
                        <td className="p-1 text-right" onClick={(e) => e.stopPropagation()}>
                          <input
                            type="number"
                            min={0}
                            step={0.01}
                            value={r.cost_price}
                            onChange={(e) => {
                              const val = Math.max(0, Number(e.target.value) || 0);
                              setRows((prev) =>
                                prev.map((it) => (it.type_id === r.type_id ? { ...it, cost_price: val } : it))
                              );
                            }}
                            className="w-28 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums"
                          />
                        </td>
                      </tr>
                    );
                    })}
                    {bottomPad > 0 && (
                      <tr aria-hidden="true">
                        <td colSpan={7} style={{ height: bottomPad, padding: 0, border: 0 }} />
                      </tr>
                    )}
                  </>
                )}
              </tbody>
            </table>
          </div>

          <div
            className="shrink-0 flex items-center justify-between gap-2 text-[var(--text-secondary)]"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            <span className="truncate">{summaryText}</span>
            <span className="shrink-0">{t("dialogs.storage.importReview.footerHint")}</span>
          </div>
          {unmatched.length > 0 && (
            <div className="shrink-0 text-[var(--accent-yellow)] truncate" style={{ fontSize: "var(--fs-xs)" }}>
              {t("dialogs.storage.importReview.unmatchedLabel")}
              {unmatched.slice(0, 8).join(t("dialogs.storage.importReview.nameSeparator"))}
              {unmatched.length > 8
                ? t("dialogs.storage.importReview.unmatchedMore", { count: unmatched.length })
                : ""}
            </div>
          )}
        </div>
      </RhineDialog>

      {/* 导入审阅表右键菜单 */}
      <RhineContextMenu
        open={Boolean(menuPos)}
        x={menuPos?.x ?? 0}
        y={menuPos?.y ?? 0}
        onClose={() => setMenuPos(null)}
        items={
          [
            {
              key: "set-sell",
              label: t("dialogs.storage.importReview.menuSetSell"),
              icon: "coins",
              onClick: () => void applyMarketPricesToSelected("sell", 1),
            },
            {
              key: "set-buy",
              label: t("dialogs.storage.importReview.menuSetBuy"),
              icon: "coins",
              onClick: () => void applyMarketPricesToSelected("buy", 1),
            },
            {
              key: "set-avg",
              label: t("dialogs.storage.importReview.menuSetAvg"),
              icon: "coins",
              onClick: () => void applyMarketPricesToSelected("avg", 1),
            },
            { key: "div-1", divider: true },
            {
              key: "delete",
              label:
                selectedIds.size > 1
                  ? t("dialogs.storage.importReview.menuDeleteSelected", { count: selectedIds.size })
                  : t("dialogs.storage.importReview.menuDeleteRow"),
              icon: "trash",
              danger: true,
              onClick: deleteSelectedRows,
            },
            { key: "div-2", divider: true },
            {
              key: "sell-mult",
              label: t("dialogs.storage.importReview.menuSellMultiplier", {
                multiplier: discount.toFixed(2),
              }),
              onClick: () => void applyMarketPricesToSelected("sell", discount),
            },
            {
              key: "buy-mult",
              label: t("dialogs.storage.importReview.menuBuyMultiplier", {
                multiplier: discount.toFixed(2),
              }),
              onClick: () => void applyMarketPricesToSelected("buy", discount),
            },
            ...(otherHangars.length > 0
              ? [
                  { key: "div-3", divider: true },
                  {
                    key: "from-hangar",
                    label: t("dialogs.storage.importReview.menuFromOtherHangar"),
                    icon: "warehouse",
                    children: otherHangars.map((h) => ({
                      key: `hangar-${h.id}`,
                      label: getHangarDisplayLabel(h),
                      onClick: () => setPickSourceHangar(h),
                    })),
                  },
                ]
              : []),
            { key: "div-4", divider: true },
            {
              key: "filter-unchanged",
              label: t("dialogs.storage.importReview.menuFilterUnchanged"),
              onClick: filterNoChangeRows,
            },
          ] satisfies RhineMenuItem[]
        }
      />

      {/* 跨机库选物弹窗 */}
      <HangarPickDialog
        open={Boolean(pickSourceHangar)}
        onOpenChange={(o) => !o && setPickSourceHangar(null)}
        sourceHangar={pickSourceHangar}
        onConfirm={handlePickedFromHangar}
      />

      {/* 全量同步清零二次确认 */}
      <RhineDialog
        open={confirmClearOpen}
        onOpenChange={setConfirmClearOpen}
        title={t("dialogs.storage.importReview.confirmClearTitle")}
        subtitle={t("dialogs.storage.importReview.confirmClearSubtitle")}
        width={440}
        defaultReject
        footer={
          <>
            <RhineButton data-rhine-cancel="" onClick={() => setConfirmClearOpen(false)}>
              {t("dialogs.storage.importReview.cancel")}
            </RhineButton>
            <RhineButton
              variant="danger"
              onClick={() => {
                setConfirmClearOpen(false);
                void executeApply();
              }}
            >
              {t("dialogs.storage.importReview.confirmClearAction")}
            </RhineButton>
          </>
        }
      >
        <div className="space-y-2" style={{ fontSize: "var(--fs-base)" }}>
          <p className="text-[var(--text-primary)]">
            {t("dialogs.storage.importReview.confirmClearPrefix")}{" "}
            <b className="text-[var(--accent-red)]">{missingCheckedCount}</b>{" "}
            {t("dialogs.storage.importReview.confirmClearSuffix")}
          </p>
          <p className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            {t("dialogs.storage.importReview.confirmClearNote")}
          </p>
        </div>
      </RhineDialog>

      {/* 导入完成核账变动表 */}
      <ImportChangeDialog
        open={changeDialogState.open}
        onOpenChange={(o) => setChangeDialogState((prev) => ({ ...prev, open: o }))}
        changes={changeDialogState.changes}
        addedCount={changeDialogState.added}
        movedCount={changeDialogState.moved}
      />
    </>
  );
};
