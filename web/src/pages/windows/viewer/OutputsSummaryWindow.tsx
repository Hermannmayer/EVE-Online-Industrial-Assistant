/**
 * 产出总表查看窗口（/window/summary/outputs）。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { useTranslation } from "react-i18next";
import { apiGet, fmtIsk, fmtNum } from "../../../lib/api";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { RhineButton } from "../../../components/ui/RhineControls";
import { StandaloneToolWindowShell, useCopyFeedback } from "../StandaloneToolWindowShell";
import { compareSortValues, INPUT_CLS, toCsvText } from "./helpers";
import { useTableSort } from "./useTableSort";

/* ============================================================================
 * 7. OutputsSummaryWindow (/window/summary/outputs)
 * ========================================================================== */
export const OutputsSummaryWindow: React.FC = () => {
  const { t } = useTranslation();
  const { copyNotice, copyText } = useCopyFeedback();
  const [items, setItems] = useState<Record<string, unknown>[]>([]);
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
  const [includeSubAndScience, setIncludeSubAndScience] = useState(false);
  const { sortKey, sortDir, toggleSort, indicator } = useTableSort<
    "name" | "qty" | "val" | "profit" | "margin" | "status"
  >("profit", "desc");

  const load = useCallback(async () => {
    const reqId = ++reqIdRef.current;
    setLoading(true);
    try {
      const res = await apiGet<{ items?: Record<string, unknown>[] }>("/api/industry/summary/outputs");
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

  const normalized = useMemo(
    () =>
      items.map((r, i) => {
        const activity = String(r.activity ?? "manufacturing");
        const isScience =
          Boolean(r.is_science) ||
          ["copying", "invention", "research_material", "research_time"].includes(activity);
        return {
          key: i,
          tid: Number(r.product_type_id ?? r.type_id ?? 0),
          name: String(r.plan_name ?? r.product_name ?? r.name ?? "—"),
          qty: Number(r.total_qty ?? r.total_output ?? r.output_qty ?? 0),
          val: Number(r.plan_value ?? r.material_cost ?? 0),
          profit: Number(r.profit ?? 0),
          margin: Number(r.margin_pct ?? r.margin ?? 0),
          status: String(r.overflow_text || r.status || "—"),
          subLevel: Number(r.sub_level ?? 0),
          activity,
          isScience,
        };
      }),
    [items]
  );

  const finalItems = useMemo(
    () => normalized.filter((r) => r.subLevel === 0 && !r.isScience),
    [normalized]
  );
  const hiddenCount = normalized.length - finalItems.length;

  const displayItems = useMemo(() => {
    const base = includeSubAndScience ? normalized : finalItems;
    const kw = search.trim().toLowerCase();
    const filtered = kw ? base.filter((r) => r.name.toLowerCase().includes(kw)) : base;
    return [...filtered].sort((a, b) => compareSortValues(a[sortKey], b[sortKey], sortDir));
  }, [includeSubAndScience, normalized, finalItems, search, sortKey, sortDir]);

  const totalValue = useMemo(() => finalItems.reduce((s, r) => s + r.val, 0), [finalItems]);
  const totalProfit = useMemo(() => finalItems.reduce((s, r) => s + r.profit, 0), [finalItems]);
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
      toolKey="summary-outputs"
      title={t("windows.viewer.outputsSummary.title")}
      subtitle={
        t("windows.viewer.outputsSummary.subtitleFinal", { count: finalItems.length }) +
        (hiddenCount > 0 ? t("windows.viewer.outputsSummary.subtitleExtra", { count: hiddenCount }) : "")
      }
      onRefresh={() => void load()}
      copyNotice={copyNotice}
      statusText={
        t("windows.viewer.outputsSummary.statusBase", {
          value: fmtIsk(totalValue, 2),
          profit: fmtIsk(totalProfit, 2),
        }) +
        (hiddenCount > 0 && !includeSubAndScience
          ? t("windows.viewer.outputsSummary.statusExcluded", { count: hiddenCount })
          : "")
      }
      footerActions={
        <RhineButton
          size="compact"
          disabled={displayItems.length === 0}
          onClick={() => {
            const csv = toCsvText(
              [
                t("windows.common.column.product"),
                t("windows.common.column.type"),
                t("windows.common.column.totalOutput"),
                t("windows.common.column.outputValue"),
                t("windows.common.column.estProfit"),
                t("windows.common.column.marginPct"),
                t("windows.common.column.status"),
              ],
              displayItems.map((r) => [
                r.name,
                r.isScience
                  ? t("windows.viewer.outputsSummary.research")
                  : r.subLevel > 0
                  ? t("windows.viewer.outputsSummary.csvSubItem", { level: r.subLevel })
                  : t("windows.viewer.outputsSummary.csvFinished"),
                r.qty,
                r.val,
                r.profit,
                r.margin.toFixed(1),
                r.status,
              ])
            );
            void copyText(csv, t("windows.viewer.outputsSummary.csvLabel", { count: displayItems.length }));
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
              placeholder={t("windows.viewer.outputsSummary.searchPlaceholder")}
              className={`${INPUT_CLS} w-52`}
            />
            {hiddenCount > 0 && (
              <label className="inline-flex items-center gap-1.5 text-[var(--text-secondary)] cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={includeSubAndScience}
                  onChange={(e) => setIncludeSubAndScience(e.target.checked)}
                  className="accent-[var(--primary)]"
                />
                {t("windows.viewer.outputsSummary.includeHidden", { count: hiddenCount })}
              </label>
            )}
          </div>
        )}
        {loading ? (
          <div className="flex-1 flex items-center justify-center text-[12px] text-[var(--text-secondary)]">
            {t("windows.viewer.outputsSummary.loading")}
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
                    {t("windows.common.column.product")}{indicator("name")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right whitespace-nowrap cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("qty")}>
                    {t("windows.common.column.totalOutput")}{indicator("qty")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right whitespace-nowrap cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("val")}>
                    {t("windows.common.column.outputValue")}{indicator("val")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right whitespace-nowrap cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("profit")}>
                    {t("windows.common.column.estProfit")}{indicator("profit")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right whitespace-nowrap cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("margin")}>
                    {t("windows.common.column.margin")}{indicator("margin")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right whitespace-nowrap cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("status", "asc")}>
                    {t("windows.common.column.overflowStatus")}{indicator("status")}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]/40">
                {padTop > 0 && <tr><td colSpan={6} style={{ height: padTop, padding: 0, border: 0 }} /></tr>}
                {renderedIndices.map((idx) => {
                  const r = displayItems[idx]!;
                  const { name, qty, val, profit, margin, status, tid, key, subLevel, isScience } = r;
                  return (
                    <tr key={key} className="hover:bg-[var(--row-hover-bg)]">
                      <td className="px-2.5 py-1.5 cursor-pointer" onDoubleClick={() => void copyText(name)}>
                        <div className="flex items-center gap-2 min-w-0">
                          {tid > 0 && <ItemIcon typeId={tid} size={18} />}
                          <span className="truncate text-[var(--text-bright)]">{name}</span>
                          {isScience && (
                            <span className="shrink-0 px-1 py-0.5 text-[10px] rounded-[2px] bg-[var(--accent-cyan)]/15 text-[var(--accent-cyan)]">
                              {t("windows.viewer.outputsSummary.research")}
                            </span>
                          )}
                          {!isScience && subLevel > 0 && (
                            <span className="shrink-0 px-1 py-0.5 text-[10px] rounded-[2px] bg-[var(--accent-orange)]/15 text-[var(--accent-orange)]">
                              {t("windows.viewer.outputsSummary.subItemBadge", { level: subLevel })}
                            </span>
                          )}
                        </div>
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono whitespace-nowrap cursor-pointer"
                        onDoubleClick={() => void copyText(String(qty))}
                      >
                        {fmtNum(qty)}
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono whitespace-nowrap cursor-pointer"
                        onDoubleClick={() => void copyText(String(val))}
                      >
                        {fmtIsk(val, 2)}
                      </td>
                      <td
                        className={`px-2.5 py-1.5 text-right font-mono whitespace-nowrap cursor-pointer ${
                          profit >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
                        }`}
                        onDoubleClick={() => void copyText(String(profit))}
                      >
                        {fmtIsk(profit, 2)}
                      </td>
                      <td
                        className={`px-2.5 py-1.5 text-right font-mono whitespace-nowrap cursor-pointer ${
                          margin >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
                        }`}
                        onDoubleClick={() => void copyText(`${margin.toFixed(1)}%`)}
                      >
                        {margin.toFixed(1)}%
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right whitespace-nowrap cursor-pointer"
                        onDoubleClick={() => void copyText(status)}
                      >
                        {status}
                      </td>
                    </tr>
                  );
                })}
                {padBottom > 0 && <tr><td colSpan={6} style={{ height: padBottom, padding: 0, border: 0 }} /></tr>}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </StandaloneToolWindowShell>
  );
};
