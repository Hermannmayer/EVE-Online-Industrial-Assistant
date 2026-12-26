/**
 * 所需蓝图清单查看窗口（/window/summary/blueprints）。
 */

import React, { useCallback, useEffect, useMemo, useState } from "react";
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
  const { copyNotice, copyText } = useCopyFeedback();
  const [items, setItems] = useState<BlueprintSummaryRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [onlyShort, setOnlyShort] = useState(false);
  const { sortKey, sortDir, toggleSort, indicator } = useTableSort<
    "name" | "needed_runs" | "total_runs" | "available_runs" | "best_me" | "status_rank" | "source"
  >("status_rank", "desc");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiGet<{ items?: BlueprintSummaryRow[] }>("/api/industry/summary/blueprints");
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

  return (
    <StandaloneToolWindowShell
      toolKey="summary-blueprints"
      title="所需蓝图清单"
      subtitle={`共 ${items.length} 张`}
      onRefresh={() => void load()}
      copyNotice={copyNotice}
      statusText={`足够 ${counts.ok} · 不足 ${counts.short} · 缺少 ${counts.missing}`}
      footerActions={
        <RhineButton
          size="compact"
          disabled={displayItems.length === 0}
          onClick={() => {
            const csv = toCsvText(
              ["蓝图", "需求流程", "BPO", "BPC", "可用流程", "最高ME", "最高TE", "状态", "来源"],
              displayItems.map((r) => [
                formatBlueprintGameName(r.name),
                r.needed_runs,
                r.bpo_count,
                r.bpc_count,
                r.available_runs_text,
                r.best_me,
                r.best_te,
                r.enough ? "足够" : r.absent ? "缺少" : "不足",
                r.source || "",
              ])
            );
            void copyText(csv, `蓝图清单 CSV (${displayItems.length} 行)`);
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
              placeholder="搜索蓝图名..."
              className={`${INPUT_CLS} w-52`}
            />
            <label className="inline-flex items-center gap-1.5 text-[var(--text-secondary)] cursor-pointer select-none">
              <input
                type="checkbox"
                checked={onlyShort}
                onChange={(e) => setOnlyShort(e.target.checked)}
                className="accent-[var(--primary)]"
              />
              仅看不足 / 缺少 ({counts.short + counts.missing})
            </label>
          </div>
        )}
        {loading ? (
          <div className="flex-1 flex items-center justify-center text-[12px] text-[var(--text-secondary)]">
            加载所需蓝图清单...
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
                    蓝图{indicator("name")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("needed_runs")}>
                    需求流程{indicator("needed_runs")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("total_runs")}>
                    BPO / BPC{indicator("total_runs")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("available_runs")}>
                    可用流程{indicator("available_runs")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("best_me")}>
                    最高 ME/TE{indicator("best_me")}
                  </th>
                  <th className="px-2.5 py-1.5 text-center w-20 cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("status_rank")}>
                    状态{indicator("status_rank")}
                  </th>
                  <th className="px-2.5 py-1.5 text-left cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("source", "asc")}>
                    来源{indicator("source")}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]/40">
                {displayItems.map((r) => {
                  const enough = r.enough;
                  const absent = r.absent;
                  const statusLabel = enough ? "足够" : absent ? "缺少" : "不足";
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
                        className="px-2.5 py-1.5 text-right font-mono cursor-pointer"
                        onDoubleClick={() => void copyText(String(r.needed_runs))}
                      >
                        {fmtNum(r.needed_runs)}
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono cursor-pointer"
                        onDoubleClick={() => void copyText(`${r.bpo_count}/${r.bpc_count}`)}
                      >
                        {fmtNum(r.bpo_count)} / {fmtNum(r.bpc_count)}
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono cursor-pointer"
                        onDoubleClick={() => void copyText(r.available_runs_text)}
                      >
                        {r.available_runs_text}
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono text-[var(--text-secondary)]">
                        {r.best_me} / {r.best_te}
                      </td>
                      <td className={`px-2.5 py-1.5 text-center ${statusCls}`}>{statusLabel}</td>
                      <td
                        className="px-2.5 py-1.5 text-[var(--text-secondary)] truncate max-w-[160px] cursor-pointer"
                        onDoubleClick={() => void copyText(r.source || "")}
                      >
                        {r.source || "—"}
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
