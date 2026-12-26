/**
 * 商贸查询域弹窗集合：
 * 1) ItemSearchDialog（物品模糊搜索选择弹窗，支持键盘上下选行与回车确认）
 * 2) OrderChangeDialog（Marketlogs 导出挂单差异预览、逐行处置切换与落库记账）
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { readFromClipboard } from "../../lib/desktop";
import { RhineBadge, RhineButton } from "../ui/RhineControls";
import { RhineDialog } from "../ui/RhineDialog";

export interface QuerySuggestItem {
  type_id: number;
  zh_name?: string;
  en_name?: string;
  name?: string;
  text?: string;
  volume?: number;
  icon_url?: string;
}

/* ============================================================================
 * 1. 物品搜索选择弹窗 (ItemSearchDialog)
 * ========================================================================== */
export const ItemSearchDialog: React.FC<{
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onSelect: (typeId: number, name: string) => void;
  title?: string;
}> = ({ open, onOpenChange, onSelect, title }) => {
  const { t } = useTranslation();
  const tRef = useRef(t);
  tRef.current = t;
  const [query, setQuery] = useState("");
  const [items, setItems] = useState<QuerySuggestItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const reqIdRef = useRef(0);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setItems([]);
    setError("");
    setActiveIndex(0);
    setLoading(false);
    const timer = window.setTimeout(() => inputRef.current?.focus(), 20);
    return () => window.clearTimeout(timer);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const kw = query.trim();
    if (!kw) {
      reqIdRef.current += 1;
      setItems([]);
      setError("");
      setLoading(false);
      setActiveIndex(0);
      return;
    }
    const seq = ++reqIdRef.current;
    setLoading(true);
    setError("");
    const timer = window.setTimeout(() => {
      void apiGet<QuerySuggestItem[]>(`/api/query/suggest?q=${encodeURIComponent(kw)}&limit=50`)
        .then((res) => {
          if (seq !== reqIdRef.current) return;
          const list = Array.isArray(res) ? res : [];
          setItems(list);
          setActiveIndex(0);
        })
        .catch((err) => {
          if (seq !== reqIdRef.current) return;
          setItems([]);
          setError(tRef.current("dialogs.query.itemSearch.searchFailed", { error: String(err) }));
        })
        .finally(() => {
          if (seq === reqIdRef.current) setLoading(false);
        });
    }, 180);
    return () => window.clearTimeout(timer);
  }, [open, query]);

  useEffect(() => {
    const container = listRef.current;
    if (!container) return;
    const el = container.querySelector<HTMLElement>(`[data-idx="${activeIndex}"]`);
    if (el) el.scrollIntoView({ block: "nearest" });
  }, [activeIndex]);

  const displayNameOf = (it: QuerySuggestItem) => it.zh_name || it.name || it.en_name || `#${it.type_id}`;

  const confirmItem = useCallback(
    (item?: QuerySuggestItem | null) => {
      const target = item ?? items[activeIndex] ?? (items.length === 1 ? items[0] : null);
      if (!target) return;
      onSelect(target.type_id, displayNameOf(target));
      onOpenChange(false);
    },
    [items, activeIndex, onSelect, onOpenChange]
  );

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown") {
      if (items.length === 0) return;
      e.preventDefault();
      setActiveIndex((idx) => (idx + 1) % items.length);
    } else if (e.key === "ArrowUp") {
      if (items.length === 0) return;
      e.preventDefault();
      setActiveIndex((idx) => (idx - 1 + items.length) % items.length);
    } else if (e.key === "Enter") {
      if (items.length > 0) {
        e.preventDefault();
        confirmItem();
      }
    }
  };

  const canConfirm = items.length === 1 || (items.length > 0 && activeIndex >= 0 && activeIndex < items.length);

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={title ?? t("dialogs.query.itemSearch.title")}
      subtitle={t("dialogs.query.itemSearch.subtitle")}
      width={620}
      height={500}
      error={error}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>{t("dialogs.query.itemSearch.cancel")}</RhineButton>
          <RhineButton variant="primary" disabled={!canConfirm} onClick={() => confirmItem()}>
            {t("dialogs.query.itemSearch.select")}
          </RhineButton>
        </>
      }
    >
      <div className="flex flex-col h-full gap-2.5" style={{ fontSize: "var(--fs-base)" }}>
        <div className="relative flex items-center bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] focus-within:border-[var(--primary)]">
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={t("dialogs.query.itemSearch.placeholder")}
            title={query || t("dialogs.query.itemSearch.placeholder")}
            style={{ fontSize: "var(--fs-base)" }}
            className="w-full bg-transparent px-3 py-1.5 text-[var(--text-primary)] outline-none placeholder:text-[var(--text-secondary)]/70"
          />
          {query && (
            <button
              type="button"
              onClick={() => {
                setQuery("");
                inputRef.current?.focus();
              }}
              className="px-2 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
              aria-label={t("dialogs.query.itemSearch.clear")}
            >
              ×
            </button>
          )}
        </div>

        <div className="flex items-center justify-between text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
          <span>
            {loading
              ? t("dialogs.query.itemSearch.searching")
              : query.trim()
              ? t("dialogs.query.itemSearch.matched", { total: items.length })
              : t("dialogs.query.itemSearch.enterKeyword")}
          </span>
          <span>{t("dialogs.query.itemSearch.navigationHint")}</span>
        </div>

        <div
          ref={listRef}
          className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]"
        >
          {!query.trim() ? (
            <div className="h-full flex items-center justify-center text-[var(--text-secondary)] p-6">
              {t("dialogs.query.itemSearch.emptyHint")}
            </div>
          ) : loading && items.length === 0 ? (
            <div className="h-full flex items-center justify-center text-[var(--text-secondary)] p-6">
              {t("dialogs.query.itemSearch.loading")}
            </div>
          ) : items.length === 0 ? (
            <div className="h-full flex items-center justify-center text-[var(--text-secondary)] p-6">
              {t("dialogs.query.itemSearch.noResults")}
            </div>
          ) : (
            <table className="w-full border-collapse text-left">
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                <tr>
                  <th className="px-2.5 py-1.5 font-medium">{t("dialogs.query.itemSearch.columnItemZh")}</th>
                  <th className="px-2.5 py-1.5 font-medium">{t("dialogs.query.itemSearch.columnEnglish")}</th>
                  <th className="px-2.5 py-1.5 font-medium text-right w-24">Type ID</th>
                </tr>
              </thead>
              <tbody>
                {items.map((it, idx) => {
                  const selected = idx === activeIndex;
                  const iconSrc = it.icon_url || `/api/icons/${it.type_id}.png`;
                  return (
                    <tr
                      key={it.type_id}
                      data-idx={idx}
                      onMouseEnter={() => setActiveIndex(idx)}
                      onClick={() => setActiveIndex(idx)}
                      onDoubleClick={() => confirmItem(it)}
                      className={`border-b border-[var(--border)]/35 cursor-pointer transition-colors ${
                        selected
                          ? "bg-[var(--primary)]/18 text-[var(--text-bright)]"
                          : idx % 2 === 1
                          ? "bg-[var(--row-stripe-bg)] hover:bg-[var(--bg-hover)]"
                          : "hover:bg-[var(--bg-hover)]"
                      }`}
                    >
                      <td className="px-2.5 py-1.5">
                        <div className="flex items-center gap-2 min-w-0">
                          <img
                            src={iconSrc}
                            alt=""
                            loading="lazy"
                            className="w-5 h-5 shrink-0 object-contain"
                            onError={(e) => {
                              (e.currentTarget as HTMLImageElement).style.visibility = "hidden";
                            }}
                          />
                          <span className="truncate font-medium">{it.zh_name || it.name || `#${it.type_id}`}</span>
                        </div>
                      </td>
                      <td className="px-2.5 py-1.5 text-[var(--text-secondary)] truncate max-w-[200px]">
                        {it.en_name || "—"}
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono tabular-nums text-[var(--text-secondary)]">
                        #{it.type_id}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </RhineDialog>
  );
};

/* ============================================================================
 * 2. 订单变动确认与 Marketlogs 导入弹窗 (OrderChangeDialog)
 * ========================================================================== */
interface OrderDiffChange {
  order_id: number;
  type_id: number;
  name: string;
  is_buy: number;
  price: number;
  volume: number;
  delta: number;
  kind: "gone" | "partial" | string;
  kind_text: string;
  new_remain: number | null;
  default_outcome?: "filled" | "cancelled";
}

interface MarketLogsDiffResp {
  ok: boolean;
  applied?: boolean;
  error?: string;
  source?: string;
  imported_count?: number;
  unparsed?: number;
  changes?: OrderDiffChange[];
  outcomes_applied?: number;
  wallet_before?: number;
  estimated_delta?: number;
  wallet_delta?: number;
  wallet_after?: number;
  wallet_after_estimate?: number;
}

type DiffOutcome = "filled" | "cancelled";

export const OrderChangeDialog: React.FC<{
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onApplied: (summary: string) => void;
  onError: (msg: string) => void;
}> = ({ open, onOpenChange, onApplied, onError }) => {
  const { t } = useTranslation();
  const [csvText, setCsvText] = useState("");
  const [useLatestExport, setUseLatestExport] = useState(false);
  const [previewing, setPreviewing] = useState(false);
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState("");
  const [preview, setPreview] = useState<MarketLogsDiffResp | null>(null);
  const [outcomes, setOutcomes] = useState<Record<number, DiffOutcome>>({});

  useEffect(() => {
    if (!open) return;
    setError("");
    setPreview(null);
    setOutcomes({});
    setUseLatestExport(false);
  }, [open]);

  const changes = useMemo(() => (Array.isArray(preview?.changes) ? preview.changes : []), [preview]);

  const goneCount = useMemo(() => changes.filter((c) => c.kind === "gone").length, [changes]);
  const partialCount = useMemo(() => changes.filter((c) => c.kind === "partial").length, [changes]);

  const computedDelta = useMemo(
    () =>
      changes.reduce((sum, c) => {
        const chosen = outcomes[c.order_id] ?? c.default_outcome ?? "filled";
        return sum + (chosen === "filled" ? Number(c.delta || 0) : 0);
      }, 0),
    [changes, outcomes]
  );

  const walletBefore = Number(preview?.wallet_before ?? 0);
  const walletAfterEst = walletBefore + computedDelta;

  const runPreview = async (mode: "text" | "latest") => {
    setError("");
    const useLatest = mode === "latest";
    if (!useLatest && !csvText.trim()) {
      setError(t("dialogs.query.orderChange.pasteRequired"));
      return;
    }
    setPreviewing(true);
    setUseLatestExport(useLatest);
    try {
      const res = await apiSend<MarketLogsDiffResp>("POST", "/api/query/orders/marketlogs-diff", {
        csv_text: useLatest ? null : csvText,
        use_latest_export: useLatest,
        apply: false,
      });
      if (!res.ok) {
        const msg = res.error || t("dialogs.query.orderChange.parseFailed");
        setPreview(null);
        setOutcomes({});
        setError(msg);
        return;
      }
      const nextChanges = Array.isArray(res.changes) ? res.changes : [];
      const initOutcomes: Record<number, DiffOutcome> = {};
      for (const ch of nextChanges) {
        initOutcomes[ch.order_id] = ch.default_outcome === "cancelled" ? "cancelled" : "filled";
      }
      setOutcomes(initOutcomes);
      setPreview(res);
    } catch (err) {
      setPreview(null);
      setOutcomes({});
      setError(t("dialogs.query.orderChange.previewFailed", { error: String(err) }));
    } finally {
      setPreviewing(false);
    }
  };

  const handlePasteClipboard = async () => {
    setError("");
    try {
      const text = await readFromClipboard();
      if (!text || !text.trim()) {
        setError(t("dialogs.query.orderChange.clipboardEmpty"));
        return;
      }
      setCsvText(text);
      setUseLatestExport(false);
      setPreview(null);
    } catch (err) {
      setError(t("dialogs.query.orderChange.clipboardReadFailed", { error: String(err) }));
    }
  };

  const setAllOutcomes = (value: DiffOutcome) => {
    const next: Record<number, DiffOutcome> = {};
    for (const ch of changes) next[ch.order_id] = value;
    setOutcomes(next);
  };

  const handleApply = async () => {
    if (!preview?.ok) return;
    setError("");
    setApplying(true);
    try {
      const payloadOutcomes = changes.map((c) => ({
        order_id: c.order_id,
        outcome: outcomes[c.order_id] ?? c.default_outcome ?? "filled",
      }));
      const res = await apiSend<MarketLogsDiffResp>("POST", "/api/query/orders/marketlogs-diff", {
        csv_text: useLatestExport ? null : csvText,
        use_latest_export: useLatestExport,
        apply: true,
        outcomes: payloadOutcomes,
      });
      if (!res.ok) {
        const msg = res.error || t("dialogs.query.orderChange.applyFailed");
        setError(msg);
        onError(msg);
        return;
      }
      const delta = Number(res.wallet_delta ?? 0);
      const after = Number(res.wallet_after ?? 0);
      const summary = t("dialogs.query.orderChange.appliedSummary", {
        orderCount: res.imported_count ?? 0,
        source: res.source ?? "clipboard",
        outcomeCount: res.outcomes_applied ?? 0,
        delta: `${delta >= 0 ? "+" : ""}${fmtIsk(delta, 2)}`,
        balance: fmtIsk(after, 2),
      });
      onApplied(summary);
      onOpenChange(false);
    } catch (err) {
      const msg = t("dialogs.query.orderChange.applyFailedWithError", { error: String(err) });
      setError(msg);
      onError(msg);
    } finally {
      setApplying(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("dialogs.query.orderChange.title")}
      subtitle={t("dialogs.query.orderChange.subtitle")}
      width={820}
      height={620}
      error={error}
      footer={
        <div className="flex items-center justify-between w-full gap-2 flex-wrap">
          <div className="flex items-center gap-2">
            {changes.length > 0 && (
              <>
                <RhineButton size="compact" onClick={() => setAllOutcomes("filled")}>
                  {t("dialogs.query.orderChange.setAllFilled")}
                </RhineButton>
                <RhineButton size="compact" onClick={() => setAllOutcomes("cancelled")}>
                  {t("dialogs.query.orderChange.setAllCancelled")}
                </RhineButton>
              </>
            )}
          </div>
          <div className="flex items-center gap-2">
            <RhineButton onClick={() => onOpenChange(false)}>
              {t("dialogs.query.orderChange.cancel")}
            </RhineButton>
            <RhineButton
              variant="primary"
              disabled={!preview?.ok || applying || previewing}
              onClick={() => void handleApply()}
            >
              {applying ? t("dialogs.query.orderChange.applying") : t("dialogs.query.orderChange.apply")}
            </RhineButton>
          </div>
        </div>
      }
    >
      <div className="flex flex-col h-full gap-3" style={{ fontSize: "var(--fs-base)" }}>
        <div className="space-y-2">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
              {t("dialogs.query.orderChange.intro")}
            </span>
            <div className="flex items-center gap-1.5">
              <RhineButton size="compact" onClick={() => void handlePasteClipboard()}>
                {t("dialogs.query.orderChange.pasteClipboard")}
              </RhineButton>
              <RhineButton
                size="compact"
                disabled={previewing}
                onClick={() => void runPreview("latest")}
              >
                {previewing && useLatestExport
                  ? t("dialogs.query.orderChange.reading")
                  : t("dialogs.query.orderChange.readLatest")}
              </RhineButton>
              <RhineButton
                size="compact"
                variant="primary"
                disabled={previewing || !csvText.trim()}
                onClick={() => void runPreview("text")}
              >
                {previewing && !useLatestExport
                  ? t("dialogs.query.orderChange.parsing")
                  : t("dialogs.query.orderChange.preview")}
              </RhineButton>
            </div>
          </div>
          <textarea
            value={csvText}
            onChange={(e) => {
              setCsvText(e.target.value);
              if (useLatestExport) setUseLatestExport(false);
            }}
            rows={4}
            placeholder={t("dialogs.query.orderChange.placeholder")}
            className="w-full resize-none bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] px-2.5 py-1.5 font-mono text-[var(--text-primary)] outline-none focus:border-[var(--primary)] placeholder:text-[var(--text-secondary)]/60"
            style={{ fontSize: "var(--fs-sm)" }}
          />
        </div>

        {preview?.ok && (
          <div className="flex items-center justify-between gap-3 px-3 py-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] flex-wrap">
            <div className="flex items-center gap-2 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
              <RhineBadge tone="primary">
                {t("dialogs.query.orderChange.source", { source: preview.source || "clipboard" })}
              </RhineBadge>
              <span>{t("dialogs.query.orderChange.validOrders", { count: preview.imported_count ?? 0 })}</span>
              {Number(preview.unparsed ?? 0) > 0 && (
                <span>{t("dialogs.query.orderChange.skippedRows", { count: preview.unparsed })}</span>
              )}
              <span>
                · {t("dialogs.query.orderChange.gone")} <b className="text-[var(--text-bright)]">{goneCount}</b> /{" "}
                {t("dialogs.query.orderChange.partial")}{" "}
                <b className="text-[var(--text-bright)]">{partialCount}</b>
              </span>
            </div>
            <div className="flex items-center gap-4 font-mono tabular-nums" style={{ fontSize: "var(--fs-sm)" }}>
              <span className="text-[var(--text-secondary)]">
                {t("dialogs.query.orderChange.originalBalance", { amount: fmtIsk(walletBefore, 2) })}
              </span>
              <span
                className={
                  computedDelta > 0
                    ? "text-[var(--accent-green)] font-semibold"
                    : computedDelta < 0
                    ? "text-[var(--accent-red)] font-semibold"
                    : "text-[var(--text-secondary)]"
                }
              >
                {t("dialogs.query.orderChange.estimatedChange", {
                  delta: `${computedDelta >= 0 ? "+" : ""}${fmtIsk(computedDelta, 2)}`,
                })}
              </span>
              <span className="text-[var(--text-bright)]">
                {t("dialogs.query.orderChange.estimatedBalance", { amount: fmtIsk(walletAfterEst, 2) })}
              </span>
            </div>
          </div>
        )}

        <div className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
          {!preview?.ok ? (
            <div className="h-full flex items-center justify-center text-[var(--text-secondary)] p-8">
              {t("dialogs.query.orderChange.emptyPrompt")}
            </div>
          ) : changes.length === 0 ? (
            <div className="h-full flex flex-col items-center justify-center gap-1 text-[var(--text-secondary)] p-8">
              <span>{t("dialogs.query.orderChange.noChanges")}</span>
              <span style={{ fontSize: "var(--fs-sm)" }}>{t("dialogs.query.orderChange.refreshHint")}</span>
            </div>
          ) : (
            <table className="w-full border-collapse text-left">
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                <tr>
                  <th className="px-2.5 py-1.5 font-medium">{t("dialogs.query.orderChange.item")}</th>
                  <th className="px-2 py-1.5 font-medium w-12 text-center">{t("dialogs.query.orderChange.side")}</th>
                  <th className="px-2 py-1.5 font-medium w-28 text-right">{t("dialogs.query.orderChange.price")}</th>
                  <th className="px-2 py-1.5 font-medium w-24 text-right">{t("dialogs.query.orderChange.qtyChange")}</th>
                  <th className="px-2 py-1.5 font-medium w-32">{t("dialogs.query.orderChange.changeType")}</th>
                  <th className="px-2.5 py-1.5 font-medium w-44">{t("dialogs.query.orderChange.resolution")}</th>
                </tr>
              </thead>
              <tbody>
                {changes.map((ch, idx) => {
                  const isBuy = Boolean(ch.is_buy);
                  const chosen: DiffOutcome = outcomes[ch.order_id] ?? ch.default_outcome ?? "filled";
                  const fillLabel = isBuy
                    ? t("dialogs.query.orderChange.filledBuy")
                    : t("dialogs.query.orderChange.filledSell");
                  return (
                    <tr
                      key={ch.order_id}
                      className={`border-b border-[var(--border)]/35 ${idx % 2 === 1 ? "bg-[var(--row-stripe-bg)]" : ""}`}
                    >
                      <td
                        className="px-2.5 py-1.5 truncate max-w-[200px]"
                        title={t("dialogs.query.orderChange.orderIdTitle", { id: ch.order_id, name: ch.name })}
                      >
                        {ch.name}
                      </td>
                      <td
                        className={`px-2 py-1.5 text-center font-medium ${
                          isBuy ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
                        }`}
                      >
                        {isBuy ? t("dialogs.query.orderChange.buy") : t("dialogs.query.orderChange.sell")}
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono tabular-nums">
                        {fmtNum(ch.price, 2)}
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono tabular-nums">
                        {fmtNum(ch.volume)}
                      </td>
                      <td className="px-2 py-1.5 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                        {ch.kind_text ||
                          (ch.kind === "gone"
                            ? t("dialogs.query.orderChange.goneDesc")
                            : t("dialogs.query.orderChange.partialDesc"))}
                      </td>
                      <td className="px-2.5 py-1.5">
                        <select
                          value={chosen}
                          onChange={(e) =>
                            setOutcomes((prev) => ({
                              ...prev,
                              [ch.order_id]: e.target.value === "cancelled" ? "cancelled" : "filled",
                            }))
                          }
                          className="w-full bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
                          style={{ fontSize: "var(--fs-sm)" }}
                        >
                          <option value="filled">{fillLabel}</option>
                          <option value="cancelled">{t("dialogs.query.orderChange.cancelled")}</option>
                        </select>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </RhineDialog>
  );
};
