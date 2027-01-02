/** 蓝图剪贴板导入审核与差异对比弹窗。 */

import React, { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiSend } from "../../../lib/api";
import { readFromClipboard } from "../../../lib/desktop";
import { RhineBadge, RhineButton, RhineSelect } from "../../ui/RhineControls";
import { RhineDialog } from "../../ui/RhineDialog";
import { useTableVirtualizer } from "../../table/useTableVirtualizer";
import {
  BlueprintImportChangeDialog,
  getHangarDisplayLabel,
  type BlueprintImportChangeItem,
} from "../StorageDialogs";
import {
  normalizeBpMode,
  type BpApplyResponse,
  type BpImportMode,
  type BpPreviewResponse,
  type BpPreviewRow,
} from "./blueprintImportTypes";
import type { HangarRow } from "./types";

/* ============================================================================
 * 2. 蓝图剪贴板导入审核与差异对比弹窗 (BlueprintImportReviewDialog)
 * ========================================================================== */

export const BlueprintImportReviewDialog: React.FC<{
  open: boolean;
  hangars: HangarRow[];
  defaultHangarId?: number;
  onOpenChange: (o: boolean) => void;
  onApplied: (count: number) => void;
  onError: (msg: string) => void;
}> = ({ open, hangars, defaultHangarId, onOpenChange, onApplied, onError }) => {
  const { t } = useTranslation();
  const [text, setText] = useState("");
  const [hangarId, setHangarId] = useState<number>(defaultHangarId ?? 1);
  const [mode, setMode] = useState<BpImportMode>("full");
  const [rows, setRows] = useState<BpPreviewRow[]>([]);
  const [filteredMaterials, setFilteredMaterials] = useState(0);
  const [unresolvedCount, setUnresolvedCount] = useState(0);
  const [unmatched, setUnmatched] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState(false);
  const [changeOpen, setChangeOpen] = useState(false);
  const [changes, setChanges] = useState<BlueprintImportChangeItem[]>([]);
  const [changeStatus, setChangeStatus] = useState("");

  const wasOpenRef = useRef(false);

  useEffect(() => {
    if (!open) {
      wasOpenRef.current = false;
      return;
    }
    if (wasOpenRef.current) return;
    wasOpenRef.current = true;

    const targetHangarId = defaultHangarId ?? hangars[0]?.id ?? 1;
    setHangarId(targetHangarId);
    setRows([]);
    setFilteredMaterials(0);
    setUnresolvedCount(0);
    setUnmatched([]);

    let cancelled = false;
    void (async () => {
      const clip = await readFromClipboard();
      if (cancelled) return;
      if (clip.trim()) {
        setText(clip);
        await handlePreview(clip, mode, targetHangarId);
      } else {
        setText("");
      }
    })();

    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, defaultHangarId, hangars]);

  const effectiveMode = normalizeBpMode(mode);

  const previewReqIdRef = useRef(0);

  useEffect(() => {
    if (!open) {
      previewReqIdRef.current += 1;
    }
    return () => {
      previewReqIdRef.current += 1;
    };
  }, [open]);

  const handlePreview = async (overrideText?: string, overrideMode?: BpImportMode, overrideHangarId?: number) => {
    const payloadText = overrideText ?? text;
    if (!payloadText.trim()) return;
    const reqId = ++previewReqIdRef.current;
    const reqMode = normalizeBpMode(overrideMode ?? mode);
    const reqHangarId = overrideHangarId ?? hangarId;
    setLoading(true);
    try {
      const res = await apiSend<BpPreviewResponse>(
        "POST",
        "/api/inventory/blueprints/import-preview",
        { text: payloadText, hangar_id: reqHangarId, mode: reqMode }
      );
      if (reqId !== previewReqIdRef.current) return;
      const list = Array.isArray(res.items) ? res.items : [];
      setRows(
        list.map((r) => {
          const isChecked = r.selected ?? r.checked ?? true;
          const bpid = Number(r.blueprint_type_id ?? r.type_id ?? 0);
          const meVal = Number(r.me_level ?? r.me ?? 0);
          const teVal = Number(r.te_level ?? r.te ?? 0);
          const clipQty = Number(r.quantity ?? r.qty ?? (Array.isArray(r.clip_runs) ? r.clip_runs.length : 0));
          const exQty = Number(r.existing_qty ?? 0);
          const targetQty = Number(r.target_qty ?? (reqMode === "incremental" ? exQty + clipQty : clipQty));
          const deltaVal = Number(r.delta ?? targetQty - exQty);
          const occ = Number(r.occupied_count ?? 0);
          const pendingOcc = Number(r.pending_occupied_count ?? 0);
          return {
            ...r,
            blueprint_type_id: bpid,
            type_id: bpid,
            me: meVal,
            te: teVal,
            me_level: meVal,
            te_level: teVal,
            quantity: clipQty,
            qty: clipQty,
            existing_qty: exQty,
            target_qty: targetQty,
            delta: deltaVal,
            occupied_count: occ,
            pending_occupied_count: pendingOcc,
            blocked: Boolean(r.blocked ?? (occ >= exQty && exQty > 0 && deltaVal < 0)),
            selected: Boolean(isChecked),
            checked: Boolean(isChecked),
          };
        })
      );
      setFilteredMaterials(Number(res.filtered_materials ?? 0));
      setUnresolvedCount(Number(res.unresolved_count ?? 0));
      setUnmatched(Array.isArray(res.unmatched) ? res.unmatched : []);
    } catch (err) {
      if (reqId === previewReqIdRef.current) {
        onError(String(err));
      }
    } finally {
      if (reqId === previewReqIdRef.current) {
        setLoading(false);
      }
    }
  };

  const toggleRow = (idx: number, nextChecked: boolean) => {
    setRows((prev) =>
      prev.map((r, i) => {
        if (i !== idx) return r;
        if (r.blocked && nextChecked) return r;
        return { ...r, selected: nextChecked, checked: nextChecked };
      })
    );
  };

  const updateTargetQty = (idx: number, raw: string) => {
    const parsed = Math.max(0, Math.floor(Number(raw) || 0));
    setRows((prev) =>
      prev.map((r, i) => {
        if (i !== idx) return r;
        const delta = parsed - r.existing_qty;
        const blocked = r.occupied_count >= r.existing_qty && r.existing_qty > 0 && delta < 0;
        const diff_status: BpPreviewRow["diff_status"] =
          r.existing_qty === 0
            ? "new"
            : delta < 0
            ? "delete"
            : delta > 0
            ? "update"
            : "same";
        return {
          ...r,
          target_qty: parsed,
          delta,
          diff_status,
          blocked,
          selected: blocked ? false : r.selected,
          checked: blocked ? false : r.checked,
        };
      })
    );
  };

  const selectAll = () => {
    setRows((prev) =>
      prev.map((r) => (r.blocked ? r : { ...r, selected: true, checked: true }))
    );
  };

  const deselectAll = () => {
    setRows((prev) => prev.map((r) => ({ ...r, selected: false, checked: false })));
  };

  const selectedRows = useMemo(() => rows.filter((r) => r.selected), [rows]);
  const totalClipQty = useMemo(() => rows.reduce((s, r) => s + r.quantity, 0), [rows]);
  const totalExistingQty = useMemo(() => rows.reduce((s, r) => s + r.existing_qty, 0), [rows]);
  const selectedDeltaQty = useMemo(() => selectedRows.reduce((s, r) => s + r.delta, 0), [selectedRows]);
  const blockedCount = useMemo(() => rows.filter((r) => r.blocked).length, [rows]);
  const deleteCount = useMemo(() => rows.filter((r) => r.diff_status === "delete").length, [rows]);
  const newCount = useMemo(() => rows.filter((r) => r.diff_status === "new").length, [rows]);
  const updateCount = useMemo(() => rows.filter((r) => r.diff_status === "update").length, [rows]);
  const {
    scrollRef: rowsScrollRef,
    indices: rowIndices,
    topPad: rowsTopPad,
    bottomPad: rowsBottomPad,
  } = useTableVirtualizer(rows.length, { estimateSize: 34 });

  const handleApply = async () => {
    if (selectedRows.length === 0) return;
    setApplying(true);
    try {
      const res = await apiSend<BpApplyResponse>("POST", "/api/inventory/blueprints/import-apply", {
        hangar_id: hangarId,
        mode: effectiveMode,
        items: rows.map((r) => ({
          ...r,
          selected: r.selected && !r.blocked,
          checked: r.selected && !r.blocked,
        })),
      });
      const appliedCount = Number(res.applied ?? (Number(res.added ?? 0) + Number(res.removed ?? 0)));
      const blockedApplied = Number(res.blocked ?? 0);
      onApplied(appliedCount);
      setChanges(Array.isArray(res.changes) ? res.changes : []);
      const statusParts = [
        t("dialogs.extended.blueprintImportReview.statusAdded", { count: Number(res.added ?? 0) }),
        t("dialogs.extended.blueprintImportReview.statusRemoved", { count: Number(res.removed ?? 0) }),
      ];
      if (blockedApplied > 0) {
        statusParts.push(
          t("dialogs.extended.blueprintImportReview.statusBlocked", { count: blockedApplied })
        );
      }
      setChangeStatus(statusParts.join(t("dialogs.extended.blueprintImportReview.statusSeparator")));
      setChangeOpen(true);
      setText("");
      setRows([]);
      setFilteredMaterials(0);
      setUnresolvedCount(0);
      setUnmatched([]);
      onOpenChange(false);
    } catch (err) {
      onError(String(err));
    } finally {
      setApplying(false);
    }
  };

  return (
    <>
      <RhineDialog
        open={open}
        onOpenChange={onOpenChange}
        title={t("dialogs.extended.blueprintImportReview.title")}
        subtitle={t("dialogs.extended.blueprintImportReview.subtitle")}
        width={900}
        footer={
          <div className="flex items-center justify-between w-full gap-2 flex-wrap">
            <span className="text-[11px] text-[var(--text-secondary)]">
              {t("dialogs.extended.blueprintImportReview.selectedPrefix")}{" "}
              <b className="text-[var(--text-bright)]">{selectedRows.length}</b> / {rows.length}{" "}
              {t("dialogs.extended.blueprintImportReview.groups")}
              {rows.length > 0 && (
                <>
                  {" "}
                  {t("dialogs.extended.blueprintImportReview.clipboardPrefix")}{" "}
                  <b className="text-[var(--text-bright)]">{totalClipQty}</b>{" "}
                  {t("dialogs.extended.blueprintImportReview.clipboardSuffix", {
                    existing: totalExistingQty,
                    delta: `${selectedDeltaQty >= 0 ? "+" : ""}${selectedDeltaQty}`,
                  })}
                  {t("dialogs.extended.blueprintImportReview.statsSummary", {
                    newCount,
                    updateCount,
                    deleteCount,
                  })}
                  {blockedCount > 0 && (
                    <span className="text-[var(--accent-red)]">
                      {t("dialogs.extended.blueprintImportReview.blockedSummary", { count: blockedCount })}
                    </span>
                  )}
                </>
              )}
            </span>
            <div className="flex items-center gap-2">
              <RhineButton onClick={() => onOpenChange(false)}>
                {t("dialogs.extended.blueprintImportReview.cancel")}
              </RhineButton>
              <RhineButton onClick={() => void handlePreview()} disabled={loading || !text.trim()}>
                {loading
                  ? t("dialogs.extended.blueprintImportReview.parsing")
                  : t("dialogs.extended.blueprintImportReview.parseCompare")}
              </RhineButton>
              <RhineButton
                variant="primary"
                disabled={applying || selectedRows.length === 0}
                onClick={() => void handleApply()}
              >
                {applying
                  ? t("dialogs.extended.blueprintImportReview.applying")
                  : t("dialogs.extended.blueprintImportReview.confirmImport", {
                      count: selectedRows.length,
                    })}
              </RhineButton>
            </div>
          </div>
        }
      >
        <div className="space-y-3 text-[12px]">
          <div className="flex items-center gap-3 flex-wrap">
            <label className="flex items-center gap-1.5">
              <span className="text-[var(--text-secondary)]">
                {t("dialogs.extended.blueprintImportReview.targetHangarLabel")}
              </span>
              <RhineSelect
                size="compact"
                value={String(hangarId)}
                onChange={(val) => {
                  const nextId = Number(val);
                  setHangarId(nextId);
                  if (text.trim() && rows.length > 0) void handlePreview(text, mode, nextId);
                }}
                options={hangars.map((h) => ({ value: String(h.id), label: getHangarDisplayLabel(h) }))}
                className="min-w-[140px]"
              />
            </label>
            <label className="flex items-center gap-1.5">
              <span className="text-[var(--text-secondary)]">
                {t("dialogs.extended.blueprintImportReview.importModeLabel")}
              </span>
              <RhineSelect
                size="compact"
                value={effectiveMode}
                onChange={(val) => {
                  const nextMode = val as "full" | "incremental";
                  setMode(nextMode);
                  if (text.trim() && rows.length > 0) void handlePreview(text, nextMode, hangarId);
                }}
                options={[
                  { value: "full", label: t("dialogs.extended.blueprintImportReview.modeFull") },
                  { value: "incremental", label: t("dialogs.extended.blueprintImportReview.modeIncremental") },
                ]}
                className="min-w-[120px]"
              />
            </label>
            <RhineButton
              size="compact"
              onClick={async () => {
                const clip = await readFromClipboard();
                if (!clip.trim()) {
                  onError(t("dialogs.extended.blueprintImportReview.clipboardEmpty"));
                  return;
                }
                setText(clip);
                await handlePreview(clip, mode, hangarId);
              }}
            >
              {t("dialogs.extended.blueprintImportReview.rereadClipboard")}
            </RhineButton>
            {rows.length > 0 && (
              <div className="ml-auto flex items-center gap-1.5">
                <RhineButton size="compact" onClick={selectAll}>
                  {t("dialogs.extended.blueprintImportReview.selectAll")}
                </RhineButton>
                <RhineButton size="compact" onClick={deselectAll}>
                  {t("dialogs.extended.blueprintImportReview.clearSelection")}
                </RhineButton>
              </div>
            )}
          </div>

          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            rows={4}
            placeholder={t("dialogs.extended.blueprintImportReview.placeholder")}
            className="w-full p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] font-mono text-[12px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
          />

          {(filteredMaterials > 0 || unresolvedCount > 0 || blockedCount > 0) && (
            <div className="flex items-center gap-3 flex-wrap px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px]">
              {filteredMaterials > 0 && (
                <span className="text-[var(--text-secondary)]">
                  {t("dialogs.extended.blueprintImportReview.filteredMaterials", {
                    count: filteredMaterials,
                  })}
                </span>
              )}
              {unresolvedCount > 0 && (
                <span className="text-[var(--accent-yellow)]">
                  {t("dialogs.extended.blueprintImportReview.unresolvedRows", {
                    count: unresolvedCount,
                  })}
                </span>
              )}
              {blockedCount > 0 && (
                <span className="text-[var(--accent-red)] font-medium">
                  {t("dialogs.extended.blueprintImportReview.blockedWarning", {
                    count: blockedCount,
                  })}
                </span>
              )}
            </div>
          )}

          {rows.length > 0 && (
            <div ref={rowsScrollRef} className="max-h-[52vh] overflow-auto border border-[var(--border)] rounded-[2px]">
              <table className="w-full text-left border-collapse text-[11px]">
                <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                  <tr>
                    <th className="px-2 py-1.5 text-center w-10">
                      {t("dialogs.extended.blueprintImportReview.columnSelect")}
                    </th>
                    <th className="px-2 py-1.5 w-20">
                      {t("dialogs.extended.blueprintImportReview.columnDiff")}
                    </th>
                    <th className="px-2 py-1.5">
                      {t("dialogs.extended.blueprintImportReview.columnBlueprintName")}
                    </th>
                    <th className="px-2 py-1.5 w-28">
                      {t("dialogs.extended.blueprintImportReview.columnAttribute")}
                    </th>
                    <th className="px-2 py-1.5 text-right w-14">
                      {t("dialogs.extended.blueprintImportReview.columnExisting")}
                    </th>
                    <th className="px-2 py-1.5 text-right w-14">
                      {t("dialogs.extended.blueprintImportReview.columnImport")}
                    </th>
                    <th className="px-2 py-1.5 text-right w-16">
                      {t("dialogs.extended.blueprintImportReview.columnChange")}
                    </th>
                    <th className="px-2 py-1.5 text-right w-20">
                      {t("dialogs.extended.blueprintImportReview.columnFinal")}
                    </th>
                    <th className="px-2 py-1.5 w-28">
                      {t("dialogs.extended.blueprintImportReview.columnOccupancy")}
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]/40">
                  {rowsTopPad > 0 && (
                    <tr aria-hidden="true">
                      <td colSpan={9} style={{ height: rowsTopPad, padding: 0, border: 0 }} />
                    </tr>
                  )}
                  {rowIndices.map((i) => {
                    const r = rows[i]!;
                    const statusBadge =
                      r.diff_status === "new"
                        ? {
                            tone: "green" as const,
                            text: t("dialogs.extended.blueprintImportReview.badgeNew"),
                          }
                        : r.diff_status === "delete"
                        ? {
                            tone: "red" as const,
                            text: t("dialogs.extended.blueprintImportReview.badgeDelete"),
                          }
                        : r.diff_status === "update"
                        ? {
                            tone: "yellow" as const,
                            text: t("dialogs.extended.blueprintImportReview.badgeUpdate"),
                          }
                        : {
                            tone: "neutral" as const,
                            text: t("dialogs.extended.blueprintImportReview.badgeSame"),
                          };
                    const deltaText = r.delta > 0 ? `+${r.delta}` : String(r.delta);
                    const deltaCls =
                      r.delta > 0
                        ? "text-[var(--accent-green)]"
                        : r.delta < 0
                        ? "text-[var(--accent-red)]"
                        : "text-[var(--text-secondary)]";
                    return (
                      <tr
                        key={`${r.blueprint_type_id}-${r.is_bpo ? 1 : 0}-${r.me_level}-${r.te_level}-${i}`}
                        className={r.blocked ? "bg-[var(--accent-red)]/8" : "hover:bg-[var(--bg-hover)]/40"}
                      >
                        <td className="px-2 py-1.5 text-center">
                          <input
                            type="checkbox"
                            checked={r.selected}
                            disabled={r.blocked}
                            title={
                              r.blocked
                                ? t("dialogs.extended.blueprintImportReview.blockedTooltip", {
                                    count: r.occupied_count,
                                  })
                                : undefined
                            }
                            onChange={(e) => toggleRow(i, e.target.checked)}
                            className="accent-[var(--primary)] disabled:opacity-40"
                          />
                        </td>
                        <td className="px-2 py-1.5">
                          <RhineBadge tone={statusBadge.tone}>{statusBadge.text}</RhineBadge>
                        </td>
                        <td className="px-2 py-1.5 text-[var(--text-bright)] truncate max-w-[200px]" title={r.name}>
                          {r.name}
                        </td>
                        <td className="px-2 py-1.5 text-[var(--text-secondary)]">
                          {r.is_bpo
                            ? "BPO"
                            : t("dialogs.extended.blueprintImportReview.bpcWithRuns", {
                                runs: r.runs,
                              })}{" "}
                          · {r.me_level}/{r.te_level}
                        </td>
                        <td className="px-2 py-1.5 text-right font-mono">{r.existing_qty}</td>
                        <td className="px-2 py-1.5 text-right font-mono">{r.quantity}</td>
                        <td className={`px-2 py-1.5 text-right font-mono ${deltaCls}`}>{deltaText}</td>
                        <td className="px-2 py-1.5 text-right">
                          {effectiveMode === "full" ? (
                            <input
                              type="number"
                              min={0}
                              value={r.target_qty}
                              onChange={(e) => updateTargetQty(i, e.target.value)}
                              className={`w-16 h-6 px-1 text-right font-mono bg-[var(--bg-surface-light)] border rounded-[2px] ${
                                r.blocked ? "border-[var(--accent-red)] text-[var(--accent-red)]" : "border-[var(--border)]"
                              }`}
                            />
                          ) : (
                            <span className="font-mono text-[var(--primary)]">{r.target_qty}</span>
                          )}
                        </td>
                        <td className="px-2 py-1.5">
                          {r.blocked ? (
                            <RhineBadge tone="red">
                              {t("dialogs.extended.blueprintImportReview.badgeRunningSkip", {
                                count: r.occupied_count,
                              })}
                            </RhineBadge>
                          ) : r.occupied_count > 0 && r.delta < 0 ? (
                            <RhineBadge tone="yellow">
                              {t("dialogs.extended.blueprintImportReview.badgeRunningPartial", {
                                count: r.occupied_count,
                              })}
                            </RhineBadge>
                          ) : r.occupied_count > 0 ? (
                            <RhineBadge tone="yellow">
                              {t("dialogs.extended.blueprintImportReview.badgeRunning", {
                                count: r.occupied_count,
                              })}
                            </RhineBadge>
                          ) : (r.pending_occupied_count ?? 0) > 0 ? (
                            <RhineBadge tone="neutral">
                              {t("dialogs.extended.blueprintImportReview.badgePending", {
                                count: r.pending_occupied_count,
                              })}
                            </RhineBadge>
                          ) : (
                            <span className="text-[var(--text-secondary)]">
                              {t("dialogs.extended.blueprintImportReview.badgeAvailable")}
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                  {rowsBottomPad > 0 && (
                    <tr aria-hidden="true">
                      <td colSpan={9} style={{ height: rowsBottomPad, padding: 0, border: 0 }} />
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}

          {unmatched.length > 0 && (
            <div className="p-2 bg-[var(--accent-red)]/10 border border-[var(--accent-red)]/40 rounded-[2px] text-[11px] text-[var(--accent-red)]">
              {t("dialogs.extended.blueprintImportReview.unmatchedRows", {
                count: unmatched.length,
                names: unmatched.slice(0, 5).join(t("dialogs.extended.blueprintImportReview.unmatchedSeparator")),
              })}
            </div>
          )}
        </div>
      </RhineDialog>

      <BlueprintImportChangeDialog
        open={changeOpen}
        onOpenChange={setChangeOpen}
        changes={changes}
        statusText={changeStatus}
      />
    </>
  );
};
