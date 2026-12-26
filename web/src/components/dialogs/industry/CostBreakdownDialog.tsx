/** 成本核算详情弹窗（CostBreakdownDialog）。 */

import React, { useEffect, useState } from "react";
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
  const [data, setData] = useState<CostBreakdownDto | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open || !planId) return;
    setLoading(true);
    setError("");
    void apiGet<CostBreakdownDto>(`/api/industry/plans/${planId}/cost-breakdown`)
      .then((res) => setData(res))
      .catch((err) => setError(String(err)))
      .finally(() => setLoading(false));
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
    <RhineDialog open={open} onOpenChange={onOpenChange} title={`成本核算详情 #${planId ?? ""}`} subtitle={data?.product_name} width={760}>
      {loading ? (
        <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">正在核算成本明细...</div>
      ) : error ? (
        <div className="py-6 text-[12px] text-[var(--accent-red)]">{error}</div>
      ) : data ? (
        <div className="space-y-3 text-[12px]">
          {isSci && isInvention ? (
            <>
              <div className="grid grid-cols-4 gap-2">
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">总投入成本</div>
                  <div className="text-[14px] font-semibold text-[var(--text-bright)]">{fmtIsk(sciTotal)}</div>
                  <div className="text-[10px] text-[var(--text-secondary)]">材料 {fmtIsk(sciMatCost)} + 费 {fmtIsk(sciFee)}</div>
                </div>
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">单流程发明费</div>
                  <div className="text-[14px] font-semibold text-[var(--primary)]">{fmtIsk(sciUnit)}</div>
                  <div className="text-[10px] text-[var(--text-secondary)]">期望产出 {sciExpRuns.toFixed(1)} 流程</div>
                </div>
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">成功率 & 产物 ME/TE</div>
                  <div className="text-[14px] font-semibold text-[var(--accent-cyan)]">
                    {(sciRate * 100).toFixed(1)}% · {sciOutMe}/{sciOutTe}
                  </div>
                  <div className="text-[10px] text-[var(--text-secondary)]">{sciDecryptor || "不使用解码器"}</div>
                </div>
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">下游 T2 预期利润率</div>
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
                  <div className="text-[10px] text-[var(--text-secondary)] truncate">{sciDownstreamName || "含发明分摊"}</div>
                </div>
              </div>
              <div className="flex items-center gap-3 text-[11px] text-[var(--text-secondary)] flex-wrap px-2 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                <span>基础概率: {((Number(bd.base_probability ?? 0)) * 100).toFixed(1)}%</span>
                {sciSkills && <span>技能: {sciSkills}</span>}
                <span>单次时长: {fmtDurationSec(sciTimePerJob)}</span>
                <span>总工期: {fmtDurationSec(sciTotalTime)}</span>
                <span>单张流程: {fmtNum(Number(bd.runs_per_bpc ?? 1))}</span>
                <span>尝试次数: {fmtNum(Number(bd.attempts ?? 0))}</span>
              </div>
            </>
          ) : isSci ? (
            <>
              <div className="grid grid-cols-4 gap-2">
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">材料成本</div>
                  <div className="text-[14px] font-semibold text-[var(--text-bright)]">{fmtIsk(sciMatCost)}</div>
                </div>
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">系统安装费</div>
                  <div className="text-[14px] font-semibold text-[var(--text-bright)]">{fmtIsk(sciFee)}</div>
                </div>
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">总投入成本</div>
                  <div className="text-[14px] font-semibold text-[var(--primary)]">{fmtIsk(sciTotal)}</div>
                </div>
                <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                  <div className="text-[11px] text-[var(--text-secondary)]">
                    {data.activity === "copying" ? "单流程拷贝费" : "单级研究费"}
                  </div>
                  <div className="text-[14px] font-semibold text-[var(--accent-cyan)]">{fmtIsk(sciUnit)}</div>
                </div>
              </div>
              <div className="flex items-center gap-3 text-[11px] text-[var(--text-secondary)] flex-wrap px-2 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                <span>活动: {ACTIVITY_LABELS[data.activity ?? ""] ?? data.activity}</span>
                <span>单次时长: {fmtDurationSec(sciTimePerJob)}</span>
                <span>总工期: {fmtDurationSec(sciTotalTime)}</span>
                <span>SCI: {(Number(bd.sci ?? 0) * 100).toFixed(2)}%</span>
                <span className="text-[var(--accent-yellow)]">前置/升值成本作业，不直接产生市场销售收入</span>
              </div>
            </>
          ) : (
            <div className="grid grid-cols-4 gap-2">
              <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[11px] text-[var(--text-secondary)]">材料成本</div>
                <div className="text-[14px] font-semibold text-[var(--text-bright)]">{fmtIsk(data.material_cost)}</div>
              </div>
              <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[11px] text-[var(--text-secondary)]">预估利润</div>
                <div className={`text-[14px] font-semibold ${(data.profit ?? 0) >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}`}>
                  {fmtIsk(data.profit)}
                </div>
              </div>
              <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[11px] text-[var(--text-secondary)]">利润率 / 市价</div>
                <div className="text-[14px] font-semibold text-[var(--accent-cyan)]">
                  {Number(data.margin ?? 0).toFixed(1)}% / {Number(data.market_margin ?? 0).toFixed(1)}%
                </div>
              </div>
              <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[11px] text-[var(--text-secondary)]">ISK / 小时</div>
                <div className="text-[14px] font-semibold text-[var(--accent-yellow)]">{fmtIsk(data.isk_per_hour)}</div>
              </div>
            </div>
          )}

          <div className="flex items-center gap-3 text-[11px] text-[var(--text-secondary)] flex-wrap">
            <span>流程: {fmtNum(data.runs)}</span>
            <span>并行: {fmtNum(data.parallels)}</span>
            <span>总倍率: {fmtNum(data.total_mult)}</span>
            <span>工时: {Number(data.hours ?? 0).toFixed(2)}h</span>
            <span>日产: {fmtNum(data.daily_output)}</span>
            <span>评分: {Number(data.score ?? 0).toFixed(2)}</span>
          </div>

          {materials.length > 0 && (
            <div className="border border-[var(--border)] rounded-[2px] overflow-auto max-h-[52vh]">
              <table className="w-full text-left border-collapse">
                <thead className="sticky top-0 bg-[var(--bg-surface)] text-[11px] text-[var(--text-secondary)]">
                  <tr>
                    <th className="px-2 py-1.5 border-b border-[var(--border)]">材料</th>
                    <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">基准</th>
                    <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">降幅</th>
                    <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">需求总量</th>
                    <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">单价</th>
                    <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">自制成本/件</th>
                    <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">小计</th>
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
