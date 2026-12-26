/** 管理估价页的工作区状态、接口请求、事件刷新、行编辑与表格列定义。 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import { apiSend } from "../../../lib/api";
import { copyToClipboard, readFromClipboard } from "../../../lib/desktop";
import { useShellStore } from "../../../stores/useShellStore";
import { buildEstimateColumns } from "../components/EstimateColumns";
import { EMPTY_TOTALS, fmtExact, PENDING_QUERY_KEY } from "../format";
import type { EstimateApiResp, EstimateRow, EstimateTotals } from "../types";
import { useEstimateAi } from "./useEstimateAi";
import { useEstimateConfig } from "./useEstimateConfig";
import { useEstimateHangar } from "./useEstimateHangar";

export function useEstimatePage() {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const setNav = useShellStore((s) => s.setNav);
  const cfgEventTick = useShellStore(
    (s) => (s.eventVersion.hangar_config_changed || 0) + (s.eventVersion.char_config_changed || 0)
  );
  const pricesTick = useShellStore((s) => s.eventVersion.prices_updated || 0);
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
  const [loading, setLoading] = useState(false);
  const [statusMsg, setStatusMsg] = useState("");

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

  const hangar = useEstimateHangar(rows, discount);
  const { loadHangars } = hangar;

  const applyResponse = useCallback((res: EstimateApiResp) => {
    setRows(res.items || []);
    setUnmatched(res.unmatched || []);
    setTotals(res.totals || EMPTY_TOTALS);
    setSelectedTotals(res.selected_totals || res.totals || EMPTY_TOTALS);
    setRefineFailed(Number(res.refine_failed || 0));
    if (Array.isArray(res.characters) && res.characters.length > 0) {
      setCharacters(res.characters);
    }
    if (res.char_name) {
      setCharName(res.char_name);
    }
  }, [setCharacters, setCharName]);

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
        pushToast(t("estimate.toasts.recalcFailed"), String(err), "error");
      } finally {
        setLoading(false);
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

  const runParse = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed) {
      setPasteOpen(true);
      pushToast(t("estimate.toasts.clipboardEmptyTitle"), t("estimate.toasts.clipboardEmptyMsg"), "warning");
      return;
    }
    setLoading(true);
    try {
      const res = await apiSend<EstimateApiResp>("POST", "/api/estimate/parse", {
        text: trimmed,
        hub,
        discount,
        char_name: charName,
        is_player_facility: isPlayerFacility,
      });
      applyResponse(res);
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
      pushToast(t("estimate.toasts.appraisalFailed"), String(err), "error");
    } finally {
      setLoading(false);
    }
  };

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
    setRows([]);
    setUnmatched([]);
    setTotals(EMPTY_TOTALS);
    setSelectedTotals(EMPTY_TOTALS);
    setRefineFailed(0);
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

  const copyTotalValue = (mode: "sell" | "buy") => {
    const val = mode === "sell" ? displayTotals.sell : displayTotals.buy;
    const text = fmtExact(val);
    void copyToClipboard(text);
    const kind = mode === "sell" ? t("estimate.totals.sellTotal") : t("estimate.totals.buyTotal");
    pushToast(
      t("estimate.toasts.copiedTotal"),
      t("estimate.toasts.copiedTotalMsg", { kind, value: text }),
      "success"
    );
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

  const handleCopyRowDetail = (row: EstimateRow) => {
    const line = t("estimate.copy.rowDetail", {
      name: row.name,
      qty: row.qty,
      sell: fmtExact(row.sell_total),
      buy: fmtExact(row.buy_total),
      refine: row.refine_value !== null ? fmtExact(row.refine_value) : "—",
    });
    void copyToClipboard(line);
    pushToast(t("estimate.toasts.rowCopied"), row.name, "success");
  };

  return {
    loading,
    pasteOpen,
    rawText,
    rows,
    unmatched,
    totals,
    selectedTotals,
    refineFailed,
    statusMsg,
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
    handleTogglePasteOpen,
    handleClosePaste,
    handleHubChange,
    handleDiscountChange,
    handleDiscountCommit,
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
