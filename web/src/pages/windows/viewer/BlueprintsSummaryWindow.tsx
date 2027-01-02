/**
 * 所需蓝图清单查看窗口（/window/summary/blueprints）。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { useTranslation } from "react-i18next";
import { apiGet, fmtNum } from "../../../lib/api";
import { formatBlueprintGameName } from "../../../lib/desktop";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { RhineButton } from "../../../components/ui/RhineControls";
import { StandaloneToolWindowShell, useCopyFeedback } from "../StandaloneToolWindowShell";
import { compareSortValues, INPUT_CLS, toCsvText } from "./helpers";
import { useTableSort } from "./useTableSort";

/* ============================================================================
 * 8. BlueprintsSummaryWindow (/window/summary/blueprints)
 * ========================================================================== */
interface BlueprintSummaryRow {
  blueprint_type_id: number;
  name: string;
  needed_runs: number;
  source?: string;
  bpo_count: number;
  bpc_count: number;
  total_runs: number;
  is_bpo: boolean;
  best_me: number;
  best_te: number;
  available_runs: number | null;
  available_runs_text: string;
}

export const BlueprintsSummaryWindow: React.FC = () => {
  const { t } = useTranslation();
  const { copyNotice, copyText } = useCopyFeedback();
  const [items, setItems] = useState<BlueprintSummaryRow[]>([]);
  const [loading, setLoading] = useState(false);
  const reqIdRef = useRef(0);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      reqIdRef.current += 1;
    };
  }, []);

  const [search, setSearch] = useState("");
  const [onlyShort, setOnlyShort] = useState(false);
  const { sortKey, sortDir, toggleSort, indicator } = useTableSort<
    "name" | "needed_runs" | "total_runs" | "available_runs" | "best_me" | "status_rank" | "source"
  >("status_rank", "desc");

  const load = useCallback(async () => {
    const reqId = ++reqIdRef.current;
    setLoading(true);
    try {
      const res = await apiGet<{ items?: BlueprintSummaryRow[] }>("/api/industry/summary/blueprints");
      if (!mountedRef.current || reqId !== reqIdRef.current) return;
      setItems(Array.isArray(res.items) ? res.items : []);
    } catch {
      if (!mountedRef.current || reqId !== reqIdRef.current) return;
      setItems([]);
    } finally {
      if (mountedRef.current && reqId === reqIdRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const counts = useMemo(() => {
    let ok = 0;
    let short = 0;
    let missing = 0;
    for (const r of items) {
      if (r.is_bpo || (r.available_runs != null && r.available_runs >= r.needed_runs)) ok += 1;
      else if (r.bpc_count + r.bpo_count === 0 || (r.available_runs ?? 0) <= 0) missing += 1;
      else short += 1;
    }
    return { ok, short, missing };
  }, [items]);

  const displayItems = useMemo(() => {
    const kw = search.trim().toLowerCase();
    const withRank = items
      .map((r) => {
        const enough = r.is_bpo || (r.available_runs != null && r.available_runs >= r.needed_runs);
        const absent = r.bpo_count + r.bpc_count === 0 || (!r.is_bpo && (r.available_runs ?? 0) <= 0);
        const statusRank = enough ? 0 : absent ? 2 : 1;
        return { ...r, enough, absent, statusRank };
      })
      .filter((r) => {
        if (onlyShort && r.enough) return false;
        if (kw && !String(r.name ?? "").toLowerCase().includes(kw)) return false;
        return true;
      });
    return withRank.sort((a, b) => {
      if (sortKey === "status_rank") {
        const cmp = compareSortValues(a.statusRank, b.statusRank, sortDir);
        return cmp !== 0 ? cmp : compareSortValues(a.needed_runs, b.needed_runs, "desc");
      }
      if (sortKey === "available_runs") {
        return compareSortValues(
          a.is_bpo ? Number.POSITIVE_INFINITY : a.available_runs,
          b.is_bpo ? Number.POSITIVE_INFINITY : b.available_runs,
          sortDir
        );
      }
      return compareSortValues(a[sortKey], b[sortKey], sortDir);
    });
  }, [items, search, onlyShort, sortKey, sortDir]);
  const scrollRef = useRef<HTMLDivElement>(null);
  const rowVirtualizer = useVirtualizer({
    count: displayItems.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => 30,
    overscan: 10,
    initialRect: { width: 1000, height: 600 },
  });
  const virtualItems = rowVirtualizer.getVirtualItems();
  const useFallback = displayItems.length > 0 && virtualItems.length === 0;
  const renderedIndices = useFallback
    ? displayItems.slice(0, 50).map((_, idx) => idx)
    : virtualItems.map((vRow) => vRow.index);
  const padTop = !useFallback && virtualItems.length > 0 ? virtualItems[0]!.start : 0;
  const padBottom =
    !useFallback && virtualItems.length > 0
      ? Math.max(0, rowVirtualizer.getTotalSize() - virtualItems[virtualItems.length - 1]!.end)
      : 0;

  return (
    <StandaloneToolWindowShell
      toolKey="summary-blueprints"
      title={t("windows.viewer.blueprintsSummary.title")}
      subtitle={t("windows.viewer.blueprintsSummary.subtitle", { count: items.length })}
      onRefresh={() => void load()}
      copyNotice={copyNotice}
      statusText={t("windows.viewer.blueprintsSummary.status", {
        ok: counts.ok,
        short: counts.short,
        missing: counts.missing,
      })}
      footerActions={
        <RhineButton
          size="compact"
          disabled={displayItems.length === 0}
          onClick={() => {
            const csv = toCsvText(
              [
                t("windows.common.column.blueprint"),
                t("windows.common.column.neededRuns"),
                t("windows.common.column.bpo"),
                t("windows.common.column.bpc"),
                t("windows.common.column.availableRuns"),
                t("windows.common.column.bestMe"),
                t("windows.common.column.bestTe"),
                t("windows.common.column.status"),
                t("windows.common.column.source"),
              ],
              displayItems.map((r) => [
                formatBlueprintGameName(r.name),
                r.needed_runs,
                r.bpo_count,
                r.bpc_count,
                r.available_runs_text,
                r.best_me,
                r.best_te,
                r.enough
                  ? t("windows.common.statusEnough")
                  : r.absent
                  ? t("windows.common.statusMissing")
                  : t("windows.common.statusShort"),
                r.source || "",
              ])
            );
            void copyText(csv, t("windows.viewer.blueprintsSummary.csvLabel", { count: displayItems.length }));
          }}
        >
          {t("windows.common.copyCsv")}
        </RhineButton>
      }
    >
      <div className="flex-1 min-h-0 flex flex-col p-3 gap-2">
        {items.length > 0 && (
          <div className="flex items-center justify-between gap-2 shrink-0 text-[12px]">
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t("windows.viewer.blueprintsSummary.searchPlaceholder")}
              className={`${INPUT_CLS} w-52`}
            />
            <label className="inline-flex items-center gap-1.5 text-[var(--text-secondary)] cursor-pointer select-none">
              <input
                type="checkbox"
                checked={onlyShort}
                onChange={(e) => setOnlyShort(e.target.checked)}
                className="accent-[var(--primary)]"
              />
              {t("windows.viewer.blueprintsSummary.onlyShort", { count: counts.short + counts.missing })}
            </label>
          </div>
        )}
        {loading ? (
          <div className="flex-1 flex items-center justify-center text-[12px] text-[var(--text-secondary)]">
            {t("windows.viewer.blueprintsSummary.loading")}
          </div>
        ) : items.length === 0 ? (
          <div className="flex-1 flex items-center justify-center text-[12px] text-[var(--text-secondary)]">
            {t("windows.common.emptySummary")}
          </div>
        ) : (
          <div ref={scrollRef} className="flex-1 min-h-0 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-auto">
            <table className="w-full text-[12px] border-collapse">
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[11px] text-[var(--text-secondary)] border-b border-[var(--border)] select-none">
                <tr>
                  <th className="px-2.5 py-1.5 text-left whitespace-nowrap cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("name", "asc")}>
                    {t("windows.common.column.blueprint")}{indicator("name")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right whitespace-nowrap cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("needed_runs")}>
                    {t("windows.common.column.neededRuns")}{indicator("needed_runs")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right whitespace-nowrap cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("total_runs")}>
                    BPO / BPC{indicator("total_runs")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right whitespace-nowrap cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("available_runs")}>
                    {t("windows.common.column.availableRuns")}{indicator("available_runs")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right whitespace-nowrap cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("best_me")}>
                    {t("windows.common.column.bestMeTe")}{indicator("best_me")}
                  </th>
                  <th className="px-2.5 py-1.5 text-center whitespace-nowrap w-20 cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("status_rank")}>
                    {t("windows.common.column.status")}{indicator("status_rank")}
                  </th>
                  <th className="px-2.5 py-1.5 text-left whitespace-nowrap cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("source", "asc")}>
                    {t("windows.common.column.source")}{indicator("source")}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]/40">
                {padTop > 0 && <tr><td colSpan={7} style={{ height: padTop, padding: 0, border: 0 }} /></tr>}
                {renderedIndices.map((idx) => {
                  const r = displayItems[idx]!;
                  const enough = r.enough;
                  const absent = r.absent;
                  const statusLabel = enough
                    ? t("windows.common.statusEnough")
                    : absent
                    ? t("windows.common.statusMissing")
                    : t("windows.common.statusShort");
                  const statusCls = enough
                    ? "text-[var(--accent-green)]"
                    : absent
                    ? "text-[var(--accent-red)] font-semibold"
                    : "text-[var(--accent-yellow)] font-semibold";
                  return (
                    <tr key={r.blueprint_type_id} className="hover:bg-[var(--row-hover-bg)]">
                      <td className="px-2.5 py-1.5 cursor-pointer" onDoubleClick={() => void copyText(r.name)}>
                        <div className="flex items-center gap-2 min-w-0">
                          <ItemIcon typeId={r.blueprint_type_id} size={18} />
                          <span className="truncate text-[var(--text-bright)]">{formatBlueprintGameName(r.name)}</span>
                        </div>
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono whitespace-nowrap cursor-pointer"
                        onDoubleClick={() => void copyText(String(r.needed_runs))}
                      >
                        {fmtNum(r.needed_runs)}
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono whitespace-nowrap cursor-pointer"
                        onDoubleClick={() => void copyText(`${r.bpo_count}/${r.bpc_count}`)}
                      >
                        {fmtNum(r.bpo_count)} / {fmtNum(r.bpc_count)}
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono whitespace-nowrap cursor-pointer"
                        onDoubleClick={() => void copyText(r.available_runs_text)}
                      >
                        {r.available_runs_text}
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono whitespace-nowrap text-[var(--text-secondary)]">
                        {r.best_me} / {r.best_te}
                      </td>
                      <td className={`px-2.5 py-1.5 text-center whitespace-nowrap ${statusCls}`}>{statusLabel}</td>
                      <td
                        className="px-2.5 py-1.5 text-[var(--text-secondary)] truncate max-w-[160px] cursor-pointer"
                        onDoubleClick={() => void copyText(r.source || "")}
                      >
                        {r.source || "—"}
                      </td>
                    </tr>
                  );
                })}
                {padBottom > 0 && <tr><td colSpan={7} style={{ height: padBottom, padding: 0, border: 0 }} /></tr>}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </StandaloneToolWindowShell>
  );
};
