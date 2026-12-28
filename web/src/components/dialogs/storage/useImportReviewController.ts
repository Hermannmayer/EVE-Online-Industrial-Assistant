/**
 * 导入审查弹窗的状态与操作控制器：负责库存预览、成本价应用、跨机库移入与落库。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { readFromClipboard } from "../../../lib/desktop";
import { useShellStore } from "../../../stores/useShellStore";
import {
  getHangarDisplayLabel,
  type HangarOption,
  type HangarPickItem,
  type ImportChangeItem,
  type ImportReviewDialogProps,
  type PreviewRow,
} from "./types";

export function useImportReviewController({
  open,
  onOpenChange,
  hangars,
  defaultHangarId,
  initialMode = "incremental",
  autoReadClipboard = false,
  onApplied,
}: ImportReviewDialogProps) {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const [hangarId, setHangarId] = useState<number>(defaultHangarId ?? hangars[0]?.id ?? 0);
  const [mode, setMode] = useState<"full" | "incremental">(initialMode);
  const [hub, setHub] = useState<string>("Jita");
  const [discount, setDiscount] = useState<number>(1.0);
  const [onlyChanged, setOnlyChanged] = useState<boolean>(true);
  const [rawText, setRawText] = useState("");
  const [rows, setRows] = useState<PreviewRow[]>([]);
  const [unmatched, setUnmatched] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState("");

  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const lastSelIdxRef = useRef<number | null>(null);
  const previewReqRef = useRef(0);
  const [menuPos, setMenuPos] = useState<{ x: number; y: number } | null>(null);

  const [pickSourceHangar, setPickSourceHangar] = useState<HangarOption | null>(null);
  const [confirmClearOpen, setConfirmClearOpen] = useState(false);
  const [changeDialogState, setChangeDialogState] = useState<{
    open: boolean;
    changes: ImportChangeItem[];
    added: number;
    moved: number;
  }>({ open: false, changes: [], added: 0, moved: 0 });

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    const initHid = defaultHangarId ?? hangars[0]?.id ?? 0;
    setHangarId(initHid);
    setMode(initialMode);
    setError("");
    setMenuPos(null);
    setSelectedIds(new Set());
    lastSelIdxRef.current = null;
    if (autoReadClipboard) {
      void readFromClipboard().then((clip) => {
        if (cancelled) return;
        if (clip && clip.trim()) {
          setRawText(clip);
          void runPreview(clip, initialMode, undefined, initHid);
        }
      });
    }
    void apiGet<{ price_settings?: { mat_mult?: number; mat_hub?: string } }>("/api/system/settings")
      .then((res) => {
        if (cancelled) return;
        const ps = res.price_settings;
        if (typeof ps?.mat_mult === "number" && ps.mat_mult > 0) setDiscount(ps.mat_mult);
        if (ps?.mat_hub) setHub(ps.mat_hub);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
      previewReqRef.current += 1;
    };
  }, [open, defaultHangarId, hangars, initialMode, autoReadClipboard]);

  const runPreview = useCallback(
    async (
      textOverride?: string,
      modeOverride?: "full" | "incremental",
      hubOverride?: string,
      hangarIdOverride?: number
    ) => {
      const text = textOverride ?? rawText;
      const activeMode = modeOverride ?? mode;
      const activeHub = hubOverride ?? hub;
      const activeHangarId = hangarIdOverride ?? hangarId;
      const reqId = ++previewReqRef.current;
      if (!text.trim()) {
        setRows([]);
        setUnmatched([]);
        setLoading(false);
        return;
      }
      setLoading(true);
      setError("");
      setSelectedIds(new Set());
      lastSelIdxRef.current = null;
      try {
        const apiMode = activeMode === "full" ? "overwrite" : "add";
        const [res, hangarItemsRes] = await Promise.all([
          apiSend<{
            items?: Array<Record<string, unknown>>;
            missing_rows?: Array<Record<string, unknown>>;
            unmatched?: string[];
          }>("POST", "/api/inventory/items/import-preview", {
            hangar_id: activeHangarId,
            text,
            mode: apiMode,
            region: activeHub,
            hub: activeHub,
          }),
          activeMode === "full" && activeHangarId
            ? apiGet<{ items?: Array<Record<string, unknown>> }>(
                `/api/inventory/items?hangar_id=${activeHangarId}&limit=5000`
              ).catch(() => ({ items: [] }))
            : Promise.resolve({ items: [] }),
        ]);

        const mapped: PreviewRow[] = (res.items || []).map((r) => {
          const oldQty = Number(r.old_qty ?? 0);
          const importQty = Number(r.import_qty ?? r.quantity ?? 0);
          const newQty = Number(r.new_qty ?? (activeMode === "full" ? importQty : oldQty + importQty));
          const delta = Number(r.delta ?? newQty - oldQty);
          const isMissing = Boolean(r.missing || r.missing_row);
          return {
            type_id: Number(r.type_id ?? 0),
            name: String(r.name ?? r.zh_name ?? r.en_name ?? `ID:${r.type_id}`),
            en_name: String(r.en_name ?? ""),
            import_qty: importQty,
            old_qty: oldQty,
            new_qty: newQty,
            delta,
            cost_price: Number(r.cost_price ?? r.price ?? 0),
            action: isMissing ? "missing" : oldQty === 0 && newQty > 0 ? "new" : delta !== 0 ? "update" : "same",
            checked: r.checked !== false,
            missing: isMissing,
            merged_note: r.merged_text ? String(r.merged_text) : undefined,
          };
        });

        const seenIds = new Set(mapped.map((m) => m.type_id));
        if (activeMode === "full") {
          const backendMissing = res.missing_rows || [];
          if (backendMissing.length > 0) {
            for (const mr of backendMissing) {
              const tid = Number(mr.type_id ?? 0);
              if (tid <= 0 || seenIds.has(tid)) continue;
              const cur = Number(mr.current ?? mr.old_qty ?? mr.quantity ?? 0);
              if (cur <= 0) continue;
              seenIds.add(tid);
              mapped.push({
                type_id: tid,
                name: String(mr.name ?? mr.zh_name ?? `ID:${tid}`),
                import_qty: 0,
                old_qty: cur,
                new_qty: 0,
                delta: -cur,
                cost_price: Number(mr.cost_price ?? mr.sell_price ?? 0),
                action: "missing",
                checked: true,
                missing: true,
              });
            }
          } else {
            for (const hi of hangarItemsRes.items || []) {
              const tid = Number(hi.type_id ?? 0);
              const cur = Number(hi.quantity ?? 0);
              if (tid <= 0 || cur <= 0 || seenIds.has(tid)) continue;
              seenIds.add(tid);
              mapped.push({
                type_id: tid,
                name: String(hi.display_name ?? hi.zh_name ?? hi.name ?? hi.en_name ?? `ID:${tid}`),
                import_qty: 0,
                old_qty: cur,
                new_qty: 0,
                delta: -cur,
                cost_price: Number(hi.cost_price ?? 0),
                action: "missing",
                checked: true,
                missing: true,
              });
            }
          }
        }

        if (reqId !== previewReqRef.current) return;
        setRows(mapped);
        setUnmatched(res.unmatched || []);
      } catch (err) {
        if (reqId !== previewReqRef.current) return;
        setError(t("dialogs.storage.useImportReviewController.previewFailed", { error: String(err) }));
      } finally {
        if (reqId === previewReqRef.current) setLoading(false);
      }
    },
    [rawText, mode, hub, hangarId, t]
  );

  const visibleRows = useMemo(() => {
    if (!onlyChanged) return rows;
    return rows.filter((r) => r.missing || r.source_hangar_id || r.unmatched || r.delta !== 0);
  }, [rows, onlyChanged]);

  const checkedCount = useMemo(() => rows.filter((r) => r.checked).length, [rows]);
  const missingCheckedCount = useMemo(
    () => rows.filter((r) => r.checked && r.missing && r.new_qty === 0).length,
    [rows]
  );

  const summaryText = useMemo(() => {
    const newCnt = rows.filter((r) => r.action === "new").length;
    const updCnt = rows.filter((r) => r.action === "update").length;
    const missCnt = rows.filter((r) => r.missing).length;
    const moveCnt = rows.filter((r) => r.source_hangar_id).length;
    const parts = [
      t("dialogs.storage.useImportReviewController.summaryTotal", {
        total: rows.length,
        checked: checkedCount,
      }),
    ];
    if (newCnt) parts.push(t("dialogs.storage.useImportReviewController.summaryNew", { count: newCnt }));
    if (updCnt) {
      parts.push(t("dialogs.storage.useImportReviewController.summaryChanged", { count: updCnt }));
    }
    if (missCnt) {
      parts.push(t("dialogs.storage.useImportReviewController.summaryToClear", { count: missCnt }));
    }
    if (moveCnt) {
      parts.push(t("dialogs.storage.useImportReviewController.summaryMovedIn", { count: moveCnt }));
    }
    if (onlyChanged && visibleRows.length !== rows.length) {
      parts.push(
        t("dialogs.storage.useImportReviewController.summaryHidden", {
          count: rows.length - visibleRows.length,
        })
      );
    }
    return parts.join(t("dialogs.storage.useImportReviewController.summarySeparator"));
  }, [rows, checkedCount, onlyChanged, visibleRows.length, t]);

  const applyMarketPricesToSelected = async (priceType: "sell" | "buy" | "avg", mult: number) => {
    const targetIds = Array.from(selectedIds);
    if (!targetIds.length) return;
    const targetIdSet = new Set(targetIds);
    try {
      const res = await apiGet<{ items?: Array<{ type_id: number; sell_price?: number; buy_price?: number }> }>(
        `/api/market/prices?hub=${encodeURIComponent(hub)}&type_ids=${targetIds.join(",")}`
      );
      const map = new Map<number, { sell: number; buy: number }>();
      for (const it of res.items || []) {
        map.set(Number(it.type_id), {
          sell: Number(it.sell_price ?? 0),
          buy: Number(it.buy_price ?? 0),
        });
      }
      let updated = 0;
      setRows((prev) =>
        prev.map((r) => {
          if (!targetIdSet.has(r.type_id)) return r;
          const p = map.get(r.type_id);
          if (!p) return r;
          const base =
            priceType === "sell"
              ? p.sell
              : priceType === "buy"
              ? p.buy
              : p.sell > 0 && p.buy > 0
              ? (p.sell + p.buy) / 2
              : p.sell || p.buy;
          if (!base || base <= 0) return r;
          updated++;
          return { ...r, cost_price: Number((base * mult).toFixed(2)) };
        })
      );
      pushToast(
        t("dialogs.storage.useImportReviewController.pricesUpdatedTitle"),
        t("dialogs.storage.useImportReviewController.pricesUpdatedMessage", {
          hub,
          priceType,
          multiplier: mult,
          updated,
        }),
        "info"
      );
    } catch (err) {
      pushToast(t("dialogs.storage.useImportReviewController.priceFetchFailed"), String(err), "error");
    }
  };

  const deleteSelectedRows = () => {
    if (!selectedIds.size) return;
    setRows((prev) => prev.filter((r) => !selectedIds.has(r.type_id)));
    setSelectedIds(new Set());
    lastSelIdxRef.current = null;
  };

  const filterNoChangeRows = () => {
    setRows((prev) =>
      prev.map((r) =>
        !r.missing && !r.source_hangar_id && r.delta === 0 ? { ...r, checked: false } : r
      )
    );
    pushToast(
      t("dialogs.storage.useImportReviewController.filteredTitle"),
      t("dialogs.storage.useImportReviewController.filteredMessage"),
      "info"
    );
  };

  const handlePickedFromHangar = (picked: HangarPickItem[]) => {
    if (!picked.length || !pickSourceHangar) return;
    const label = getHangarDisplayLabel(pickSourceHangar);
    setRows((prev) => {
      const next = [...prev];
      const byTid = new Map(next.map((r, i) => [r.type_id, i]));
      for (const it of picked) {
        const idx = byTid.get(it.type_id);
        if (idx !== undefined) {
          const old = next[idx];
          const targetQty = mode === "full" ? it.quantity : old.new_qty + it.quantity;
          next[idx] = {
            ...old,
            import_qty: mode === "full" ? it.quantity : old.import_qty + it.quantity,
            new_qty: targetQty,
            delta: targetQty - old.old_qty,
            cost_price: old.cost_price > 0 ? old.cost_price : it.cost_price,
            checked: true,
            source_hangar_id: it.source_hangar_id,
            source_hangar_label: label,
            action: targetQty - old.old_qty !== 0 ? "update" : "same",
          };
        } else {
          next.push({
            type_id: it.type_id,
            name: it.name,
            import_qty: it.quantity,
            old_qty: 0,
            new_qty: it.quantity,
            delta: it.quantity,
            cost_price: it.cost_price,
            action: "new",
            checked: true,
            source_hangar_id: it.source_hangar_id,
            source_hangar_label: label,
          });
        }
      }
      return next;
    });
    pushToast(
      t("dialogs.storage.useImportReviewController.pickedTitle"),
      t("dialogs.storage.useImportReviewController.pickedMessage", {
        hangar: label,
        count: picked.length,
      }),
      "info"
    );
  };

  const executeApply = async () => {
    if (!hangarId) {
      setError(t("dialogs.storage.useImportReviewController.selectHangarFirst"));
      return;
    }
    const selected = rows.filter((r) => r.checked);
    if (!selected.length) {
      setError(t("dialogs.storage.useImportReviewController.selectItemFirst"));
      return;
    }
    setApplying(true);
    setError("");
    try {
      const apiMode = mode === "full" ? "overwrite" : "add";
      const payloadItems = selected.map((r) => ({
        type_id: r.type_id,
        name: r.name,
        import_qty: mode === "full" ? Math.max(0, r.new_qty) : Math.max(0, r.new_qty - r.old_qty),
        quantity: mode === "full" ? Math.max(0, r.new_qty) : Math.max(0, r.new_qty - r.old_qty),
        old_qty: r.old_qty,
        new_qty: r.new_qty,
        cost_price: Math.max(0, r.cost_price),
        checked: true,
        missing: Boolean(r.missing),
        source_hangar_id: r.source_hangar_id,
      }));

      const res = await apiSend<{
        applied?: number;
        changes?: ImportChangeItem[];
        moved?: number;
      }>("POST", "/api/inventory/items/import-apply", {
        hangar_id: hangarId,
        mode: apiMode,
        items: payloadItems,
      });

      const localChanges: ImportChangeItem[] =
        Array.isArray(res.changes) && res.changes.length > 0
          ? res.changes
          : selected
              .filter((r) => r.new_qty !== r.old_qty || r.cost_price > 0)
              .map((r) => ({
                name: r.name,
                qty_before: r.old_qty,
                qty_after: r.new_qty,
                qty_delta: r.new_qty - r.old_qty,
                cost_before: 0,
                cost_after: r.cost_price,
              }));

      const movedCount =
        typeof res.moved === "number"
          ? res.moved
          : selected.filter((r) => Boolean(r.source_hangar_id)).length;

      pushToast(
        t("dialogs.storage.useImportReviewController.importDoneTitle"),
        t(
          mode === "full"
            ? "dialogs.storage.useImportReviewController.importDoneFull"
            : "dialogs.storage.useImportReviewController.importDoneIncremental",
          { count: res.applied ?? selected.length }
        ),
        "success"
      );
      onApplied();
      onOpenChange(false);
      setChangeDialogState({
        open: true,
        changes: localChanges,
        added: Number(res.applied ?? selected.length),
        moved: movedCount,
      });
    } catch (err) {
      setError(t("dialogs.storage.useImportReviewController.importFailed", { error: String(err) }));
    } finally {
      setApplying(false);
    }
  };

  const handleApplyClick = () => {
    if (mode === "full" && missingCheckedCount > 0) {
      setConfirmClearOpen(true);
      return;
    }
    void executeApply();
  };

  const otherHangars = useMemo(() => hangars.filter((h) => h.id !== hangarId), [hangars, hangarId]);

  const handleRowSelect = (ev: React.MouseEvent, row: PreviewRow, idx: number) => {
    if (ev.shiftKey && lastSelIdxRef.current !== null) {
      const start = Math.min(lastSelIdxRef.current, idx);
      const end = Math.max(lastSelIdxRef.current, idx);
      const next = new Set<number>();
      for (let i = start; i <= end; i++) {
        const target = visibleRows[i];
        if (target) next.add(target.type_id);
      }
      setSelectedIds(next);
    } else if (ev.ctrlKey || ev.metaKey) {
      setSelectedIds((prev) => {
        const next = new Set(prev);
        if (next.has(row.type_id)) next.delete(row.type_id);
        else next.add(row.type_id);
        return next;
      });
      lastSelIdxRef.current = idx;
    } else {
      setSelectedIds(new Set([row.type_id]));
      lastSelIdxRef.current = idx;
    }
  };

  return {
    open,
    onOpenChange,
    hangars,
    hangarId,
    setHangarId,
    mode,
    setMode,
    hub,
    setHub,
    discount,
    setDiscount,
    onlyChanged,
    setOnlyChanged,
    rawText,
    setRawText,
    rows,
    setRows,
    unmatched,
    loading,
    applying,
    error,
    selectedIds,
    setSelectedIds,
    lastSelIdxRef,
    menuPos,
    setMenuPos,
    pickSourceHangar,
    setPickSourceHangar,
    confirmClearOpen,
    setConfirmClearOpen,
    changeDialogState,
    setChangeDialogState,
    runPreview,
    visibleRows,
    checkedCount,
    missingCheckedCount,
    summaryText,
    applyMarketPricesToSelected,
    deleteSelectedRows,
    filterNoChangeRows,
    handlePickedFromHangar,
    executeApply,
    handleApplyClick,
    otherHangars,
    handleRowSelect,
  };
}
