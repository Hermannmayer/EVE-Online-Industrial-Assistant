/** 蓝图研究/拷贝/发明费用估算弹窗（ResearchCostDialog）。 */

import React, { useEffect, useState } from "react";
import { apiGet, fmtIsk, fmtNum } from "../../../lib/api";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineButton, RhineInput } from "../../ui/RhineControls";
import { ACTIVITY_LABELS } from "./constants";
import { fmtDurationSec } from "./helpers";
import type { ResearchCostResp } from "./types";

export const ResearchCostDialog: React.FC<{
  open: boolean;
  blueprintTypeId: number | null;
  blueprintName?: string;
  onOpenChange: (o: boolean) => void;
  onError?: (msg: string) => void;
}> = ({ open, blueprintTypeId, blueprintName, onOpenChange, onError }) => {
  const [charName, setCharName] = useState("");
  const [currentLevel, setCurrentLevel] = useState("0");
  const [targetLevel, setTargetLevel] = useState("10");
  const [data, setData] = useState<ResearchCostResp | null>(null);
  const [loading, setLoading] = useState(false);

  const loadCost = async (bpId: number, cName: string, cur: string, tgt: string) => {
    setLoading(true);
    try {
      const qs = new URLSearchParams();
      if (cName.trim()) qs.set("char_name", cName.trim());
      qs.set("current_level", String(Math.max(0, Math.min(19, Number(cur) || 0))));
      qs.set("target_level", String(Math.max(1, Math.min(20, Number(tgt) || 10))));
      const res = await apiGet<ResearchCostResp>(`/api/industry/blueprints/${bpId}/research-cost?${qs.toString()}`);
      setData(res);
    } catch (err) {
      setData(null);
      onError?.(String(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!open || !blueprintTypeId) return;
    void loadCost(blueprintTypeId, charName, currentLevel, targetLevel);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, blueprintTypeId]);

  const activities = data?.activities ? Object.entries(data.activities) : [];

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="蓝图研究费用估算"
      subtitle={blueprintName || (blueprintTypeId ? `蓝图 #${blueprintTypeId}` : undefined)}
      width={620}
      footer={
        <RhineButton variant="primary" onClick={() => onOpenChange(false)}>
          关闭
        </RhineButton>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="flex items-end gap-2.5 flex-wrap">
          <RhineInput label="人物" placeholder="可选" value={charName} onChange={(e) => setCharName(e.target.value)} className="w-28" />
          <RhineInput label="当前级" type="number" min={0} max={19} value={currentLevel} onChange={(e) => setCurrentLevel(e.target.value)} className="w-16" />
          <RhineInput label="目标级" type="number" min={1} max={20} value={targetLevel} onChange={(e) => setTargetLevel(e.target.value)} className="w-16" />
          <RhineButton
            disabled={loading || !blueprintTypeId}
            onClick={() => blueprintTypeId && void loadCost(blueprintTypeId, charName, currentLevel, targetLevel)}
          >
            {loading ? "计算中..." : "重新估算"}
          </RhineButton>
        </div>

        {loading ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">正在估算研究系统费用与耗时...</div>
        ) : !data ? (
          <div className="py-8 text-center text-[var(--text-secondary)]">暂无该蓝图的研究/拷贝数据</div>
        ) : (
          <>
            <div className="grid grid-cols-2 gap-2.5">
              <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[11px] text-[var(--text-secondary)]">估算单流程系统费用</div>
                <div className="text-[15px] font-semibold font-mono text-[var(--primary)]">
                  {fmtIsk(Number(data.cost_per_run ?? 0), 2)} ISK
                </div>
              </div>
              <div className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[11px] text-[var(--text-secondary)]">费用类别 / 星系</div>
                <div className="text-[14px] font-semibold text-[var(--text-bright)]">
                  {data.kind ? ACTIVITY_LABELS[data.kind] ?? data.kind : "默认"}{" "}
                  <span className="text-[11px] font-normal text-[var(--text-secondary)]">
                    {data.solar_system_id ? `#${data.solar_system_id}` : ""}
                  </span>
                </div>
              </div>
            </div>

            {activities.length > 0 && (
              <div className="border border-[var(--border)] rounded-[2px] overflow-hidden">
                <table className="w-full text-left border-collapse text-[12px]">
                  <thead className="bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                    <tr>
                      <th className="px-2.5 py-1.5">活动</th>
                      <th className="px-2.5 py-1.5 text-right">基础耗时</th>
                      <th className="px-2.5 py-1.5 text-right">预估耗时</th>
                      <th className="px-2.5 py-1.5 text-right">最大流程上限</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]/40">
                    {activities.map(([actKey, info]) => (
                      <tr key={actKey} className="hover:bg-[var(--bg-hover)]/40">
                        <td className="px-2.5 py-1.5 text-[var(--text-bright)]">
                          {ACTIVITY_LABELS[actKey] ?? actKey}
                          {info.from_level != null && info.to_level != null && (
                            <span className="ml-1.5 text-[10px] text-[var(--text-secondary)]">
                              ({info.from_level}→{info.to_level})
                            </span>
                          )}
                        </td>
                        <td className="px-2.5 py-1.5 text-right font-mono text-[var(--text-secondary)]">
                          {fmtDurationSec(Number(info.base_time_sec ?? 0))}
                        </td>
                        <td className="px-2.5 py-1.5 text-right font-mono text-[var(--accent-cyan)]">
                          {fmtDurationSec(Number(info.estimated_time_sec ?? info.base_time_sec ?? 0))}
                        </td>
                        <td className="px-2.5 py-1.5 text-right font-mono">
                          {Number(info.max_production_limit ?? 0) > 0 ? fmtNum(info.max_production_limit) : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </div>
    </RhineDialog>
  );
};
