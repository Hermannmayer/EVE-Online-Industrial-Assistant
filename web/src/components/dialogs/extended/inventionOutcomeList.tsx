/** T2 发明结果批量回填弹窗。 */

import React, { useEffect, useMemo, useState } from "react";
import { RhineButton } from "../../ui/RhineControls";
import { RhineDialog } from "../../ui/RhineDialog";
import type { InventionOutcomeResult } from "./inventionOutcome";

/* ============================================================================
 * 1b. 发明结果回填（列表版，批量下线用 — 1:1 复刻 InventionOutcomeListDialog.qml）
 * ========================================================================== */
export interface InventionListRow {
  planId: number;
  name: string;
  attempts: number;
  decryptor?: string;
  runsPerBpc: number;
  defaultSuccesses?: number;
}

export const InventionOutcomeListDialog: React.FC<{
  open: boolean;
  rows: InventionListRow[];
  onOpenChange: (o: boolean) => void;
  onConfirm: (results: InventionOutcomeResult[]) => void;
}> = ({ open, rows, onOpenChange, onConfirm }) => {
  const [successMap, setSuccessMap] = useState<Record<number, number>>({});

  useEffect(() => {
    if (!open) return;
    const init: Record<number, number> = {};
    for (const r of rows) {
      init[r.planId] = Math.min(r.attempts, Math.max(0, r.defaultSuccesses ?? Math.round(r.attempts * 0.34)));
    }
    setSuccessMap(init);
  }, [open, rows]);

  const totalBpc = useMemo(
    () => rows.reduce((s, r) => s + (successMap[r.planId] ?? 0), 0),
    [rows, successMap]
  );
  const totalRuns = useMemo(
    () => rows.reduce((s, r) => s + (successMap[r.planId] ?? 0) * Math.max(1, r.runsPerBpc), 0),
    [rows, successMap]
  );

  const handleConfirm = () => {
    onConfirm(
      rows.map((r) => {
        const sc = Math.min(r.attempts, Math.max(0, successMap[r.planId] ?? 0));
        return {
          planId: r.planId,
          successes: sc,
          runsPerBpc: Math.max(1, r.runsPerBpc),
          actualBpcCount: sc,
          actualOutputRuns: sc * Math.max(1, r.runsPerBpc),
        };
      })
    );
    onOpenChange(false);
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="发明结果回填（批量）"
      subtitle={`共 ${rows.length} 条发明计划`}
      width={780}
      footer={
        <div className="flex items-center justify-between w-full gap-2">
          <RhineButton
            onClick={() => {
              const zeros: Record<number, number> = {};
              for (const r of rows) zeros[r.planId] = 0;
              setSuccessMap(zeros);
            }}
            title="把本批所有行的成功数一次置 0（材料与输入蓝图流程已被消耗，这是游戏事实）"
          >
            全部发明失败
          </RhineButton>
          <div className="flex items-center gap-3">
            <span className="text-[12px] text-[var(--text-secondary)] tabular-nums">
              合计 <b className="text-[var(--text-bright)]">{totalBpc}</b> 张 BPC /{" "}
              <b className="text-[var(--primary)]">{totalRuns}</b> 流程
            </span>
            <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
            <RhineButton variant="primary" onClick={handleConfirm}>
              确认并完成
            </RhineButton>
          </div>
        </div>
      }
    >
      <div className="space-y-2.5 text-[12px]">
        <div className={totalBpc > 0 ? "text-[var(--text-secondary)]" : "text-[var(--accent-yellow)]"}>
          按游戏里实际成功的产线条数填写（上限 = 本计划总尝试次数 runs × 并行）；失败行的材料与输入蓝图流程不会退还。
        </div>
        <div className="border border-[var(--border)] rounded-[2px] overflow-auto max-h-[55vh]">
          <table className="w-full border-collapse text-left">
            <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[11px] text-[var(--text-primary)]">
              <tr>
                <th className="px-2.5 py-1.5 border-b border-[var(--border)]">产物</th>
                <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">总尝试</th>
                <th className="px-2 py-1.5 border-b border-[var(--border)]">解码器</th>
                <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">单次成功</th>
                <th className="px-2 py-1.5 border-b border-[var(--border)] text-center">成功产线数</th>
                <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">实际流程数</th>
                <th className="px-2 py-1.5 border-b border-[var(--border)] text-center">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]/50">
              {rows.map((r, i) => {
                const sc = successMap[r.planId] ?? 0;
                const per = Math.max(1, r.runsPerBpc);
                return (
                  <tr key={r.planId} className={i % 2 === 0 ? "bg-[var(--bg-surface)]" : "bg-[var(--bg-dark)]"}>
                    <td className="px-2.5 py-1.5 text-[var(--text-primary)] truncate max-w-[190px]">{r.name}</td>
                    <td className="px-2 py-1.5 text-right font-mono text-[var(--text-secondary)]">{r.attempts}</td>
                    <td className="px-2 py-1.5 text-[var(--text-secondary)] truncate max-w-[120px]">{r.decryptor || "无"}</td>
                    <td className="px-2 py-1.5 text-right font-mono text-[var(--text-secondary)]">{per} 流程</td>
                    <td className="px-2 py-1.5 text-center">
                      <input
                        type="number"
                        min={0}
                        max={r.attempts}
                        value={sc}
                        onChange={(e) =>
                          setSuccessMap((prev) => ({
                            ...prev,
                            [r.planId]: Math.min(r.attempts, Math.max(0, Number(e.target.value) || 0)),
                          }))
                        }
                        className="w-20 h-6 px-1.5 text-right font-mono bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
                      />
                    </td>
                    <td
                      className={`px-2 py-1.5 text-right font-mono ${
                        sc > 0 ? "text-[var(--text-bright)]" : "text-[var(--text-secondary)]"
                      }`}
                    >
                      = {sc * per} 流程
                    </td>
                    <td className="px-2 py-1.5 text-center">
                      <RhineButton
                        size="compact"
                        onClick={() => setSuccessMap((prev) => ({ ...prev, [r.planId]: 0 }))}
                      >
                        发明失败
                      </RhineButton>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </RhineDialog>
  );
};
