/** 机库原料覆盖率弹窗（MaterialCoverageDialog）。 */

import React, { useEffect, useRef, useState } from "react";
import { apiGet, fmtNum } from "../../../lib/api";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineBadge, RhineButton } from "../../ui/RhineControls";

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

export const MaterialCoverageDialog: React.FC<{
  open: boolean;
  hangarId: number | null;
  hangarName?: string;
  onOpenChange: (o: boolean) => void;
  onError?: (msg: string) => void;
}> = ({ open, hangarId, hangarName, onOpenChange, onError }) => {
  const [data, setData] = useState<MaterialCoverageResp | null>(null);
  const [loading, setLoading] = useState(false);

  const onCovErrorRef = useRef(onError);
  onCovErrorRef.current = onError;

  useEffect(() => {
    if (!open || !hangarId) return;
    setLoading(true);
    void apiGet<MaterialCoverageResp>(`/api/industry/hangars/${hangarId}/material-coverage`)
      .then((res) => setData(res))
      .catch((err) => {
        setData(null);
        onCovErrorRef.current?.(String(err));
      })
      .finally(() => setLoading(false));
  }, [open, hangarId]);

  const pct = Math.min(100, Math.max(0, Number(data?.coverage_pct ?? 100)));
  const items = data?.items ?? [];

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="机库原料覆盖率"
      subtitle={data?.hangar_name || hangarName || (hangarId ? `机库 #${hangarId}` : undefined)}
      width={720}
      footer={
        <RhineButton variant="primary" onClick={() => onOpenChange(false)}>
          关闭
        </RhineButton>
      }
    >
      {loading ? (
        <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">正在核算原料覆盖率...</div>
      ) : !data ? (
        <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">暂无覆盖率数据</div>
      ) : (
        <div className="space-y-3 text-[12px]">
          <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[var(--text-secondary)]">{data.plans_summary || "关联计划 0 条"}</span>
              <RhineBadge tone={pct >= 100 ? "green" : pct >= 60 ? "yellow" : "red"}>
                覆盖率 {pct.toFixed(1)}%
              </RhineBadge>
            </div>
            <div className="h-2 bg-[var(--bg-dark)] border border-[var(--border)]/60 rounded-[1px] overflow-hidden">
              <div
                className={`h-full ${pct >= 100 ? "bg-[var(--accent-green)]" : pct >= 60 ? "bg-[var(--accent-yellow)]" : "bg-[var(--accent-red)]"}`}
                style={{ width: `${pct}%` }}
              />
            </div>
            <div className="text-[11px] text-[var(--text-secondary)]">
              缺失种类：<b className={Number(data.missing_kind ?? 0) > 0 ? "text-[var(--accent-red)]" : "text-[var(--accent-green)]"}>{fmtNum(data.missing_kind)}</b> 种 ·
              缺失总数：<b className="font-mono text-[var(--text-bright)]">{fmtNum(data.missing_total)}</b> 单位
            </div>
          </div>

          {items.length === 0 ? (
            <div className="py-8 text-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
              当前机库没有关联活跃生产计划所需的原料条目
            </div>
          ) : (
            <div className="max-h-[52vh] overflow-auto border border-[var(--border)] rounded-[2px]">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                  <tr>
                    <th className="px-2.5 py-1.5">原料</th>
                    <th className="px-2.5 py-1.5 text-right w-24">需求</th>
                    <th className="px-2.5 py-1.5 text-right w-24">机库拥有</th>
                    <th className="px-2.5 py-1.5 text-right w-24">缺口</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]/40">
                  {items.map((it, idx) => {
                    const missing = Number(it.missing ?? 0);
                    return (
                      <tr key={it.type_id ?? idx} className="hover:bg-[var(--bg-hover)]/40">
                        <td className="px-2.5 py-1.5 text-[var(--text-bright)]">{it.name || `#${it.type_id}`}</td>
                        <td className="px-2.5 py-1.5 text-right font-mono">{fmtNum(it.need)}</td>
                        <td className="px-2.5 py-1.5 text-right font-mono text-[var(--accent-green)]">{fmtNum(it.owned)}</td>
                        <td className={`px-2.5 py-1.5 text-right font-mono ${missing > 0 ? "text-[var(--accent-red)] font-semibold" : "text-[var(--text-secondary)]"}`}>
                          {missing > 0 ? fmtNum(missing) : "已备足"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </RhineDialog>
  );
};
