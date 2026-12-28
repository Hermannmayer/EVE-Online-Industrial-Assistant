/** 成本核算详情弹窗（CostBreakdownDialog）。 */

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, fmtIsk, fmtNum } from "../../../lib/api";
import { RhineDialog } from "../../ui/RhineDialog";
import { ACTIVITY_LABELS } from "./constants";
import { fmtDurationSec } from "./helpers";

interface CostMaterialRow {
  type_id?: number;
  name?: string;
  type_name?: string;
  base_qty?: number;
  reduction_pct?: number;
  total_qty?: number;
  quantity?: number;
  qty?: number;
  unit_price?: number;
  price?: number;
  make_cost?: number | null;
  subtotal?: number;
  cost?: number;
  total?: number;
}

interface CostBreakdownDto {
  plan_id: number;
  product_name?: string;
  activity?: string;
  is_science?: boolean;
  is_cost_only?: boolean;
  total_cost?: number;
  unit_research_cost?: number;
  breakdown?: Record<string, unknown>;
  runs?: number;
  parallels?: number;
  total_mult?: number;
  material_cost?: number;
  profit?: number;
  margin?: number;
  market_margin?: number;
  isk_per_hour?: number;
  hours?: number;
  score?: number;
  daily_output?: number;
  materials?: CostMaterialRow[];
  metrics?: Record<string, unknown>;
}

interface CostBreakdownDialogProps {
  open: boolean;
  planId: number | null;
  onOpenChange: (open: boolean) => void;
}

