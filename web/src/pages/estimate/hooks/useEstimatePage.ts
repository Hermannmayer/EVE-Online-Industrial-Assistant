/** 管理估价页的工作区状态、接口请求、事件刷新、行编辑与表格列定义。 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import { apiSend } from "../../../lib/api";
import { copyToClipboard, readFromClipboard } from "../../../lib/desktop";
import { useShellStore } from "../../../stores/useShellStore";
import { buildEstimateColumns } from "../components/EstimateColumns";
import {
  buildMultibuyText,
  EMPTY_TOTALS,
  ESTIMATE_HISTORY_LIMIT,
  fmtExact,
  loadEstimateHistory,
  PENDING_ESTIMATE_TEXT_KEY,
  PENDING_QUERY_KEY,
  saveEstimateHistory,
} from "../format";
import type {
  EstimateApiResp,
  EstimateHistoryEntry,
  EstimateRow,
  EstimateToPlanResp,
  EstimateTotals,
} from "../types";
import { useActiveSignal } from "../../../hooks/useActiveSignal";
import { useEstimateAi } from "./useEstimateAi";
import { useEstimateConfig } from "./useEstimateConfig";
import { useEstimateHangar } from "./useEstimateHangar";

export function useEstimatePage(active = true) {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const setNav = useShellStore((s) => s.setNav);
  const rawCfgEventTick = useShellStore(
    (s) => (s.eventVersion.hangar_config_changed || 0) + (s.eventVersion.char_config_changed || 0)
  );
  const rawPricesTick = useShellStore((s) => s.eventVersion.prices_updated || 0);
  const cfgEventTick = useActiveSignal(rawCfgEventTick, active);
  const pricesTick = useActiveSignal(rawPricesTick, active);
  const prevCfgTick = useRef(cfgEventTick);
  const prevPricesTick = useRef(pricesTick);

  const {
    hub,
    setHub,
    discount,
    setDiscount,
    characters,
    setCharacters,
    charName,
    setCharName,
    isPlayerFacility,
    setIsPlayerFacility,
    loadCharacters,
  } = useEstimateConfig();

  const [pasteOpen, setPasteOpen] = useState(false);
  const [rawText, setRawText] = useState("");
  const [rows, setRows] = useState<EstimateRow[]>([]);
  const [unmatched, setUnmatched] = useState<string[]>([]);
  const [totals, setTotals] = useState<EstimateTotals>(EMPTY_TOTALS);
  const [selectedTotals, setSelectedTotals] = useState<EstimateTotals>(EMPTY_TOTALS);
  const [refineFailed, setRefineFailed] = useState(0);
  const [sourceFormat, setSourceFormat] = useState("");
  const [fitMeta, setFitMeta] = useState<{ ship_name: string; fit_name: string } | null>(null);
  const [fitMultiplier, setFitMultiplier] = useState(1);
  const [doctrineDialogOpen, setDoctrineDialogOpen] = useState(false);
  const [mergedGroups, setMergedGroups] = useState(0);
  const [loading, setLoading] = useState(false);
  const [sendingToPlan, setSendingToPlan] = useState(false);
  const [statusMsg, setStatusMsg] = useState("");
  const [history, setHistory] = useState<EstimateHistoryEntry[]>(() => loadEstimateHistory());

  const [editingRowIndex, setEditingRowIndex] = useState<number | null>(null);
  const [editingQty, setEditingQty] = useState("");

  const [bpDialogRow, setBpDialogRow] = useState<EstimateRow | null>(null);
  const [bpMe, setBpMe] = useState(0);
  const [bpTe, setBpTe] = useState(0);

  const [priceDialogRow, setPriceDialogRow] = useState<EstimateRow | null>(null);
  const [customPriceInput, setCustomPriceInput] = useState("");

  const rowsRef = useRef(rows);
  rowsRef.current = rows;
  const paramsRef = useRef({ hub, discount, charName, isPlayerFacility });
  paramsRef.current = { hub, discount, charName, isPlayerFacility };
  const reqIdRef = useRef(0);

  const hangar = useEstimateHangar(rows, discount);
  const { loadHangars } = hangar;

  const applyResponse = useCallback((res: EstimateApiResp, isParse = false) => {
    setRows(res.items || []);
    setUnmatched(res.unmatched || []);
    setTotals(res.totals || EMPTY_TOTALS);
    setSelectedTotals(res.selected_totals || res.totals || EMPTY_TOTALS);
    setRefineFailed(Number(res.refine_failed || 0));
    if (isParse || res.source_format !== undefined) {
      setSourceFormat(String(res.source_format || ""));
    }
    if (isParse) {
      setFitMeta(res.fit_meta ?? null);
      setFitMultiplier(1);
    } else if (res.fit_meta !== undefined) {
      setFitMeta(res.fit_meta ?? null);
    }
    if (isParse || res.merged_groups !== undefined) {
      setMergedGroups(Number(res.merged_groups || 0));
    }
    if (Array.isArray(res.characters) && res.characters.length > 0) {
      setCharacters(res.characters);
    }
    if (res.char_name) {
      setCharName(res.char_name);
    }
  }, [setCharacters, setCharName]);

  const recordHistory = useCallback((raw: string, res: EstimateApiResp) => {
    const entry: EstimateHistoryEntry = {
      id: `${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
      ts: Date.now(),
      rowCount: res.items?.length || 0,
      matchedCount: res.totals?.matched_count || 0,
      sellTotal: res.totals?.sell || 0,
      buyTotal: res.totals?.buy || 0,
      sourceFormat: String(res.source_format || ""),
      rawText: raw,
    };
    setHistory((prev) => {
      const deduped = prev.filter((item) => item.rawText !== raw);
      const next = [entry, ...deduped].slice(0, ESTIMATE_HISTORY_LIMIT);
      saveEstimateHistory(next);
      return next;
    });
  }, []);

  useEffect(() => {
    loadHangars();
    loadCharacters();
  }, [loadHangars, loadCharacters]);

  useEffect(() => {
    if (prevCfgTick.current === cfgEventTick) return;
    prevCfgTick.current = cfgEventTick;
    loadHangars();
    loadCharacters();
  }, [cfgEventTick, loadHangars, loadCharacters]);

  const recalcRows = useCallback(
    async (
      nextRows: EstimateRow[],
      overrides?: {
        hub?: string;
        discount?: number;
        charName?: string;
        isPlayerFacility?: boolean;
        refreshPrices?: boolean;
        quiet?: boolean;
      }
    ) => {
      if (nextRows.length === 0) {
        setRows([]);
        setUnmatched([]);
        setTotals(EMPTY_TOTALS);
        setSelectedTotals(EMPTY_TOTALS);
        setRefineFailed(0);
        return;
      }
      const cur = paramsRef.current;
      const nextHub = overrides?.hub ?? cur.hub;
      const nextDiscount = overrides?.discount ?? cur.discount;
      const nextChar = overrides?.charName ?? cur.charName;
      const nextFacility = overrides?.isPlayerFacility ?? cur.isPlayerFacility;
      const refreshPrices = overrides?.refreshPrices ?? true;

      const reqId = ++reqIdRef.current;
      setLoading(true);
      try {
        const res = await apiSend<EstimateApiResp>("POST", "/api/estimate/recalc", {
          items: nextRows,
          hub: nextHub,
          discount: nextDiscount,
          char_name: nextChar,
          is_player_facility: nextFacility,
          refresh_prices: refreshPrices,
        });
        if (reqId !== reqIdRef.current) return;
        applyResponse(res);
        if (!overrides?.quiet) {
          const modeLabel = res.is_player_facility
            ? t("estimate.refineMode.player")
            : t("estimate.refineMode.station");
          setStatusMsg(
            t("estimate.status.recalculated", {
              hub: res.hub,
              discount: res.discount.toFixed(2),
              mode: modeLabel,
              rows: res.totals.row_count,
            })
          );
        }
      } catch (err) {
        if (reqId !== reqIdRef.current) return;
        pushToast(t("estimate.toasts.recalcFailed"), String(err), "error");
      } finally {
        if (reqId === reqIdRef.current) setLoading(false);
      }
    },
    [applyResponse, pushToast, t]
  );

  useEffect(() => {
    if (prevPricesTick.current === pricesTick) return;
    prevPricesTick.current = pricesTick;
    if (rowsRef.current.length === 0) return;
    void recalcRows(rowsRef.current, { refreshPrices: true, quiet: true });
  }, [pricesTick, recalcRows]);

  const runParse = useCallback(async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed) {
      setPasteOpen(true);
      pushToast(t("estimate.toasts.clipboardEmptyTitle"), t("estimate.toasts.clipboardEmptyMsg"), "warning");
      return;
    }
    const cur = paramsRef.current;
    const reqId = ++reqIdRef.current;
    setLoading(true);
    try {
      const res = await apiSend<EstimateApiResp>("POST", "/api/estimate/parse", {
        text: trimmed,
        hub: cur.hub,
        discount: cur.discount,
        char_name: cur.charName,
        is_player_facility: cur.isPlayerFacility,
      });
      if (reqId !== reqIdRef.current) return;
      applyResponse(res, true);
      recordHistory(trimmed, res);
      setPasteOpen(false);
      const statusParts = [t("estimate.status.parsed", { count: res.totals.matched_count })];
      if (res.unmatched.length > 0) {
        statusParts.push(t("estimate.status.unmatched", { count: res.unmatched.length }));
      }
      if (res.refine_failed > 0) {
        statusParts.push(t("estimate.status.refineFailed", { count: res.refine_failed }));
      }
      setStatusMsg(statusParts.join(t("estimate.status.separator")));
      pushToast(
        t("estimate.toasts.appraisalDoneTitle"),
        t("estimate.toasts.appraisalDoneMsg", {
          rows: res.items.length,
          matched: res.totals.matched_count,
        }),
        "success"
      );
    } catch (err) {
      if (reqId !== reqIdRef.current) return;
      pushToast(t("estimate.toasts.appraisalFailed"), String(err), "error");
    } finally {
      if (reqId === reqIdRef.current) setLoading(false);
    }
  }, [applyResponse, pushToast, recordHistory, t]);

  const modalOpenRef = useRef(false);
  modalOpenRef.current = Boolean(bpDialogRow || priceDialogRow || hangar.hangarModalOpen || doctrineDialogOpen);

  useEffect(() => {
    let pending = "";
    try {
      pending = window.sessionStorage.getItem(PENDING_ESTIMATE_TEXT_KEY) || "";
      if (pending) {
        window.sessionStorage.removeItem(PENDING_ESTIMATE_TEXT_KEY);
      }
    } catch {
      pending = "";
    }
    if (pending.trim()) {
      setRawText(pending);
      void runParse(pending);
    }
  }, [runParse]);

  useEffect(() => {
    const onWindowPaste = (e: ClipboardEvent) => {
      if (modalOpenRef.current) return;
      const target = e.target as HTMLElement | null;
      if (target) {
        const tag = target.tagName;
        if (tag === "INPUT" || tag === "TEXTAREA" || target.isContentEditable) return;
        if (target.closest?.("[contenteditable='true']")) return;
      }
      const text = e.clipboardData?.getData("text/plain") || "";
      if (!text.trim()) return;
      e.preventDefault();
      setRawText(text);
      void runParse(text);
    };
    window.addEventListener("paste", onWindowPaste);
    return () => window.removeEventListener("paste", onWindowPaste);
  }, [runParse]);

  const handlePasteFromClipboard = async () => {
    const clip = await readFromClipboard();
    if (clip && clip.trim()) {
      setRawText(clip);
      await runParse(clip);
    } else if (rawText.trim()) {
      await runParse(rawText);
    } else {
      setPasteOpen(true);
      pushToast(
        t("estimate.toasts.clipboardUnreadableTitle"),
        t("estimate.toasts.clipboardUnreadableMsg"),
        "info"
      );
    }
  };

  const clearAll = () => {
    reqIdRef.current += 1;
    setLoading(false);
    setRows([]);
    setUnmatched([]);
    setTotals(EMPTY_TOTALS);
    setSelectedTotals(EMPTY_TOTALS);
    setRefineFailed(0);
    setSourceFormat("");
    setFitMeta(null);
    setFitMultiplier(1);
    setDoctrineDialogOpen(false);
    setMergedGroups(0);
    setRawText("");
    setEditingRowIndex(null);
    setStatusMsg("");
  };

  const updateRowAndRecalc = (rowIndex: number, updater: (r: EstimateRow) => EstimateRow, refreshPrices = false) => {
    const nextRows = rowsRef.current.map((r) => (r.row_index === rowIndex ? updater(r) : r));
    setRows(nextRows);
    void recalcRows(nextRows, { refreshPrices, quiet: true });
  };

  const commitQtyEdit = (rowIndex: number) => {
    const parsed = Math.floor(Number(String(editingQty).replace(/,/g, "")));
    const safeQty = Number.isFinite(parsed) && parsed >= 1 ? parsed : 1;
    setEditingRowIndex(null);
    const target = rowsRef.current.find((r) => r.row_index === rowIndex);
    if (!target || target.qty === safeQty) return;
    updateRowAndRecalc(rowIndex, (r) => ({ ...r, qty: safeQty }), false);
  };

  const removeRowByIndex = (rowIndex: number) => {
    const nextRows = rowsRef.current.filter((r) => r.row_index !== rowIndex);
    if (editingRowIndex === rowIndex) setEditingRowIndex(null);
    setRows(nextRows);
    void recalcRows(nextRows, { refreshPrices: false, quiet: true });
  };

  const handleToggleSelectAll = () => {
    const matchedRows = rows.filter((r) => r.matched);
    if (matchedRows.length === 0) return;
    const allSelected = matchedRows.every((r) => r.selected);
    const nextRows = rows.map((r) => (r.matched ? { ...r, selected: !allSelected } : r));
    setRows(nextRows);
    void recalcRows(nextRows, { refreshPrices: false, quiet: true });
  };

  const handleAddToWatchlist = async (row: EstimateRow) => {
    if (!row.matched || !row.type_id) return;
    try {
      await apiSend("POST", "/api/pulse/watchlist", {
        type_id: row.type_id,
        region: hub,
        note: t("estimate.watchlistNote"),
      });
      pushToast(t("estimate.toasts.watchAdded"), `${row.name} (${hub})`, "success");
    } catch (err) {
      pushToast(t("estimate.toasts.watchAddFailed"), String(err), "error");
    }
  };

  const handleJumpDetail = (row: EstimateRow) => {
    if (!row.matched || !row.type_id) return;
    try {
      sessionStorage.setItem(PENDING_QUERY_KEY, String(row.type_id));
    } catch {
      // ignore storage failure
    }
    setNav("query");
  };

  const matchedCount = useMemo(() => rows.filter((r) => r.matched).length, [rows]);
  const selectedCount = useMemo(() => rows.filter((r) => r.matched && r.selected).length, [rows]);
  const displayTotals = selectedCount > 0 && selectedCount < matchedCount ? selectedTotals : totals;
  const refineComparableSell = useMemo(() => {
    const scope =
      selectedCount > 0 && selectedCount < matchedCount
        ? rows.filter((r) => r.matched && r.selected && r.refine_value !== null)
        : rows.filter((r) => r.matched && r.refine_value !== null);
    return scope.reduce((acc, r) => acc + (r.sell_total || 0), 0);
  }, [rows, selectedCount, matchedCount]);

  const columns = useMemo<ColumnDef<EstimateRow, unknown>[]>(
    () =>
      buildEstimateColumns({
        t,
        editingRowIndex,
        editingQty,
        onChangeEditingQty: setEditingQty,
        onChangeEditingRow: setEditingRowIndex,
        onCommitQtyEdit: commitQtyEdit,
        onUpdateRow: updateRowAndRecalc,
      }),
    [editingRowIndex, editingQty, recalcRows, t]
  );

  const copyTotalValue = async (mode: "sell" | "buy") => {
    const val = mode === "sell" ? displayTotals.sell : displayTotals.buy;
    const text = fmtExact(val);
    if (!(await copyToClipboard(text))) return;
    const kind = mode === "sell" ? t("estimate.totals.sellTotal") : t("estimate.totals.buyTotal");
    pushToast(
      t("estimate.toasts.copiedTotal"),
      t("estimate.toasts.copiedTotalMsg", { kind, value: text }),
      "success"
    );
  };

  const isEftFit = sourceFormat.toLowerCase() === "eft";
  const effectiveFitMult = isEftFit ? Math.max(1, Math.min(999, Math.round(fitMultiplier || 1))) : 1;

  const handleCopyMultibuy = async () => {
    const scope = selectedCount > 0 ? rows.filter((r) => r.matched && r.selected) : rows.filter((r) => r.matched);
    const text = buildMultibuyText(scope, effectiveFitMult);
    if (!text) {
      pushToast(t("estimate.toasts.noCopyableTitle"), t("estimate.toasts.noCopyableMsg"), "warning");
      return;
    }
    if (!(await copyToClipboard(text))) return;
    pushToast(t("estimate.toasts.multibuyCopiedTitle"), t("estimate.toasts.multibuyCopiedMsg", { count: scope.length }), "success");
  };

  const submitToPlan = async (targetRows: EstimateRow[]) => {
    setSendingToPlan(true);
    try {
      const res = await apiSend<EstimateToPlanResp>("POST", "/api/estimate/to-plan", { items: targetRows, hub });
      const errSuffix = res.errors && res.errors.length > 0 ? t("estimate.toasts.sendToPlanErrors", { count: res.errors.length }) : "";
      pushToast(
        res.ok ? t("estimate.toasts.sendToPlanOkTitle") : t("estimate.toasts.sendToPlanPartialTitle"),
        t("estimate.toasts.sendToPlanMsg", { created: res.created, skipped: res.skipped, errSuffix }),
        res.ok ? "success" : "warning"
      );
    } catch (err) {
      pushToast(t("estimate.toasts.sendToPlanFailTitle"), String(err), "error");
    } finally {
      setSendingToPlan(false);
    }
  };

  const handleSendDoctrineToPlan = async (items: Array<{ row: EstimateRow; qty: number }>) => {
    if (items.length === 0) return;
    await submitToPlan(items.map(({ row, qty }) => ({ ...row, qty, selected: true, matched: true })));
  };

  const handleFitMultiplierChange = (raw: string) => {
    const parsed = Math.floor(Number(raw));
    setFitMultiplier(Number.isFinite(parsed) ? Math.max(1, Math.min(999, parsed)) : 1);
  };

  const handleSendToPlan = async () => {
    const targetRows = rows.filter((r) => r.matched && r.selected);
    if (targetRows.length === 0) {
      pushToast(t("estimate.toasts.noSelectedForPlanTitle"), t("estimate.toasts.noSelectedForPlanMsg"), "warning");
      return;
    }
    await submitToPlan(targetRows);
  };

  const handleSelectHistory = async (entry: EstimateHistoryEntry) => {
    setRawText(entry.rawText);
    await runParse(entry.rawText);
  };

  const handleClearHistory = () => {
    setHistory([]);
    saveEstimateHistory([]);
  };

  const { handleAskAiEstimate } = useEstimateAi({ rows, hub, discount, charName, isPlayerFacility, displayTotals });

  const handleTogglePasteOpen = () => setPasteOpen((v) => !v);
  const handleClosePaste = () => setPasteOpen(false);

  const handleHubChange = (next: string) => {
    setHub(next);
    if (rowsRef.current.length > 0) {
      void recalcRows(rowsRef.current, { hub: next, refreshPrices: true });
    }
  };

  const handleDiscountChange = (raw: string) => {
    const value = Number(raw);
    if (!Number.isFinite(value)) return;
    setDiscount(value);
  };

  const handleDiscountCommit = () => {
    const clamped = Math.max(0.01, Math.min(10, Number(discount) || 1));
    setDiscount(clamped);
    if (rowsRef.current.length > 0) {
      void recalcRows(rowsRef.current, { discount: clamped, refreshPrices: false });
    }
  };

  const handleDiscountPreset = (value: number) => {
    setDiscount(value);
    if (rowsRef.current.length > 0) {
      void recalcRows(rowsRef.current, { discount: value, refreshPrices: false });
    }
  };

  const handleRefreshPrices = () => recalcRows(rowsRef.current, { refreshPrices: true });

  const handleCharNameChange = (next: string) => {
    setCharName(next);
    if (rowsRef.current.length > 0) {
      void recalcRows(rowsRef.current, { charName: next, refreshPrices: false });
    }
  };

  const handleFacilityChange = (next: boolean) => {
    setIsPlayerFacility(next);
    if (rowsRef.current.length > 0) {
      void recalcRows(rowsRef.current, { isPlayerFacility: next, refreshPrices: false });
    }
  };

  const handleStartQtyEdit = (row: EstimateRow) => {
    setEditingRowIndex(row.row_index);
    setEditingQty(String(row.qty));
  };

  const handleOpenBlueprintDialog = (row: EstimateRow) => {
    setBpDialogRow(row);
    setBpMe(row.me || 0);
    setBpTe(row.te || 0);
  };

  const handleCloseBlueprintDialog = () => setBpDialogRow(null);

  const handleBlueprintConfirm = () => {
    if (bpDialogRow) {
      updateRowAndRecalc(
        bpDialogRow.row_index,
        (r) => ({ ...r, me: Math.max(0, Math.min(10, bpMe)), te: Math.max(0, Math.min(20, bpTe)) }),
        false
      );
    }
    setBpDialogRow(null);
  };

  const handleOpenPriceDialog = (row: EstimateRow) => {
    setPriceDialogRow(row);
    setCustomPriceInput(row.custom_price !== null ? String(row.custom_price) : String(row.sell_unit || ""));
  };

  const handleClosePriceDialog = () => setPriceDialogRow(null);

  const handleRestoreMarketPrice = () => {
    if (priceDialogRow) {
      updateRowAndRecalc(priceDialogRow.row_index, (r) => ({ ...r, custom_price: null }), false);
    }
    setPriceDialogRow(null);
  };

  const handleCustomPriceConfirm = () => {
    if (priceDialogRow) {
      const trimmed = customPriceInput.replace(/,/g, "").trim();
      const val = trimmed === "" ? null : Number(trimmed);
      if (val !== null && (!Number.isFinite(val) || val < 0)) {
        pushToast(t("estimate.toasts.invalidPriceTitle"), t("estimate.toasts.invalidPriceMsg"), "warning");
        return;
      }
      updateRowAndRecalc(priceDialogRow.row_index, (r) => ({ ...r, custom_price: val }), false);
    }
    setPriceDialogRow(null);
  };

  const handleCopyName = (name: string) => void copyToClipboard(name);

  const handleCopyTypeId = (typeId: number) => void copyToClipboard(String(typeId));

  const handleCopyRowDetail = async (row: EstimateRow) => {
    const line = t("estimate.copy.rowDetail", {
      name: row.name,
      qty: row.qty,
      sell: fmtExact(row.sell_total),
      buy: fmtExact(row.buy_total),
      refine: row.refine_value !== null ? fmtExact(row.refine_value) : "—",
    });
    if (!(await copyToClipboard(line))) return;
    pushToast(t("estimate.toasts.rowCopied"), row.name, "success");
  };

  return {
    loading,
    sendingToPlan,
    pasteOpen,
    rawText,
    rows,
    unmatched,
    totals,
    selectedTotals,
    refineFailed,
    sourceFormat,
    fitMeta,
    fitMultiplier: effectiveFitMult,
    doctrineDialogOpen,
    mergedGroups,
    statusMsg,
    history,
    characters,
    hub,
    discount,
    charName,
    isPlayerFacility,
    editingRowIndex,
    editingQty,
    bpDialogRow,
    bpMe,
    bpTe,
    priceDialogRow,
    customPriceInput,
    matchedCount,
    selectedCount,
    displayTotals,
    refineComparableSell,
    columns,
    ...hangar,
    setRawText,
    setBpMe,
    setBpTe,
    setCustomPriceInput,
    handlePasteFromClipboard,
    runParse,
    clearAll,
    updateRowAndRecalc,
    removeRowByIndex,
    handleToggleSelectAll,
    handleAddToWatchlist,
    handleJumpDetail,
    handleAskAiEstimate,
    copyTotalValue,
    handleCopyMultibuy,
    handleSendToPlan,
    handleSendDoctrineToPlan,
    handleFitMultiplierChange,
    setDoctrineDialogOpen,
    handleSelectHistory,
    handleClearHistory,
    handleTogglePasteOpen,
    handleClosePaste,
    handleHubChange,
    handleDiscountChange,
    handleDiscountCommit,
    handleDiscountPreset,
    handleRefreshPrices,
    handleCharNameChange,
    handleFacilityChange,
    handleStartQtyEdit,
    handleOpenBlueprintDialog,
    handleCloseBlueprintDialog,
    handleBlueprintConfirm,
    handleOpenPriceDialog,
    handleClosePriceDialog,
    handleRestoreMarketPrice,
    handleCustomPriceConfirm,
    handleCopyName,
    handleCopyTypeId,
    handleCopyRowDetail,
  };
}
