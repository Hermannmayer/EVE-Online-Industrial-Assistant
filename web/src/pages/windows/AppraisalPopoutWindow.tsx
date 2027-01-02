/**
 * Compact always-on-top appraisal popout window triggered by global hotkey.
 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiSend } from "../../lib/api";
import { readFromClipboard, subscribeWindowEvent } from "../../lib/desktop";
import { RhineButton, RhineSelect } from "../../components/ui/RhineControls";
import { useTableVirtualizer } from "../../components/table/useTableVirtualizer";
import { StandaloneToolWindowShell, useCopyFeedback } from "./StandaloneToolWindowShell";
import {
  DISCOUNT_PRESETS,
  EMPTY_TOTALS,
  PENDING_ESTIMATE_TEXT_KEY,
  fmtExact,
  fmtHistoryTime,
  fmtShortIsk,
  loadEstimateHistory,
  saveEstimateHistory,
} from "../estimate/format";
import type { EstimateApiResp, EstimateHistoryEntry, EstimateRow, EstimateTotals } from "../estimate/types";

const MAX_CLIPBOARD_BYTES = 200 * 1024;
const HUB_OPTIONS = ["Jita", "Amarr", "Dodixie", "Rens", "Hek"] as const;

export function isNonEveNoiseText(raw: string): boolean {
  const text = (raw || "").trim();
  if (!text) return true;
  if (text.length > MAX_CLIPBOARD_BYTES) return true;
  if (/^https?:\/\/\S+$/i.test(text)) return true;
  if ((text.startsWith("{") && text.endsWith("}")) || (text.startsWith("[") && text.endsWith("]"))) {
    try {
      JSON.parse(text);
      return true;
    } catch {
      return false;
    }
  }
  return false;
}

export const AppraisalPopoutWindow: React.FC = () => {
  const { t } = useTranslation();
  const { copyNotice, copyText } = useCopyFeedback();
  const [hub, setHub] = useState<string>("Jita");
  const [discount, setDiscount] = useState<number>(1.0);
  const [rawText, setRawText] = useState<string>("");
  const [rows, setRows] = useState<EstimateRow[]>([]);
  const [totals, setTotals] = useState<EstimateTotals>(EMPTY_TOTALS);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const [noiseWarning, setNoiseWarning] = useState(false);
  const [history, setHistory] = useState<EstimateHistoryEntry[]>(() => loadEstimateHistory());

  const abortRef = useRef<AbortController | null>(null);
  const reqIdRef = useRef(0);

  const runParse = useCallback(
    async (text: string, targetHub: string, targetDiscount: number, force = false) => {
      const cleaned = (text || "").trim();
      setRawText(text);
      setErrorMsg("");
      if (!cleaned) {
        setNoiseWarning(false);
        setRows([]);
        setTotals(EMPTY_TOTALS);
        return;
      }
      if (!force && isNonEveNoiseText(cleaned)) {
        setNoiseWarning(true);
        setRows([]);
        setTotals(EMPTY_TOTALS);
        return;
      }
      setNoiseWarning(false);
      abortRef.current?.abort();
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      const myReq = ++reqIdRef.current;
      setLoading(true);
      try {
        const res = await apiSend<EstimateApiResp>(
          "POST",
          "/api/estimate/parse",
          {
            text: cleaned,
            hub: targetHub,
            price_hub: targetHub,
            discount: targetDiscount,
            multiplier: targetDiscount,
          },
          { signal: ctrl.signal }
        );
        if (myReq !== reqIdRef.current || ctrl.signal.aborted) return;
        const nextRows = Array.isArray(res?.items) ? res.items : [];
        const nextTotals = res?.totals ?? EMPTY_TOTALS;
        setRows(nextRows);
        setTotals(nextTotals);
        const entry: EstimateHistoryEntry = {
          id: `${Date.now()}`,
          ts: Date.now(),
          rowCount: nextTotals.row_count,
          matchedCount: nextTotals.matched_count,
          sellTotal: nextTotals.sell,
          buyTotal: nextTotals.buy,
          sourceFormat: res?.source_format || "plain",
          rawText: cleaned,
        };
        setHistory((prev) => {
          const deduped = prev.filter((item, idx) => idx > 0 || item.rawText !== cleaned);
          const next = [entry, ...deduped].slice(0, 20);
          saveEstimateHistory(next);
          return next;
        });
      } catch (err) {
        if (ctrl.signal.aborted || myReq !== reqIdRef.current) return;
        setErrorMsg(String(err));
      } finally {
        if (myReq === reqIdRef.current) setLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    const unsub = subscribeWindowEvent("appraisal_clipboard", (payload) => {
      const msg = payload as { text?: string } | null;
      if (typeof msg?.text === "string") {
        void runParse(msg.text, hub, discount);
      }
    });
    return unsub;
  }, [discount, hub, runParse]);

  const handleReadClipboard = useCallback(async () => {
    const text = await readFromClipboard();
    void runParse(text, hub, discount);
  }, [discount, hub, runParse]);

  useEffect(() => {
    void handleReadClipboard();
    // Initial mount reads clipboard once.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleOpenInMain = useCallback(() => {
    if (rawText.trim()) {
      try {
        window.localStorage.setItem(PENDING_ESTIMATE_TEXT_KEY, rawText);
      } catch {
        // ignore storage errors
      }
    }
    const emit = window.electronDesktop?.emit_window_event;
    if (emit) {
      emit("open_main_nav", { nav: "estimate", ts: Date.now() });
    }
  }, [rawText]);

  const statusText = loading
    ? t("windows.appraisal.parsing")
    : t("windows.appraisal.statusSummary", {
        matched: totals.matched_count,
        unmatched: totals.unmatched_count,
      });
  const { scrollRef, indices, topPad, bottomPad } = useTableVirtualizer(rows.length, {
    estimateSize: 40,
    overscan: 10,
  });

  return (
    <StandaloneToolWindowShell
      toolKey="appraisal"
      title={t("windows.appraisal.title")}
      subtitle={t("windows.appraisal.subtitle")}
      defaultOnTop
      copyNotice={copyNotice}
      statusText={statusText}
      headerActions={
        <RhineButton size="compact" onClick={() => void handleReadClipboard()}>
          {t("windows.appraisal.reread")}
        </RhineButton>
      }
      footerActions={
        <RhineButton size="compact" onClick={handleOpenInMain}>
          {t("windows.appraisal.openInMain")}
        </RhineButton>
      }
    >
      <div className="h-full flex flex-col gap-2 p-2.5 overflow-hidden text-[12px]">
        <div className="flex flex-wrap items-center gap-1.5 shrink-0">
          <RhineSelect
            size="compact"
            value={hub}
            onChange={(val) => {
              setHub(val);
              if (rawText.trim()) void runParse(rawText, val, discount, !noiseWarning);
            }}
            options={HUB_OPTIONS.map((h) => ({ value: h, label: h }))}
            className="w-24"
          />
          <div className="flex items-center gap-1">
            {DISCOUNT_PRESETS.map((preset) => (
              <RhineButton
                key={preset.label}
                size="compact"
                variant={discount === preset.value ? "primary" : "default"}
                onClick={() => {
                  setDiscount(preset.value);
                  if (rawText.trim()) void runParse(rawText, hub, preset.value, !noiseWarning);
                }}
              >
                {preset.label}
              </RhineButton>
            ))}
          </div>
          {history.length > 0 && (
            <RhineSelect
              size="compact"
              value=""
              onChange={(id) => {
                const hit = history.find((item) => item.id === id);
                if (hit) void runParse(hit.rawText, hub, discount, true);
              }}
              options={[
                { value: "", label: t("windows.appraisal.historyPlaceholder") },
                ...history.slice(0, 10).map((item) => ({
                  value: item.id,
                  label: `${fmtHistoryTime(item.ts)} ${item.rawText.split(/\r?\n/)[0]?.slice(0, 24) || ""}`,
                })),
              ]}
              className="flex-1 min-w-[120px]"
            />
          )}
        </div>

        {noiseWarning && (
          <div className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-[2px] border border-[var(--accent-yellow)]/50 bg-[var(--accent-yellow)]/10 text-[var(--accent-yellow)] shrink-0">
            <span className="truncate">{t("windows.appraisal.noiseHint")}</span>
            <RhineButton size="compact" onClick={() => void runParse(rawText, hub, discount, true)}>
              {t("windows.appraisal.forceParse")}
            </RhineButton>
          </div>
        )}

        {errorMsg && (
          <div className="px-2.5 py-1.5 rounded-[2px] border border-[var(--accent-red)]/50 bg-[var(--accent-red)]/10 text-[var(--accent-red)] shrink-0 truncate">
            {errorMsg}
          </div>
        )}

        <div className="grid grid-cols-3 gap-1.5 shrink-0 tabular-nums">
          <button
            type="button"
            onClick={() => void copyText(String(Math.round(totals.sell)), t("windows.appraisal.sellTotal"))}
            className="p-2 text-left rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] hover:border-[var(--primary)]/60 cursor-pointer"
          >
            <div className="text-[10px] text-[var(--text-secondary)]">{t("windows.appraisal.sellTotal")}</div>
            <div className="font-semibold text-[var(--accent-green)]">{fmtShortIsk(totals.sell)}</div>
          </button>
          <button
            type="button"
            onClick={() => void copyText(String(Math.round(totals.buy)), t("windows.appraisal.buyTotal"))}
            className="p-2 text-left rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] hover:border-[var(--primary)]/60 cursor-pointer"
          >
            <div className="text-[10px] text-[var(--text-secondary)]">{t("windows.appraisal.buyTotal")}</div>
            <div className="font-semibold text-[var(--primary)]">{fmtShortIsk(totals.buy)}</div>
          </button>
          <button
            type="button"
            onClick={() => void copyText(String(Math.round(totals.avg)), t("windows.appraisal.avgTotal"))}
            className="p-2 text-left rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] hover:border-[var(--primary)]/60 cursor-pointer"
          >
            <div className="text-[10px] text-[var(--text-secondary)]">{t("windows.appraisal.avgTotal")}</div>
            <div className="font-semibold text-[var(--text-bright)]">{fmtShortIsk(totals.avg)}</div>
          </button>
          <button
            type="button"
            onClick={() => void copyText(fmtExact(totals.volume, 2), t("windows.appraisal.volumeTotal"))}
            className="p-2 text-left rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] hover:border-[var(--primary)]/60 cursor-pointer col-span-2"
          >
            <div className="text-[10px] text-[var(--text-secondary)]">{t("windows.appraisal.volumeTotal")}</div>
            <div className="font-semibold text-[var(--text-primary)]">{fmtExact(totals.volume, 2)} m³</div>
          </button>
          <button
            type="button"
            onClick={() => void copyText(String(Math.round(totals.refine)), t("windows.appraisal.refineTotal"))}
            className="p-2 text-left rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] hover:border-[var(--primary)]/60 cursor-pointer"
          >
            <div className="text-[10px] text-[var(--text-secondary)]">{t("windows.appraisal.refineTotal")}</div>
            <div className="font-semibold text-[var(--accent-yellow)]">{fmtShortIsk(totals.refine)}</div>
          </button>
        </div>

        <div ref={scrollRef} className="flex-1 min-h-0 overflow-y-auto rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)]">
          {rows.length === 0 ? (
            <div className="h-full flex items-center justify-center text-[var(--text-secondary)] px-4 text-center">
              {t("windows.appraisal.emptyHint")}
            </div>
          ) : (
            <div className="divide-y divide-[var(--border)]/50">
              {topPad > 0 && <div aria-hidden="true" style={{ height: topPad }} />}
              {indices.map((idx) => {
                const row = rows[idx]!;
                return (
                <div
                  key={`${row.type_id ?? row.raw_name}-${idx}`}
                  className={`flex items-center justify-between gap-2 px-2.5 py-1.5 ${
                    row.matched ? "" : "bg-[var(--accent-yellow)]/10 text-[var(--accent-yellow)]"
                  }`}
                >
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-medium">
                      {row.name || row.raw_name}
                      <span className="ml-1.5 text-[11px] text-[var(--text-secondary)] tabular-nums">
                        x{Math.max(1, Math.round(row.qty || 1))}
                      </span>
                    </div>
                  </div>
                  <div className="shrink-0 text-right tabular-nums text-[11px]">
                    {row.matched ? (
                      <>
                        <div className="text-[var(--accent-green)]">{fmtShortIsk(row.sell_total)}</div>
                        <div className="text-[var(--text-secondary)]">{fmtShortIsk(row.buy_total)}</div>
                      </>
                    ) : (
                      <span>{t("windows.appraisal.unmatched")}</span>
                    )}
                  </div>
                </div>
                );
              })}
              {bottomPad > 0 && <div aria-hidden="true" style={{ height: bottomPad }} />}
            </div>
          )}
        </div>
      </div>
    </StandaloneToolWindowShell>
  );
};
