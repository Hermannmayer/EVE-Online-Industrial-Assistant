/**
 * 填料总表查看窗口（/window/summary/materials）。
 */

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, fmtIsk, fmtNum } from "../../../lib/api";
import { ItemIcon, RhineIcon } from "../../../components/ui/RhineIcon";
import { RhineButton } from "../../../components/ui/RhineControls";
import { useTableVirtualizer } from "../../../components/table/useTableVirtualizer";
import { StandaloneToolWindowShell, useCopyFeedback } from "../StandaloneToolWindowShell";
import { compareSortValues, INPUT_CLS, toCsvText } from "./helpers";
import { useTableSort } from "./useTableSort";

/* ============================================================================
 * 6. MaterialsSummaryWindow (/window/summary/materials)
 * ========================================================================== */
interface MaterialSummaryRow {
  type_id: number;
  name: string;
  volume?: number;
  needed: number;
  in_stock: number;
  missing: number;
  unit_price: number;
  missing_cost: number;
}

export const MaterialsSummaryWindow: React.FC = () => {
  const { t } = useTranslation();
  const { copyNotice, copyText } = useCopyFeedback();
  const [items, setItems] = useState<MaterialSummaryRow[]>([]);
  const [loading, setLoading] = useState(false);
  const reqIdRef = React.useRef(0);
  const mountedRef = React.useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      reqIdRef.current += 1;
    };
  }, []);

  const [search, setSearch] = useState("");
  const [onlyMissing, setOnlyMissing] = useState(false);
  const { sortKey, sortDir, toggleSort, indicator } = useTableSort<
    "name" | "needed" | "in_stock" | "missing" | "unit_price" | "missing_cost"
  >("missing_cost", "desc");

  const load = useCallback(async () => {
    const reqId = ++reqIdRef.current;
    setLoading(true);
    try {
      const res = await apiGet<{ items?: MaterialSummaryRow[] }>("/api/industry/summary/materials");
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

  const gapItems = useMemo(() => items.filter((r) => Number(r.missing) > 0), [items]);
  const totalGapCost = useMemo(
    () => gapItems.reduce((s, r) => s + Number(r.missing_cost ?? 0), 0),
    [gapItems]
  );

  const displayItems = useMemo(() => {
    const kw = search.trim().toLowerCase();
    const filtered = items.filter((r) => {
      if (onlyMissing && Number(r.missing ?? 0) <= 0) return false;
      if (kw && !String(r.name ?? "").toLowerCase().includes(kw)) return false;
      return true;
    });
    return [...filtered].sort((a, b) => compareSortValues(a[sortKey], b[sortKey], sortDir));
  }, [items, search, onlyMissing, sortKey, sortDir]);
  const { scrollRef, indices, topPad, bottomPad } = useTableVirtualizer(displayItems.length, { estimateSize: 32 });

  return (
    <StandaloneToolWindowShell
      toolKey="summary-materials"
      title={t("windows.viewer.materialsSummary.title")}
      subtitle={t("windows.viewer.materialsSummary.subtitle", { count: items.length })}
      onRefresh={() => void load()}
      copyNotice={copyNotice}
      statusText={t("windows.viewer.materialsSummary.status", {
        types: gapItems.length,
        cost: fmtIsk(totalGapCost, 2),
      })}
      footerActions={
        <>
          <RhineButton
            size="compact"
            disabled={displayItems.length === 0}
            onClick={() => {
              const csv = toCsvText(
                [
                  t("windows.common.column.material"),
                  t("windows.common.column.need"),
                  t("windows.common.column.stock"),
                  t("windows.common.column.missing"),
                  t("windows.common.column.unitPrice"),
                  t("windows.common.column.missingValue"),
                ],
                displayItems.map((r) => [r.name, r.needed, r.in_stock, r.missing, r.unit_price, r.missing_cost])
              );
              void copyText(csv, t("windows.viewer.materialsSummary.csvLabel", { count: displayItems.length }));
            }}
          >
            {t("windows.common.copyCsv")}
          </RhineButton>
          <RhineButton
            size="compact"
            variant="primary"
            disabled={gapItems.length === 0}
            onClick={() => {
              const text = gapItems.map((r) => `${r.name}* ${Math.ceil(r.missing)}`).join("\n");
              void copyText(text, t("windows.viewer.materialsSummary.multibuyLabel", { count: gapItems.length }));
            }}
          >
            {t("windows.viewer.materialsSummary.copyAll", { count: gapItems.length })}
          </RhineButton>
        </>
      }
    >
      <div className="flex-1 min-h-0 flex flex-col p-3 gap-2">
        {items.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-2 shrink-0 text-[12px]">
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t("windows.viewer.materialsSummary.searchPlaceholder")}
              className={`${INPUT_CLS} w-52 max-w-full`}
            />
            <label className="inline-flex items-center gap-1.5 text-[var(--text-secondary)] cursor-pointer select-none">
              <input
                type="checkbox"
                checked={onlyMissing}
                onChange={(e) => setOnlyMissing(e.target.checked)}
                className="accent-[var(--primary)]"
              />
              {t("windows.viewer.materialsSummary.onlyMissing", { count: gapItems.length })}
            </label>
          </div>
        )}
        {loading ? (
          <div className="flex-1 flex items-center justify-center text-[12px] text-[var(--text-secondary)]">
            {t("windows.viewer.materialsSummary.loading")}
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
                    {t("windows.common.column.material")}{indicator("name")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right whitespace-nowrap cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("needed")}>
                    {t("windows.common.column.need")}{indicator("needed")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right whitespace-nowrap cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("in_stock")}>
                    {t("windows.common.column.stock")}{indicator("in_stock")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right whitespace-nowrap cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("missing")}>
                    {t("windows.common.column.missing")}{indicator("missing")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right whitespace-nowrap cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("unit_price")}>
                    {t("windows.common.column.unitPrice")}{indicator("unit_price")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right whitespace-nowrap cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("missing_cost")}>
                    {t("windows.common.column.missingValue")}{indicator("missing_cost")}
                  </th>
                  <th className="px-2.5 py-1.5 text-center whitespace-nowrap w-16">{t("windows.common.column.action")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]/40">
                {topPad > 0 && (
                  <tr aria-hidden="true">
                    <td colSpan={7} style={{ height: topPad, padding: 0, border: 0 }} />
                  </tr>
                )}
                {indices.map((idx) => {
                  const r = displayItems[idx];
                  const gap = Number(r.missing ?? 0);
                  return (
                    <tr key={r.type_id} className="hover:bg-[var(--row-hover-bg)]">
                      <td className="px-2.5 py-1.5 cursor-pointer" onDoubleClick={() => void copyText(r.name)}>
                        <div className="flex items-center gap-2 min-w-0">
                          <ItemIcon typeId={r.type_id} size={18} />
                          <span className="truncate text-[var(--text-bright)]">{r.name}</span>
                        </div>
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono whitespace-nowrap cursor-pointer"
                        onDoubleClick={() => void copyText(String(r.needed))}
                      >
                        {fmtNum(r.needed)}
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono whitespace-nowrap cursor-pointer"
                        onDoubleClick={() => void copyText(String(r.in_stock))}
                      >
                        {fmtNum(r.in_stock)}
                      </td>
                      <td
                        className={`px-2.5 py-1.5 text-right font-mono whitespace-nowrap cursor-pointer ${
                          gap > 0 ? "text-[var(--accent-red)] font-semibold" : "text-[var(--accent-green)]"
                        }`}
                        onDoubleClick={() => void copyText(String(gap))}
                      >
                        {fmtNum(gap)}
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono whitespace-nowrap cursor-pointer"
                        onDoubleClick={() => void copyText(String(r.unit_price))}
                      >
                        {fmtIsk(r.unit_price, 2)}
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono whitespace-nowrap cursor-pointer"
                        onDoubleClick={() => void copyText(String(r.missing_cost))}
                      >
                        {fmtIsk(r.missing_cost, 2)}
                      </td>
                      <td className="px-2 py-1 text-center">
                        <button
                          type="button"
                          onClick={() =>
                            void copyText(
                              `${r.name}\t${Math.ceil(gap)}`,
                              t("windows.viewer.materialsSummary.copyItemLabel", { name: r.name })
                            )
                          }
                          className="inline-flex items-center gap-1 px-1.5 py-0.5 text-[11px] rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] hover:border-[var(--primary)]/60 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
                        >
                          <RhineIcon name="copy" size={11} />
                          <span>{t("windows.common.copy")}</span>
                        </button>
                      </td>
                    </tr>
                  );
                })}
                {bottomPad > 0 && (
                  <tr aria-hidden="true">
                    <td colSpan={7} style={{ height: bottomPad, padding: 0, border: 0 }} />
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </StandaloneToolWindowShell>
  );
};
