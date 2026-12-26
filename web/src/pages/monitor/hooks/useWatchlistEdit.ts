/** 关注列表面板的备注、阈值、删除、右键菜单与全屏状态 Hook。 */

import { useEffect, useRef, useState } from "react";
import type {
  Dispatch,
  KeyboardEvent as ReactKeyboardEvent,
  MouseEvent as ReactMouseEvent,
  SetStateAction,
} from "react";
import { apiSend, fmtIsk, fmtNum } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import type {
  ContextMenuState,
  DispatchAi,
  FullscreenChart,
  PushToast,
  ThresholdDialogState,
  WatchDetailPayload,
  WatchItem,
} from "../types/watchlist";
import { formatMultibuyClean, fmtPct } from "../components/watchlist/watchlistFormat";

export interface UseWatchlistEditArgs {
  activeItem: WatchItem | null;
  items: WatchItem[];
  selectedId: number | null;
  detail: WatchDetailPayload | null;
  klineDays: number;
  showMaterials: boolean;
  setItems: Dispatch<SetStateAction<WatchItem[]>>;
  setDetail: Dispatch<SetStateAction<WatchDetailPayload | null>>;
  setSelectedId: Dispatch<SetStateAction<number | null>>;
  loadList: (keepSelection?: boolean) => Promise<void>;
  loadDetail: (itemId: number | null, days: number, includeMaterials: boolean) => Promise<void>;
  checkAlerts: (manual?: boolean) => Promise<void>;
  pushToast: PushToast;
  dispatchAi: DispatchAi;
}