export const CostBreakdownDialog: React.FC<CostBreakdownDialogProps> = ({ open, planId, onOpenChange }) => {
  const { t } = useTranslation();
  const [data, setData] = useState<CostBreakdownDto | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open || !planId) return;
    let cancelled = false;
    setLoading(true);
    setError("");
    void apiGet<CostBreakdownDto>(`/api/industry/plans/${planId}/cost-breakdown`)
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch((err) => {
        if (!cancelled) setError(String(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, planId]);

  const materials: CostMaterialRow[] = Array.isArray(data?.materials)
    ? data.materials
    : Array.isArray(data?.metrics?.materials)
    ? (data.metrics.materials as CostMaterialRow[])
    : [];

  const isSci = Boolean(data?.is_science);
  const isInvention = data?.activity === "invention";
  const bd = (data?.breakdown ?? {}) as Record<string, unknown>;
  const sciMatCost = Number(bd.material_cost ?? data?.material_cost ?? 0);
  const sciFee = Number(bd.installation_fee ?? 0);
  const sciTotal = Number(data?.total_cost ?? bd.total_cost ?? sciMatCost + sciFee);
  const sciUnit = Number(data?.unit_research_cost ?? bd.unit_research_cost ?? 0);
  const sciRate = Number(bd.success_rate ?? 0);
  const sciExpRuns = Number(bd.expected_runs ?? 0);
  const sciTimePerJob = Number(bd.time_per_job ?? 0);
  const sciTotalTime = Number(bd.total_time ?? 0);
  const sciDownstreamAvail = Boolean(bd.downstream_available);
  const sciDownstreamMargin = Number(bd.expected_margin_pct ?? data?.margin ?? 0);
  const sciDownstreamName = String(bd.downstream_product_name ?? "");
  const sciOutMe = Number(bd.output_me ?? 2);
  const sciOutTe = Number(bd.output_te ?? 4);
  const sciDecryptor = String(bd.decryptor ?? "");
  const sciSkills = String(bd.skills ?? "");

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("dialogs.industry.costBreakdown.title", { id: planId ?? "" })}
      subtitle={data?.product_name}
      width={760}
    >
      {loading ? (
        <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">
          {t("dialogs.industry.costBreakdown.loading")}
        </div>
      ) : error ? (
        <div className="py-6 text-[12px] text-[var(--accent-red)]">{error}</div>
      ) : data ? (
        <div className="space-y-3 text-[12px]">
          {isSci && isInvention ? (
            <>
              <div className="grid grid-cols-4 gap-2">
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">
                    {t("dialogs.industry.costBreakdown.fields.totalInputCost")}
                  </div>
                  <div className="text-[14px] font-semibold text-[var(--text-bright)]">{fmtIsk(sciTotal)}</div>
                  <div className="text-[10px] text-[var(--text-secondary)]">
                    {t("dialogs.industry.costBreakdown.summary.materialPlusFee", {
                      material: fmtIsk(sciMatCost),
                      fee: fmtIsk(sciFee),
                    })}
                  </div>
                </div>
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">
                    {t("dialogs.industry.costBreakdown.fields.inventionFeePerRun")}
                  </div>
                  <div className="text-[14px] font-semibold text-[var(--primary)]">{fmtIsk(sciUnit)}</div>
                  <div className="text-[10px] text-[var(--text-secondary)]">
                    {t("dialogs.industry.costBreakdown.summary.expectedOutputRuns", { runs: sciExpRuns.toFixed(1) })}
                  </div>
                </div>
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">
                    {t("dialogs.industry.costBreakdown.summary.successAndOutput")}
                  </div>
                  <div className="text-[14px] font-semibold text-[var(--accent-cyan)]">
                    {(sciRate * 100).toFixed(1)}% · {sciOutMe}/{sciOutTe}
                  </div>
                  <div className="text-[10px] text-[var(--text-secondary)]">
                    {sciDecryptor || t("dialogs.industry.costBreakdown.summary.noDecryptor")}
                  </div>
                </div>
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">
                    {t("dialogs.industry.costBreakdown.summary.downstreamMargin")}
                  </div>
                  <div
                    className={`text-[14px] font-semibold ${
                      !sciDownstreamAvail
                        ? "text-[var(--text-secondary)]"
                        : sciDownstreamMargin >= 0
                        ? "text-[var(--accent-green)]"
                        : "text-[var(--accent-red)]"
                    }`}
                  >
                    {sciDownstreamAvail ? `${sciDownstreamMargin.toFixed(1)}%` : "—"}
                  </div>
                  <div className="text-[10px] text-[var(--text-secondary)] truncate">
                    {sciDownstreamName || t("dialogs.industry.costBreakdown.summary.inventionShare")}
                  </div>
                </div>
              </div>
              <div className="flex items-center gap-3 text-[11px] text-[var(--text-secondary)] flex-wrap px-2 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                <span>
                  {t("dialogs.industry.costBreakdown.meta.baseProbability", {
                    pct: ((Number(bd.base_probability ?? 0)) * 100).toFixed(1),
                  })}
                </span>
                {sciSkills && (
                  <span>{t("dialogs.industry.costBreakdown.meta.skills", { skills: sciSkills })}</span>
                )}
                <span>
                  {t("dialogs.industry.costBreakdown.meta.timePerJob", { duration: fmtDurationSec(sciTimePerJob) })}
                </span>
                <span>
                  {t("dialogs.industry.costBreakdown.meta.totalDuration", { duration: fmtDurationSec(sciTotalTime) })}
                </span>
                <span>
                  {t("dialogs.industry.costBreakdown.meta.runsPerBpc", {
                    runs: fmtNum(Number(bd.runs_per_bpc ?? 1)),
                  })}
                </span>
                <span>
                  {t("dialogs.industry.costBreakdown.meta.attempts", {
                    attempts: fmtNum(Number(bd.attempts ?? 0)),
                  })}
                </span>
              </div>
            </>
          ) : isSci ? (
            <>
              <div className="grid grid-cols-4 gap-2">
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">
                    {t("dialogs.industry.costBreakdown.fields.materialCost")}
                  </div>
                  <div className="text-[14px] font-semibold text-[var(--text-bright)]">{fmtIsk(sciMatCost)}</div>
                </div>
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">
                    {t("dialogs.industry.costBreakdown.fields.systemInstallationFee")}
                  </div>
                  <div className="text-[14px] font-semibold text-[var(--text-bright)]">{fmtIsk(sciFee)}</div>
                </div>
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">
                    {t("dialogs.industry.costBreakdown.fields.totalInputCost")}
                  </div>
                  <div className="text-[14px] font-semibold text-[var(--primary)]">{fmtIsk(sciTotal)}</div>
                </div>
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">
                    {data.activity === "copying"
                      ? t("dialogs.industry.costBreakdown.fields.copyFeePerRun")
                      : t("dialogs.industry.costBreakdown.fields.researchFeePerLevel")}
                  </div>
                  <div className="text-[14px] font-semibold text-[var(--accent-cyan)]">{fmtIsk(sciUnit)}</div>
                </div>
              </div>
              <div className="flex items-center gap-3 text-[11px] text-[var(--text-secondary)] flex-wrap px-2 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                <span>
                  {t("dialogs.industry.costBreakdown.meta.activity", {
                    activity: ACTIVITY_LABELS[data.activity ?? ""] ?? data.activity ?? "",
                  })}
                </span>
                <span>
                  {t("dialogs.industry.costBreakdown.meta.timePerJob", { duration: fmtDurationSec(sciTimePerJob) })}
                </span>
                <span>
                  {t("dialogs.industry.costBreakdown.meta.totalDuration", { duration: fmtDurationSec(sciTotalTime) })}
                </span>
                <span>SCI: {(Number(bd.sci ?? 0) * 100).toFixed(2)}%</span>
                <span className="text-[var(--accent-yellow)]">
                  {t("dialogs.industry.costBreakdown.summary.costOnlyNotice")}
                </span>
              </div>
            </>
          ) : (
            <div className="grid grid-cols-4 gap-2">
              <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[11px] text-[var(--text-secondary)]">
                  {t("dialogs.industry.costBreakdown.fields.materialCost")}
                </div>
                <div className="text-[14px] font-semibold text-[var(--text-bright)]">{fmtIsk(data.material_cost)}</div>
              </div>
              <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[11px] text-[var(--text-secondary)]">
                  {t("dialogs.industry.costBreakdown.fields.estimatedProfit")}
                </div>
                <div className={`text-[14px] font-semibold ${(data.profit ?? 0) >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}`}>
                  {fmtIsk(data.profit)}
                </div>
              </div>
              <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[11px] text-[var(--text-secondary)]">
                  {t("dialogs.industry.costBreakdown.fields.marginAndMarket")}
                </div>
                <div className="text-[14px] font-semibold text-[var(--accent-cyan)]">
                  {Number(data.margin ?? 0).toFixed(1)}% / {Number(data.market_margin ?? 0).toFixed(1)}%
                </div>
              </div>
              <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[11px] text-[var(--text-secondary)]">
                  {t("dialogs.industry.costBreakdown.fields.iskPerHour")}
                </div>
                <div className="text-[14px] font-semibold text-[var(--accent-yellow)]">{fmtIsk(data.isk_per_hour)}</div>
              </div>
            </div>
          )}

          <div className="flex items-center gap-3 text-[11px] text-[var(--text-secondary)] flex-wrap">
            <span>{t("dialogs.industry.costBreakdown.meta.runs", { runs: fmtNum(data.runs) })}</span>
            <span>{t("dialogs.industry.costBreakdown.meta.parallels", { parallels: fmtNum(data.parallels) })}</span>
            <span>{t("dialogs.industry.costBreakdown.meta.totalMult", { mult: fmtNum(data.total_mult) })}</span>
            <span>{t("dialogs.industry.costBreakdown.meta.hours", { hours: Number(data.hours ?? 0).toFixed(2) })}</span>
            <span>{t("dialogs.industry.costBreakdown.meta.dailyOutput", { output: fmtNum(data.daily_output) })}</span>
            <span>{t("dialogs.industry.costBreakdown.meta.score", { score: Number(data.score ?? 0).toFixed(2) })}</span>
          </div>

          {materials.length > 0 && (
            <div className="border border-[var(--border)] rounded-[2px] overflow-auto max-h-[52vh]">
              <table className="w-full text-left border-collapse">
                <thead className="sticky top-0 bg-[var(--bg-surface)] text-[11px] text-[var(--text-secondary)]">
                  <tr>
                    <th className="px-2 py-1.5 border-b border-[var(--border)]">
                      {t("dialogs.industry.costBreakdown.table.material")}
                    </th>
                    <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">
                      {t("dialogs.industry.costBreakdown.table.base")}
                    </th>
                    <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">
                      {t("dialogs.industry.costBreakdown.table.reduction")}
                    </th>
                    <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">
                      {t("dialogs.industry.costBreakdown.table.totalRequired")}
                    </th>
                    <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">
                      {t("dialogs.industry.costBreakdown.table.unitPrice")}
                    </th>
                    <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">
                      {t("dialogs.industry.costBreakdown.table.makeCostPerUnit")}
                    </th>
                    <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">
                      {t("dialogs.industry.costBreakdown.table.subtotal")}
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]/50">
                  {materials.map((m, i) => (
                    <tr key={i} className="hover:bg-[var(--bg-hover)]/40">
                      <td className="px-2 py-1">{String(m.name ?? m.type_name ?? m.type_id ?? "—")}</td>
                      <td className="px-2 py-1 text-right font-mono text-[var(--text-secondary)]">
                        {m.base_qty != null ? fmtNum(Number(m.base_qty)) : "—"}
                      </td>
                      <td className="px-2 py-1 text-right font-mono text-[var(--accent-cyan)]">
                        {m.reduction_pct != null ? `-${Number(m.reduction_pct).toFixed(1)}%` : "—"}
                      </td>
                      <td className="px-2 py-1 text-right font-mono">
                        {fmtNum(Number(m.total_qty ?? m.quantity ?? m.qty ?? 0))}
                      </td>
                      <td className="px-2 py-1 text-right font-mono">{fmtIsk(Number(m.unit_price ?? m.price ?? 0))}</td>
                      <td className="px-2 py-1 text-right font-mono text-[var(--text-secondary)]">
                        {m.make_cost != null ? fmtIsk(Number(m.make_cost)) : "—"}
                      </td>
                      <td className="px-2 py-1 text-right font-mono">
                        {fmtIsk(Number(m.subtotal ?? m.cost ?? m.total ?? 0))}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : null}
    </RhineDialog>
  );
};
