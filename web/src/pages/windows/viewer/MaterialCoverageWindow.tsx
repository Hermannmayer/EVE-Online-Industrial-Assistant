/**
 * 材料覆盖查看窗口（/window/material-coverage）。
 */

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { apiGet, fmtNum } from "../../../lib/api";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { RhineButton } from "../../../components/ui/RhineControls";
import { StandaloneToolWindowShell, useCopyFeedback } from "../StandaloneToolWindowShell";
import { parseIntParam } from "./helpers";

/* ============================================================================
 * 10. MaterialCoverageWindow (/window/material-coverage?hangarId=&hangarName=)
 * ========================================================================== */
interface MaterialCoverageItem {
  type_id?: number;
  name?: string;
  need?: number;
  owned?: number;
  missing?: number;
}

interface MaterialCoverageResp {
  hangar_id: number;
  hangar_name?: string;
  plans_summary?: string;
  items?: MaterialCoverageItem[];
  missing_kind?: number;
  missing_total?: number;
  coverage_pct?: number;
}

export const MaterialCoverageWindow: React.FC = () => {
  const [sp] = useSearchParams();
  const hangarId = parseIntParam(sp.get("hangarId"), 0);
  const hangarName = sp.get("hangarName") || "";
  const toolKey = `material-coverage:${hangarId}`;
  const { copyNotice, copyText } = useCopyFeedback();

  const [data, setData] = useState<MaterialCoverageResp | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    if (!hangarId) return;
    setLoading(true);
    setError("");
    try {
      const res = await apiGet<MaterialCoverageResp>(`/api/industry/hangars/${hangarId}/material-coverage`);
      setData(res);
    } catch (err) {
      setData(null);
      setError(String(err));
    } finally {
      setLoading(false);
    }
  }, [hangarId]);

  useEffect(() => {
    void load();
  }, [load]);

  const items = data?.items ?? [];
  const missingItems = useMemo(() => items.filter((it) => Number(it.missing ?? 0) > 0), [items]);
  const pct = Math.min(100, Math.max(0, Number(data?.coverage_pct ?? 100)));

  return (
    <StandaloneToolWindowShell
      toolKey={toolKey}
      title={`材料覆盖 — ${data?.hangar_name || hangarName || `#${hangarId}`}`}
      subtitle={`覆盖率 ${pct.toFixed(1)}%`}
      onRefresh={() => void load()}
      copyNotice={copyNotice}
      statusText={`缺失 ${fmtNum(data?.missing_kind ?? missingItems.length)} 种 · 总缺口 ${fmtNum(data?.missing_total)} 单位`}
      footerActions={
        <RhineButton
          size="compact"
          variant="primary"
          disabled={missingItems.length === 0}
          onClick={() => {
            const text = missingItems
              .map((it) => `${it.name || `#${it.type_id}`}* ${Math.ceil(Number(it.missing ?? 0))}`)
              .join("\n");
            void copyText(text, `缺口 Multibuy (${missingItems.length} 种)`);
          }}
        >
          复制缺口 (Multibuy)
        </RhineButton>
      }
    >
      <div className="flex-1 min-h-0 flex flex-col p-3 gap-2.5 text-[12px]">
        {loading ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)]">
            正在核算原料覆盖率...
          </div>
        ) : error ? (
          <div className="flex-1 flex items-center justify-center text-[var(--accent-red)]">{error}</div>
        ) : !data ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)]">
            暂无覆盖率数据
          </div>
        ) : (
          <>
            <div className="p-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[var(--text-secondary)] truncate">{data.plans_summary || "关联活跃计划 0 条"}</span>
                <span
                  className={`font-mono font-semibold shrink-0 ${
                    pct >= 100
                      ? "text-[var(--accent-green)]"
                      : pct >= 60
                      ? "text-[var(--accent-yellow)]"
                      : "text-[var(--accent-red)]"
                  }`}
                >
                  {pct.toFixed(1)}%
                </span>
              </div>
              <div className="h-2 bg-[var(--bg-dark)] border border-[var(--border)]/60 rounded-[1px] overflow-hidden">
                <div
                  className={`h-full ${
                    pct >= 100
                      ? "bg-[var(--accent-green)]"
                      : pct >= 60
                      ? "bg-[var(--accent-yellow)]"
                      : "bg-[var(--accent-red)]"
                  }`}
                  style={{ width: `${pct}%` }}
                />
              </div>
            </div>

            <div className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
              {items.length === 0 ? (
                <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
                  当前机库没有关联活跃生产计划所需的原料条目
                </div>
              ) : (
                <table className="w-full text-left border-collapse">
                  <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[11px] text-[var(--text-secondary)] border-b border-[var(--border)]">
                    <tr>
                      <th className="px-2.5 py-1.5">原料</th>
                      <th className="px-2.5 py-1.5 text-right w-28">需求</th>
                      <th className="px-2.5 py-1.5 text-right w-28">现有</th>
                      <th className="px-2.5 py-1.5 text-right w-28">缺口</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]/40">
                    {items.map((it, idx) => {
                      const nm = it.name || `#${it.type_id}`;
                      const missing = Number(it.missing ?? 0);
                      return (
                        <tr key={it.type_id ?? idx} className="hover:bg-[var(--row-hover-bg)]">
                          <td className="px-2.5 py-1.5 cursor-pointer" onDoubleClick={() => void copyText(nm)}>
                            <div className="flex items-center gap-2 min-w-0">
                              {it.type_id ? <ItemIcon typeId={it.type_id} size={18} /> : null}
                              <span className="truncate text-[var(--text-bright)]">{nm}</span>
                            </div>
                          </td>
                          <td
                            className="px-2.5 py-1.5 text-right font-mono cursor-pointer"
                            onDoubleClick={() => void copyText(String(it.need ?? 0))}
                          >
                            {fmtNum(it.need)}
                          </td>
                          <td
                            className="px-2.5 py-1.5 text-right font-mono text-[var(--accent-green)] cursor-pointer"
                            onDoubleClick={() => void copyText(String(it.owned ?? 0))}
                          >
                            {fmtNum(it.owned)}
                          </td>
                          <td
                            className={`px-2.5 py-1.5 text-right font-mono cursor-pointer ${
                              missing > 0 ? "text-[var(--accent-red)] font-semibold" : "text-[var(--text-secondary)]"
                            }`}
                            onDoubleClick={() => void copyText(missing > 0 ? String(missing) : "")}
                          >
                            {missing > 0 ? fmtNum(missing) : "已备足"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              )}
            </div>
          </>
        )}
      </div>
    </StandaloneToolWindowShell>
  );
};