export function useWatchlistEdit({
  activeItem,
  items,
  selectedId,
  detail,
  klineDays,
  showMaterials,
  setItems,
  setDetail,
  setSelectedId,
  loadList,
  loadDetail,
  checkAlerts,
  pushToast,
  dispatchAi,
}: UseWatchlistEditArgs) {
  const [noteDraft, setNoteDraft] = useState<string>("");
  const [savingNote, setSavingNote] = useState(false);
  const [fullscreenChart, setFullscreenChart] = useState<null | "kline" | "bom">(null);

  const [thresholdDlg, setThresholdDlg] = useState<ThresholdDialogState>({
    open: false,
    item: null,
    kind: "buy",
    value: "",
    saving: false,
    error: "",
  });

  const [deleteTarget, setDeleteTarget] = useState<WatchItem | null>(null);
  const [deleting, setDeleting] = useState(false);

  const [ctxMenu, setCtxMenu] = useState<ContextMenuState | null>(null);
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (activeItem) setNoteDraft(activeItem.note || "");
  }, [activeItem?.id]);

  const handleSaveNote = async () => {
    if (!activeItem || noteDraft === (activeItem.note || "")) return;
    setSavingNote(true);
    try {
      await apiSend("PATCH", `/api/pulse/watchlist/${activeItem.id}`, { note: noteDraft });
      setItems((prev) =>
        prev.map((it) => (it.id === activeItem.id ? { ...it, note: noteDraft } : it))
      );
      setDetail((prev) =>
        prev && prev.item.id === activeItem.id
          ? { ...prev, note: noteDraft, item: { ...prev.item, note: noteDraft } }
          : prev
      );
      pushToast("备注已保存", activeItem.name, "success");
    } catch (err) {
      pushToast("保存备注失败", String(err), "error");
    } finally {
      setSavingNote(false);
    }
  };

  const openThreshold = (item: WatchItem, kind: "buy" | "sell") => {
    const currentVal = kind === "buy" ? item.price_threshold_buy : item.price_threshold_sell;
    setThresholdDlg({
      open: true,
      item,
      kind,
      value: currentVal !== null && currentVal !== undefined ? String(currentVal) : "",
      saving: false,
      error: "",
    });
  };

  const handleThresholdOpenChange = (open: boolean) => {
    setThresholdDlg((d) => ({ ...d, open }));
  };

  const handleThresholdValueChange = (value: string) => {
    setThresholdDlg((d) => ({ ...d, value, error: "" }));
  };

  const handleThresholdCancel = () => {
    setThresholdDlg((d) => ({ ...d, open: false }));
  };

  const submitThreshold = async () => {
    const target = thresholdDlg.item;
    if (!target) return;
    const raw = thresholdDlg.value.trim();
    let parsed: number | null = null;
    if (raw !== "") {
      const n = Number(raw);
      if (!Number.isFinite(n) || n < 0) {
        setThresholdDlg((d) => ({ ...d, error: "请输入非负数字（留空清除阈值）" }));
        return;
      }
      parsed = n === 0 ? null : n;
    }
    setThresholdDlg((d) => ({ ...d, saving: true, error: "" }));
    try {
      const payload =
        thresholdDlg.kind === "buy"
          ? { price_threshold_buy: parsed }
          : { price_threshold_sell: parsed };
      await apiSend("PATCH", `/api/pulse/watchlist/${target.id}`, payload);
      setThresholdDlg((d) => ({ ...d, open: false, saving: false }));
      await loadList(true);
      if (selectedId === target.id) {
        await loadDetail(target.id, klineDays, showMaterials);
      }
      void checkAlerts(false);
      pushToast(
        thresholdDlg.kind === "buy" ? "买价阈值已更新" : "卖价阈值已更新",
        `${target.name} → ${parsed === null ? "已清除" : `${fmtNum(parsed, 2)} ISK`}`,
        "success"
      );
    } catch (err) {
      setThresholdDlg((d) => ({ ...d, saving: false, error: String(err) }));
    }
  };

  const requestDelete = (item: WatchItem) => {
    setDeleteTarget(item);
  };

  const requestDeleteActive = () => {
    if (activeItem) setDeleteTarget(activeItem);
  };

  const handleDeleteOpenChange = (open: boolean) => {
    if (!open) setDeleteTarget(null);
  };

  const handleDeleteCancel = () => {
    setDeleteTarget(null);
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await apiSend("DELETE", `/api/pulse/watchlist/${deleteTarget.id}`);
      const removedId = deleteTarget.id;
      setDeleteTarget(null);
      await loadList(true);
      if (selectedId === removedId) setDetail(null);
      pushToast("已取消关注", deleteTarget.name, "info");
    } catch (err) {
      pushToast("删除失败", String(err), "error");
    } finally {
      setDeleting(false);
    }
  };

  const copyMultibuy = async (item: { name: string }, qty = 1) => {
    const line = formatMultibuyClean(item.name, qty);
    if (!line) return;
    await copyToClipboard(line);
    pushToast("已复制 Multibuy", line, "success");
  };

  const handleAskWithRefLines = () => {
    if (!activeItem) return;
    const refs = (detail?.ref_lines || [])
      .map((r) => `${r.label} ${fmtIsk(r.value, 2)} ISK`)
      .join("、");
    const prompt = [
      `请分析关注物品「${activeItem.name}」（type_id=${activeItem.type_id}，枢纽 ${activeItem.region}）。`,
      `当前卖价 ${fmtIsk(detail?.latest_sell_price ?? activeItem.last_sell_price, 2)} ISK，买价 ${fmtIsk(detail?.latest_buy_price ?? activeItem.last_buy_price, 2)} ISK，较加入 ${fmtPct(activeItem.added_chg_pct)}。`,
      refs ? `参考线：${refs}。` : "暂未设置参考线，请结合近 90 日区间给出进料与止盈建议。",
    ].join(" ");
    dispatchAi(prompt, [
      { id: `item:${activeItem.type_id}`, label: activeItem.name, type: "item" },
    ]);
  };

  const handleSelectItem = (id: number) => {
    setSelectedId(id);
    listRef.current?.focus();
  };

  const openContextMenu = (ev: ReactMouseEvent<HTMLDivElement>, item: WatchItem) => {
    ev.preventDefault();
    setSelectedId(item.id);
    setCtxMenu({
      x: Math.min(ev.clientX, window.innerWidth - 190),
      y: Math.min(ev.clientY, window.innerHeight - 220),
      item,
    });
  };

  const handleListKeyDown = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    if (items.length === 0) return;
    const idx = items.findIndex((it) => it.id === selectedId);
    if (e.key === "ArrowDown") {
      e.preventDefault();
      const nextIdx = idx < 0 ? 0 : Math.min(items.length - 1, idx + 1);
      setSelectedId(items[nextIdx].id);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      const nextIdx = idx < 0 ? items.length - 1 : Math.max(0, idx - 1);
      setSelectedId(items[nextIdx].id);
    } else if (e.key === "Delete" && activeItem) {
      e.preventDefault();
      setDeleteTarget(activeItem);
    }
  };

  return {
    noteDraft,
    setNoteDraft,
    savingNote,
    fullscreenChart,
    setFullscreenChart,
    thresholdDlg,
    deleteTarget,
    deleting,
    ctxMenu,
    setCtxMenu,
    listRef,
    handleSaveNote,
    openThreshold,
    handleThresholdOpenChange,
    handleThresholdValueChange,
    handleThresholdCancel,
    submitThreshold,
    requestDelete,
    requestDeleteActive,
    handleDeleteOpenChange,
    handleDeleteCancel,
    confirmDelete,
    copyMultibuy,
    handleAskWithRefLines,
    handleSelectItem,
    openContextMenu,
    handleListKeyDown,
  };
}
