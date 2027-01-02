/**
 * 制造材料查看窗口（/window/plan-materials）。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { Trans, useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { apiGet, fmtIsk, fmtNum } from "../../../lib/api";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { RhineButton } from "../../../components/ui/RhineControls";
import { StandaloneToolWindowShell, useCopyFeedback } from "../StandaloneToolWindowShell";
import { compareSortValues, parseIntParam, toCsvText } from "./helpers";
import { PlanQuickSwitcher } from "./PlanQuickSwitcher";
import { useTableSort } from "./useTableSort";

/* ============================================================================
 * 1. PlanMaterialsWindow (/window/plan-materials?typeId=&runs=&me=&name=)
 * ========================================================================== */
interface PlanMatItem {
  type_id: number;
  name: string;
  required: number;
  stock: number;
  missing: number;
  unit_price: number;
}

export const PlanMaterialsWindow: React.FC = () => {
  const { t } = useTranslation();
  const [sp, setSearchParams] = useSearchParams();
  const typeId = parseIntParam(sp.get("typeId"), 0);
  const runs = Math.max(1, parseIntParam(sp.get("runs"), 1));
  const me = Math.min(10, Math.max(0, parseIntParam(sp.get("me"), 0)));
  const itemName = sp.get("name") || (typeId ? `#${typeId}` : t("windows.viewer.planMaterials.unknownItem"));
  const toolKey = `plan-materials:${typeId}:${runs}:${me}`;
  const { copyNotice, copyText } = useCopyFeedback();

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [items, setItems] = useState<PlanMatItem[]>([]);
  const reqIdRef = useRef(0);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      reqIdRef.current += 1;
    };
  }, []);

  const { sortKey, sortDir, toggleSort, indicator } = useTableSort<
    "name" | "required" | "stock" | "missing" | "unit_price"
  >("missing", "desc");

  const load = useCallback(async () => {
    if (!typeId) {
      setItems([]);
      return;
    }
    const reqId = ++reqIdRef.current;
    setLoading(true);
    setError("");
    try {
      const [itemRes, invRes] = await Promise.all([
        apiGet<{
          bom_materials?: {
            type_id: number;
            name?: string;
            zh_name?: string;
            quantity?: number;
            qty?: number;
            sell_price?: number;
            jita_sell?: number;
          }[];
        }>(`/api/query/item/${typeId}`),
        apiGet<{ items?: { type_id: number; quantity: number }[] }>("/api/inventory/items?limit=2000").catch(
          () => ({ items: [] })
        ),
      ]);
      if (!mountedRef.current || reqId !== reqIdRef.current) return;
      const stockMap = new Map<number, number>();
      for (const it of invRes.items ?? []) {
        stockMap.set(it.type_id, (stockMap.get(it.type_id) ?? 0) + Number(it.quantity ?? 0));
      }
      const meFactor = 1 - me / 100;
      const list: PlanMatItem[] = (itemRes.bom_materials ?? []).map((m) => {
        const base = Math.max(1, Number(m.quantity ?? m.qty ?? 1));
        const req = Math.max(runs, Math.ceil(base * runs * meFactor));
        const stk = stockMap.get(m.type_id) ?? 0;
        return {
          type_id: m.type_id,
          name: m.zh_name || m.name || `#${m.type_id}`,
          required: req,
          stock: stk,
          missing: Math.max(0, req - stk),
          unit_price: Number(m.sell_price ?? m.jita_sell ?? 0),
        };
      });
      setItems(list);
    } catch (err) {
      if (!mountedRef.current || reqId !== reqIdRef.current) return;
      setError(t("windows.viewer.planMaterials.error", { error: String(err) }));
      setItems([]);
    } finally {
      if (mountedRef.current && reqId === reqIdRef.current) setLoading(false);
    }
  }, [typeId, runs, me, t]);

  useEffect(() => {
    void load();
  }, [load]);

  const missingItems = useMemo(() => items.filter((x) => x.missing > 0), [items]);
  const missingCost = useMemo(
    () => missingItems.reduce((s, x) => s + x.missing * x.unit_price, 0),
    [missingItems]
  );

  const sortedItems = useMemo(
    () => [...items].sort((a, b) => compareSortValues(a[sortKey], b[sortKey], sortDir)),
    [items, sortKey, sortDir]
  );
  const scrollRef = useRef<HTMLDivElement>(null);
  const rowVirtualizer = useVirtualizer({
    count: sortedItems.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => 30,
    overscan: 10,
    initialRect: { width: 1000, height: 600 },
  });
  const virtualItems = rowVirtualizer.getVirtualItems();
  const useFallback = sortedItems.length > 0 && virtualItems.length === 0;
  const renderedIndices = useFallback
    ? sortedItems.slice(0, 50).map((_, idx) => idx)
    : virtualItems.map((vRow) => vRow.index);
  const padTop = !useFallback && virtualItems.length > 0 ? virtualItems[0]!.start : 0;
  const padBottom =
    !useFallback && virtualItems.length > 0
      ? Math.max(0, rowVirtualizer.getTotalSize() - virtualItems[virtualItems.length - 1]!.end)
      : 0;

  return (
    <StandaloneToolWindowShell
      toolKey={toolKey}
      title={t("windows.viewer.planMaterials.title")}
      subtitle={t("windows.viewer.planMaterials.subtitle", { itemName, runs, me })}
      headerActions={
        <PlanQuickSwitcher
          value=""
          mode="product"
          onSelect={(p) =>
            setSearchParams(
              {
                typeId: String(p.product_type_id ?? 0),
                runs: String(p.runs ?? 1),
                me: String(p.me_level ?? 0),
                name: p.product_name || "",
              },
              { replace: true }
            )
          }
        />
      }
      onRefresh={() => void load()}
      copyNotice={copyNotice}
      statusText={t("windows.viewer.planMaterials.status", {
        total: items.length,
        short: missingItems.length,
        cost: fmtIsk(missingCost, 2),
      })}
      footerActions={
        <>
          <RhineButton
            size="compact"
            disabled={sortedItems.length === 0}
            onClick={() => {
              const csv = toCsvText(
                [
                  t("windows.common.column.materialName"),
                  t("windows.common.column.needQty"),
                  t("windows.common.column.hangarStock"),
                  t("windows.common.column.missingQty"),
                  t("windows.common.column.unitPrice"),
                ],
                sortedItems.map((m) => [m.name, m.required, m.stock, m.missing, m.unit_price])
              );
              void copyText(csv, t("windows.viewer.planMaterials.csvLabel", { count: sortedItems.length }));
            }}
          >
            {t("windows.common.copyCsv")}
          </RhineButton>
          <RhineButton
            size="compact"
            variant="primary"
            disabled={missingItems.length === 0}
            onClick={() => {
              const txt = missingItems.map((m) => `${m.name}\t${m.missing}`).join("\n");
              void copyText(txt, t("windows.viewer.planMaterials.missingListLabel", { count: missingItems.length }));
            }}
          >
            {t("windows.viewer.planMaterials.copyMissing")}
          </RhineButton>
        </>
      }
    >
      <div className="flex-1 min-h-0 flex flex-col p-3 gap-2 text-[12px]">
        <div className="flex items-center justify-between px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
          <span className="text-[var(--text-secondary)]">
            <Trans
              i18nKey="windows.viewer.planMaterials.summary"
              values={{ total: items.length, short: missingItems.length }}
              components={{ bold: <b className="text-[var(--accent-red)]" /> }}
            />
          </span>
          <span className="font-mono text-[var(--primary)]">
            {t("windows.viewer.planMaterials.restockEstimate", { cost: fmtIsk(missingCost, 2) })}
          </span>
        </div>

        {error && (
          <div className="px-2.5 py-1.5 text-[var(--accent-red)] bg-[var(--accent-red)]/10 border border-[var(--accent-red)]/40 rounded-[2px]">
            {error}
          </div>
        )}

        <div ref={scrollRef} className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
          {loading ? (
            <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
              {t("windows.viewer.planMaterials.loading")}
            </div>
          ) : items.length === 0 ? (
            <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
              {t("windows.viewer.planMaterials.empty")}
            </div>
          ) : (
            <table className="w-full text-left border-collapse">
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[11px] text-[var(--text-secondary)] border-b border-[var(--border)] select-none">
                <tr>
                  <th className="px-2.5 py-1.5 cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("name", "asc")}>
                    {t("windows.common.column.materialName")}{indicator("name")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right w-28 cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("required")}>
                    {t("windows.common.column.needQty")}{indicator("required")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right w-28 cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("stock")}>
                    {t("windows.common.column.hangarStock")}{indicator("stock")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right w-28 cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("missing")}>
                    {t("windows.common.column.missingQty")}{indicator("missing")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right w-28 cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("unit_price")}>
                    {t("windows.common.column.unitPrice")}{indicator("unit_price")}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]/40">
                {padTop > 0 && <tr><td colSpan={5} style={{ height: padTop, padding: 0, border: 0 }} /></tr>}
                {renderedIndices.map((idx) => {
                  const m = sortedItems[idx]!;
                  return (
                  <tr key={m.type_id} className="hover:bg-[var(--row-hover-bg)]">
                    <td
                      className="px-2.5 py-1.5 text-[var(--text-bright)] cursor-pointer"
                      onDoubleClick={() => void copyText(m.name)}
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <ItemIcon typeId={m.type_id} size={18} />
                        <span className="truncate">{m.name}</span>
                      </div>
                    </td>
                    <td
                      className="px-2.5 py-1.5 text-right font-mono cursor-pointer"
                      onDoubleClick={() => void copyText(String(m.required))}
                    >
                      {fmtNum(m.required)}
                    </td>
                    <td
                      className="px-2.5 py-1.5 text-right font-mono text-[var(--accent-green)] cursor-pointer"
                      onDoubleClick={() => void copyText(String(m.stock))}
                    >
                      {fmtNum(m.stock)}
                    </td>
                    <td
                      className={`px-2.5 py-1.5 text-right font-mono cursor-pointer ${
                        m.missing > 0 ? "text-[var(--accent-red)] font-semibold" : "text-[var(--text-secondary)]"
                      }`}
                      onDoubleClick={() => void copyText(m.missing > 0 ? String(m.missing) : "")}
                    >
                      {m.missing > 0 ? fmtNum(m.missing) : t("windows.common.covered")}
                    </td>
                    <td
                      className="px-2.5 py-1.5 text-right font-mono text-[var(--text-secondary)] cursor-pointer"
                      onDoubleClick={() => void copyText(String(m.unit_price))}
                    >
                      {m.unit_price > 0 ? fmtIsk(m.unit_price, 2) : "—"}
                    </td>
                  </tr>
                  );
                })}
                {padBottom > 0 && <tr><td colSpan={5} style={{ height: padBottom, padding: 0, border: 0 }} /></tr>}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </StandaloneToolWindowShell>
  );
};
