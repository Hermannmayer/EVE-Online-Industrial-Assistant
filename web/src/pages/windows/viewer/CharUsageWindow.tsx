/**
 * 人物占用情况查看窗口（/window/char-usage）。
 */

import React, { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../../../lib/api";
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
  const { copyNotice, copyText } = useCopyFeedback();
  const [summary, setSummary] = useState("");
  const [rows, setRows] = useState<OccupancyRow[]>([]);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiGet<{ summary?: string; rows?: OccupancyRow[] }>("/api/industry/summary/char_usage");
      setSummary(res.summary ?? "");
      setRows(Array.isArray(res.rows) ? res.rows : []);
    } catch {
      setRows([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <StandaloneToolWindowShell
      toolKey="char-usage"
      title={t("windows.viewer.charUsage.title")}
      subtitle={summary || t("windows.viewer.charUsage.subtitleFallback", { count: rows.length })}
      onRefresh={() => void load()}
      copyNotice={copyNotice}
      statusText={t("windows.viewer.charUsage.status")}
    >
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
                      <span className="w-10 shrink-0 text-[var(--text-secondary)]">{ln.label}</span>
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
