/** 工业汇总表弹窗（SummaryTableDialog）。 */

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, fmtIsk, fmtNum } from "../../../lib/api";
import { RhineDialog } from "../../ui/RhineDialog";
import { useTableVirtualizer } from "../../table/useTableVirtualizer";

interface SummaryTableDialogProps {
  open: boolean;
  kind: "blueprints" | "materials" | "outputs" | null;
  onOpenChange: (open: boolean) => void;
}

export const SummaryTableDialog: React.FC<SummaryTableDialogProps> = ({ open, kind, onOpenChange }) => {
  const { t } = useTranslation();
  const [items, setItems] = useState<Record<string, unknown>[]>([]);
  const [loading, setLoading] = useState(false);
  const { scrollRef, indices, topPad, bottomPad } = useTableVirtualizer(items.length, { estimateSize: 30 });
  const title =
    kind === "blueprints"
      ? t("dialogs.industry.summaryTable.title.blueprints")
      : kind === "materials"
      ? t("dialogs.industry.summaryTable.title.materials")
      : kind === "outputs"
      ? t("dialogs.industry.summaryTable.title.outputs")
      : t("dialogs.industry.summaryTable.title.default");

  useEffect(() => {
    if (!open || !kind) return;
    let cancelled = false;
    setLoading(true);
    void apiGet<{ items?: Record<string, unknown>[] }>(`/api/industry/summary/${kind}`)
      .then((res) => {
        if (!cancelled) setItems(res.items ?? []);
      })
      .catch(() => {
        if (!cancelled) setItems([]);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, kind]);

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      subtitle={t("dialogs.industry.summaryTable.subtitle", { count: items.length })}
      width={820}
    >
      {loading ? (
        <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">{t("dialogs.industry.summaryTable.loading")}</div>
      ) : items.length === 0 ? (
        <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">{t("dialogs.industry.summaryTable.empty")}</div>
      ) : (
        <div ref={scrollRef} className="border border-[var(--border)] rounded-[2px] overflow-auto max-h-[60vh]">
          <table className="w-full text-[12px] border-collapse">
            <thead className="sticky top-0 bg-[var(--bg-surface)] text-[11px] text-[var(--text-secondary)]">
              {kind === "blueprints" ? (
                <tr>
                  <th className="px-2.5 py-1.5 text-left border-b border-[var(--border)]">{t("dialogs.industry.summaryTable.headers.blueprints.blueprint")}</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">{t("dialogs.industry.summaryTable.headers.blueprints.requiredRuns")}</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">{t("dialogs.industry.summaryTable.headers.blueprints.stock")}</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">{t("dialogs.industry.summaryTable.headers.blueprints.availableRuns")}</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">{t("dialogs.industry.summaryTable.headers.blueprints.bestMeTe")}</th>
                  <th className="px-2.5 py-1.5 text-left border-b border-[var(--border)]">{t("dialogs.industry.summaryTable.headers.blueprints.source")}</th>
                </tr>
              ) : kind === "materials" ? (
                <tr>
                  <th className="px-2.5 py-1.5 text-left border-b border-[var(--border)]">{t("dialogs.industry.summaryTable.headers.materials.material")}</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">{t("dialogs.industry.summaryTable.headers.materials.required")}</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">{t("dialogs.industry.summaryTable.headers.materials.inStock")}</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">{t("dialogs.industry.summaryTable.headers.materials.missing")}</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">{t("dialogs.industry.summaryTable.headers.materials.unitPrice")}</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">{t("dialogs.industry.summaryTable.headers.materials.missingValue")}</th>
                </tr>
              ) : (
                <tr>
                  <th className="px-2.5 py-1.5 text-left border-b border-[var(--border)]">{t("dialogs.industry.summaryTable.headers.outputs.product")}</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">{t("dialogs.industry.summaryTable.headers.outputs.totalOutput")}</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">{t("dialogs.industry.summaryTable.headers.outputs.outputValue")}</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">{t("dialogs.industry.summaryTable.headers.outputs.estimatedProfit")}</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">{t("dialogs.industry.summaryTable.headers.outputs.margin")}</th>
                  <th className="px-2.5 py-1.5 text-right border-b border-[var(--border)]">{t("dialogs.industry.summaryTable.headers.outputs.overflowStatus")}</th>
                </tr>
              )}
            </thead>
            <tbody className="divide-y divide-[var(--border)]/50">
              {topPad > 0 && (
                <tr aria-hidden="true">
                  <td colSpan={6} style={{ height: topPad, padding: 0, border: 0 }} />
                </tr>
              )}
              {indices.map((i) => {
                const r = items[i];
                return kind === "blueprints" ? (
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
                );
              })}
              {bottomPad > 0 && (
                <tr aria-hidden="true">
                  <td colSpan={6} style={{ height: bottomPad, padding: 0, border: 0 }} />
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </RhineDialog>
  );
};
