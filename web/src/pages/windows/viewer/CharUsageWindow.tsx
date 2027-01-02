/**
 * 人物占用情况查看窗口（/window/char-usage）。
 */

import React, { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";
import { StandaloneToolWindowShell, useCopyFeedback } from "../StandaloneToolWindowShell";

/* ============================================================================
 * 9. CharUsageWindow (/window/char-usage) — 原版分格容量条
 * ========================================================================== */
interface OccupancyLine {
  line: string;
  label: string;
  active: number;
  max: number;
  cap: number;
}

interface OccupancyRow {
  name: string;
  statusText: string;
  statusToken: string;
  lines: OccupancyLine[];
}

const LINE_BAR_COLOR: Record<string, string> = {
  manufacturing: "var(--primary)",
  research: "var(--accent-cyan)",
  science: "var(--accent-cyan)",
  reaction: "var(--accent-green)",
};

export const CharUsageWindow: React.FC = () => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const { copyNotice, copyText } = useCopyFeedback();
  const [summary, setSummary] = useState("");
  const [rows, setRows] = useState<OccupancyRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [syncingChars, setSyncingChars] = useState(false);
  const reqIdRef = React.useRef(0);
  const mountedRef = React.useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      reqIdRef.current += 1;
    };
  }, []);

  const load = useCallback(async () => {
    const reqId = ++reqIdRef.current;
    setLoading(true);
    try {
      const res = await apiGet<{ summary?: string; rows?: OccupancyRow[] }>("/api/industry/summary/char_usage");
      if (!mountedRef.current || reqId !== reqIdRef.current) return;
      setSummary(res.summary ?? "");
      setRows(Array.isArray(res.rows) ? res.rows : []);
    } catch {
      if (!mountedRef.current || reqId !== reqIdRef.current) return;
      setRows([]);
    } finally {
      if (mountedRef.current && reqId === reqIdRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const handleSyncEsiChars = useCallback(async () => {
    setSyncingChars(true);
    try {
      const res = await apiSend<{ updated_running?: number; rebalanced_pending?: number }>(
        "POST",
        "/api/industry/esi-jobs/sync-char-assignments"
      );
      pushToast(
        t("windows.viewer.charUsage.syncEsiCharsBtn"),
        t("windows.viewer.charUsage.syncEsiCharsOk", {
          updated: res.updated_running ?? 0,
          rebalanced: res.rebalanced_pending ?? 0,
        }),
        "success"
      );
      await load();
    } catch (err) {
      pushToast(t("windows.viewer.charUsage.syncEsiCharsFail"), String(err), "error");
    } finally {
      setSyncingChars(false);
    }
  }, [load, pushToast, t]);

  return (
    <StandaloneToolWindowShell
      toolKey="char-usage"
      title={t("windows.viewer.charUsage.title")}
      subtitle={summary || t("windows.viewer.charUsage.subtitleFallback", { count: rows.length })}
      onRefresh={() => void load()}
      copyNotice={copyNotice}
      statusText={t("windows.viewer.charUsage.status")}
    >
      <div className="shrink-0 flex items-center justify-end gap-2 px-3 pt-2">
        <button
          type="button"
          disabled={syncingChars || loading}
          onClick={() => void handleSyncEsiChars()}
          className="px-2 py-1 text-[11px] rounded-[2px] border border-[var(--accent-cyan)]/60 bg-[var(--accent-cyan)]/10 text-[var(--accent-cyan)] hover:bg-[var(--accent-cyan)]/20 cursor-pointer disabled:opacity-50"
        >
          {syncingChars
            ? t("windows.viewer.charUsage.syncEsiCharsBusy")
            : t("windows.viewer.charUsage.syncEsiCharsBtn")}
        </button>
      </div>
      <div className="flex-1 min-h-0 overflow-auto p-3 space-y-2.5 text-[12px]">
        {loading ? (
          <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
            {t("windows.viewer.charUsage.loading")}
          </div>
        ) : rows.length === 0 ? (
          <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
            {t("windows.viewer.charUsage.empty")}
          </div>
        ) : (
          rows.map((r) => (
            <div
              key={r.name}
              className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2"
            >
              <div className="flex items-center justify-between gap-2">
                <span
                  className="font-semibold text-[var(--text-bright)] cursor-pointer"
                  onDoubleClick={() => void copyText(r.name)}
                >
                  {r.name}
                </span>
                <span
                  className={`px-1.5 py-0.5 text-[10px] rounded-[2px] border ${
                    r.statusToken === "ACCENT_RED"
                      ? "text-[var(--accent-red)] border-[var(--accent-red)]/50 bg-[var(--accent-red)]/10"
                      : r.statusToken === "ACCENT_GREEN"
                      ? "text-[var(--accent-green)] border-[var(--accent-green)]/50 bg-[var(--accent-green)]/10"
                      : "text-[var(--primary)] border-[var(--primary)]/50 bg-[var(--primary)]/10"
                  }`}
                >
                  {r.statusText}
                </span>
              </div>

              <div className="space-y-1.5">
                {r.lines.map((ln) => {
                  const totalSlots = Math.max(ln.max, ln.active, 1);
                  const capColor = LINE_BAR_COLOR[ln.line] ?? "var(--primary)";
                  const overloaded = ln.active > ln.max;
                  return (
                    <div
                      key={ln.line}
                      className="flex items-center gap-2 text-[11px]"
                      title={
                        t("windows.viewer.charUsage.lineTitle", {
                          name: r.name,
                          label: ln.label,
                          active: ln.active,
                          max: ln.max,
                        }) +
                        (overloaded
                          ? t("windows.viewer.charUsage.lineOverloaded", { count: ln.active - ln.max })
                          : "")
                      }
                    >
                      <span
                        className="w-24 max-w-28 truncate shrink-0 text-[var(--text-secondary)]"
                        title={ln.label}
                      >
                        {ln.label}
                      </span>
                      <div className="flex-1 flex items-center gap-1 min-w-0 flex-wrap">
                        {Array.from({ length: totalSlots }).map((_, idx) => {
                          const isFilled = idx < ln.active;
                          const isOverflow = idx >= ln.max;
                          return (
                            <span
                              key={idx}
                              className="h-3.5 min-w-[14px] flex-1 max-w-[28px] rounded-[1px] border"
                              style={{
                                backgroundColor: isOverflow
                                  ? "var(--accent-red)"
                                  : isFilled
                                  ? capColor
                                  : "var(--bg-dark)",
                                borderColor: isOverflow
                                  ? "var(--accent-red)"
                                  : isFilled
                                  ? capColor
                                  : "var(--border)",
                                opacity: isFilled || isOverflow ? 1 : 0.7,
                              }}
                            />
                          );
                        })}
                      </div>
                      <span
                        className={`w-16 shrink-0 text-right font-mono ${
                          overloaded ? "text-[var(--accent-red)] font-semibold" : "text-[var(--text-secondary)]"
                        }`}
                      >
                        {ln.active}/{ln.max}
                        {overloaded ? " !" : ""}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          ))
        )}
      </div>
    </StandaloneToolWindowShell>
  );
};
