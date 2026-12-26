/**
 * 产出总表查看窗口（/window/summary/outputs）。
 */

import React, { useCallback, useEffect, useMemo, useState } from "react";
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
  const { copyNotice, copyText } = useCopyFeedback();
  const [items, setItems] = useState<Record<string, unknown>[]>([]);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [includeSubAndScience, setIncludeSubAndScience] = useState(false);
  const { sortKey, sortDir, toggleSort, indicator } = useTableSort<
    "name" | "qty" | "val" | "profit" | "margin" | "status"
  >("profit", "desc");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiGet<{ items?: Record<string, unknown>[] }>("/api/industry/summary/outputs");
      setItems(Array.isArray(res.items) ? res.items : []);
    } catch {
      setItems([]);
    } finally {
      setLoading(false);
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

  return (
    <StandaloneToolWindowShell
      toolKey="summary-outputs"
      title="产出总表"
      subtitle={`最终成品 ${finalItems.length} 条${hiddenCount > 0 ? ` · 另有子项/科研 ${hiddenCount} 条` : ""}`}
      onRefresh={() => void load()}
      copyNotice={copyNotice}
      statusText={`最终成品总估值 ${fmtIsk(totalValue, 2)} ISK · 总预估利润 ${fmtIsk(totalProfit, 2)} ISK${
        hiddenCount > 0 && !includeSubAndScience ? `（已排除 ${hiddenCount} 条中间子项/科研）` : ""
      }`}
      footerActions={
        <RhineButton
          size="compact"
          disabled={displayItems.length === 0}
          onClick={() => {
            const csv = toCsvText(
              ["产品", "类型", "总产出", "产出估值", "预估利润", "利润率%", "状态"],
              displayItems.map((r) => [
                r.name,
                r.isScience ? "科研" : r.subLevel > 0 ? `子项L${r.subLevel}` : "成品",
                r.qty,
                r.val,
                r.profit,
                r.margin.toFixed(1),
                r.status,
              ])
            );
            void copyText(csv, `产出总表 CSV (${displayItems.length} 行)`);
          }}
        >
          复制 CSV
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
              placeholder="搜索产品名..."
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
                包含中间子项与科研计划 ({hiddenCount})
              </label>
            )}
          </div>
        )}
        {loading ? (
          <div className="flex-1 flex items-center justify-center text-[12px] text-[var(--text-secondary)]">
            加载产出汇总中...
          </div>
        ) : items.length === 0 ? (
          <div className="flex-1 flex items-center justify-center text-[12px] text-[var(--text-secondary)]">
            暂无汇总记录
          </div>
        ) : (
          <div className="flex-1 min-h-0 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-auto">
            <table className="w-full text-[12px] border-collapse">
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[11px] text-[var(--text-secondary)] border-b border-[var(--border)] select-none">
                <tr>
                  <th className="px-2.5 py-1.5 text-left cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("name", "asc")}>
                    产品{indicator("name")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("qty")}>
                    总产出{indicator("qty")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("val")}>
                    产出估值{indicator("val")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("profit")}>
                    预估利润{indicator("profit")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("margin")}>
                    利润率{indicator("margin")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("status", "asc")}>
                    溢出 / 状态{indicator("status")}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]/40">
                {displayItems.map((r) => {
                  const { name, qty, val, profit, margin, status, tid, key, subLevel, isScience } = r;
                  return (
                    <tr key={key} className="hover:bg-[var(--row-hover-bg)]">
                      <td className="px-2.5 py-1.5 cursor-pointer" onDoubleClick={() => void copyText(name)}>
                        <div className="flex items-center gap-2 min-w-0">
                          {tid > 0 && <ItemIcon typeId={tid} size={18} />}
                          <span className="truncate text-[var(--text-bright)]">{name}</span>
                          {isScience && (
                            <span className="shrink-0 px-1 py-0.5 text-[10px] rounded-[2px] bg-[var(--accent-cyan)]/15 text-[var(--accent-cyan)]">
                              科研
                            </span>
                          )}
                          {!isScience && subLevel > 0 && (
                            <span className="shrink-0 px-1 py-0.5 text-[10px] rounded-[2px] bg-[var(--accent-orange)]/15 text-[var(--accent-orange)]">
                              子项 L{subLevel}
                            </span>
                          )}
                        </div>
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono cursor-pointer"
                        onDoubleClick={() => void copyText(String(qty))}
                      >
                        {fmtNum(qty)}
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono cursor-pointer"
                        onDoubleClick={() => void copyText(String(val))}
                      >
                        {fmtIsk(val, 2)}
                      </td>
                      <td
                        className={`px-2.5 py-1.5 text-right font-mono cursor-pointer ${
                          profit >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
                        }`}
                        onDoubleClick={() => void copyText(String(profit))}
                      >
                        {fmtIsk(profit, 2)}
                      </td>
                      <td
                        className={`px-2.5 py-1.5 text-right font-mono cursor-pointer ${
                          margin >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
                        }`}
                        onDoubleClick={() => void copyText(`${margin.toFixed(1)}%`)}
                      >
                        {margin.toFixed(1)}%
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right cursor-pointer"
                        onDoubleClick={() => void copyText(status)}
                      >
                        {status}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </StandaloneToolWindowShell>
  );
};
