/** 工业汇总表弹窗（SummaryTableDialog）。 */

import React, { useEffect, useState } from "react";
import { apiGet, fmtIsk, fmtNum } from "../../../lib/api";
import { RhineDialog } from "../../ui/RhineDialog";

interface SummaryTableDialogProps {
  open: boolean;
  kind: "blueprints" | "materials" | "outputs" | null;
  onOpenChange: (open: boolean) => void;
}

const SUMMARY_TITLES: Record<string, string> = {
  blueprints: "蓝图需求汇总",
  materials: "活跃填料汇总",
  outputs: "产出价值汇总",
};

export const SummaryTableDialog: React.FC<SummaryTableDialogProps> = ({ open, kind, onOpenChange }) => {
  const [items, setItems] = useState<Record<string, unknown>[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!open || !kind) return;
    setLoading(true);
    void apiGet<{ items?: Record<string, unknown>[] }>(`/api/industry/summary/${kind}`)
      .then((res) => setItems(res.items ?? []))
      .catch(() => setItems([]))
      .finally(() => setLoading(false));
  }, [open, kind]);

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={kind ? SUMMARY_TITLES[kind] : "汇总表"}
      subtitle={`共 ${items.length} 条`}
      width={820}
    >
      {loading ? (
        <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">加载汇总数据中...</div>
      ) : items.length === 0 ? (
        <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">暂无汇总记录</div>
      ) : (
        <div className="border border-[var(--border)] rounded-[2px] overflow-auto max-h-[60vh]">
          <table className="w-full text-[12px] border-collapse">
            <thead className="sticky top-0 bg-[var(--bg-surface)] text-[11px] text-[var(--text-secondary)]">
              {kind === "blueprints" ? (
                <tr>
                  <th className="px-2.5 py-1.5 text-left border-b border-[var(--border)]">蓝图</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">需求流程</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">拥有 BPO / BPC</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">可用流程</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">最高 ME/TE</th>
                  <th className="px-2.5 py-1.5 text-left border-b border-[var(--border)]">来源</th>
                </tr>
              ) : kind === "materials" ? (
                <tr>
                  <th className="px-2.5 py-1.5 text-left border-b border-[var(--border)]">材料</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">需求</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">库存</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">缺口</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">单价</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">缺口估值</th>
                </tr>
              ) : (
                <tr>
                  <th className="px-2.5 py-1.5 text-left border-b border-[var(--border)]">产品</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">总产出</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">产出估值</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">预估利润</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">利润率</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">溢出 / 状态</th>
                </tr>
              )}
            </thead>
            <tbody className="divide-y divide-[var(--border)]/50">
              {items.map((r, i) =>
                kind === "blueprints" ? (
                  <tr key={i} className="hover:bg-[var(--bg-hover)]/40">
                    <td className="px-2.5 py-1.5">{String(r.name ?? r.blueprint_type_id ?? "—")}</td>
                    <td className="px-2.5 py-1.5 text-right font-mono">{fmtNum(Number(r.needed_runs ?? 0))}</td>
                    <td className="px-2.5 py-1.5 text-right font-mono">
                      {fmtNum(Number(r.bpo_count ?? 0))} / {fmtNum(Number(r.bpc_count ?? 0))}
                    </td>
                    <td className="px-2.5 py-1.5 text-right font-mono">
                      {String(r.available_runs_text ?? fmtNum(Number(r.total_runs ?? r.bpc_runs ?? 0)))}
                    </td>
                    <td className="px-2.5 py-1.5 text-right font-mono text-[var(--text-secondary)]">
                      {Number(r.best_me ?? 0)} / {Number(r.best_te ?? 0)}
                    </td>
                    <td className="px-2.5 py-1.5 text-[var(--text-secondary)] truncate max-w-[160px]">
                      {String(r.source || "—")}
                    </td>
                  </tr>
                ) : kind === "materials" ? (
                  <tr key={i} className="hover:bg-[var(--bg-hover)]/40">
                    <td className="px-2.5 py-1.5">{String(r.name ?? r.type_id ?? "—")}</td>
                    <td className="px-2.5 py-1.5 text-right font-mono">{fmtNum(Number(r.needed ?? 0))}</td>
                    <td className="px-2.5 py-1.5 text-right font-mono">{fmtNum(Number(r.in_stock ?? 0))}</td>
                    <td className={`px-2.5 py-1.5 text-right font-mono ${Number(r.missing ?? 0) > 0 ? "text-[var(--accent-red)]" : "text-[var(--accent-green)]"}`}>
                      {fmtNum(Number(r.missing ?? 0))}
                    </td>
                    <td className="px-2.5 py-1.5 text-right font-mono">{fmtIsk(Number(r.unit_price ?? 0))}</td>
                    <td className="px-2.5 py-1.5 text-right font-mono">{fmtIsk(Number(r.missing_cost ?? 0))}</td>
                  </tr>
                ) : (
                  <tr key={i} className="hover:bg-[var(--bg-hover)]/40">
                    <td className="px-2.5 py-1.5">{String(r.plan_name ?? r.product_name ?? r.name ?? "—")}</td>
                    <td className="px-2.5 py-1.5 text-right font-mono">{fmtNum(Number(r.total_qty ?? r.total_output ?? r.output_qty ?? 0))}</td>
                    <td className="px-2.5 py-1.5 text-right font-mono">{fmtIsk(Number(r.plan_value ?? r.material_cost ?? 0))}</td>
                    <td className="px-2.5 py-1.5 text-right font-mono">{fmtIsk(Number(r.profit ?? 0))}</td>
                    <td className={`px-2.5 py-1.5 text-right font-mono ${Number(r.margin_pct ?? r.margin ?? 0) >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}`}>
                      {Number(r.margin_pct ?? r.margin ?? 0).toFixed(1)}%
                    </td>
                    <td className="px-2.5 py-1.5 text-right">{String(r.overflow_text || r.status || "—")}</td>
                  </tr>
                )
              )}
            </tbody>
          </table>
        </div>
      )}
    </RhineDialog>
  );
};
