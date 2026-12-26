/** T2 发明结果批量回填弹窗。 */

import React, { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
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
  const { t } = useTranslation();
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
      title={t("dialogs.extended.inventionOutcomeList.title")}
      subtitle={t("dialogs.extended.inventionOutcomeList.subtitle", { count: rows.length })}
      width={780}
      footer={
        <div className="flex items-center justify-between w-full gap-2">
          <RhineButton
            onClick={() => {
              const zeros: Record<number, number> = {};
              for (const r of rows) zeros[r.planId] = 0;
              setSuccessMap(zeros);
            }}
            title={t("dialogs.extended.inventionOutcomeList.failAllTooltip")}
          >
            {t("dialogs.extended.inventionOutcomeList.failAll")}
          </RhineButton>
          <div className="flex items-center gap-3">
            <span className="text-[12px] text-[var(--text-secondary)] tabular-nums">
              {t("dialogs.extended.inventionOutcomeList.totalPrefix")}{" "}
              <b className="text-[var(--text-bright)]">{totalBpc}</b>{" "}
              {t("dialogs.extended.inventionOutcomeList.bpcUnit")}{" "}
              <b className="text-[var(--primary)]">{totalRuns}</b>{" "}
              {t("dialogs.extended.inventionOutcomeList.runsUnit")}
            </span>
            <RhineButton onClick={() => onOpenChange(false)}>
              {t("dialogs.extended.inventionOutcomeList.cancel")}
            </RhineButton>
            <RhineButton variant="primary" onClick={handleConfirm}>
              {t("dialogs.extended.inventionOutcomeList.confirm")}
            </RhineButton>
          </div>
        </div>
      }
    >
      <div className="space-y-2.5 text-[12px]">
        <div className={totalBpc > 0 ? "text-[var(--text-secondary)]" : "text-[var(--accent-yellow)]"}>
          {t("dialogs.extended.inventionOutcomeList.instructions")}
        </div>
        <div className="border border-[var(--border)] rounded-[2px] overflow-auto max-h-[55vh]">
          <table className="w-full border-collapse text-left">
            <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[11px] text-[var(--text-primary)]">
              <tr>
                <th className="px-2.5 py-1.5 border-b border-[var(--border)]">
                  {t("dialogs.extended.inventionOutcomeList.columnProduct")}
                </th>
                <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">
                  {t("dialogs.extended.inventionOutcomeList.columnAttempts")}
                </th>
                <th className="px-2 py-1.5 border-b border-[var(--border)]">
                  {t("dialogs.extended.inventionOutcomeList.columnDecryptor")}
                </th>
                <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">
                  {t("dialogs.extended.inventionOutcomeList.columnPerSuccess")}
                </th>
                <th className="px-2 py-1.5 border-b border-[var(--border)] text-center">
                  {t("dialogs.extended.inventionOutcomeList.columnSuccessJobs")}
                </th>
                <th className="px-2 py-1.5 border-b border-[var(--border)] text-right">
                  {t("dialogs.extended.inventionOutcomeList.columnActualRuns")}
                </th>
                <th className="px-2 py-1.5 border-b border-[var(--border)] text-center">
                  {t("dialogs.extended.inventionOutcomeList.columnAction")}
                </th>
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
                    <td className="px-2 py-1.5 text-[var(--text-secondary)] truncate max-w-[120px]">
                      {r.decryptor || t("dialogs.extended.inventionOutcomeList.none")}
                    </td>
                    <td className="px-2 py-1.5 text-right font-mono text-[var(--text-secondary)]">
                      {t("dialogs.extended.inventionOutcomeList.runsCount", { count: per })}
                    </td>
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
                      {t("dialogs.extended.inventionOutcomeList.actualRunsCount", {
                        count: sc * per,
                      })}
                    </td>
                    <td className="px-2 py-1.5 text-center">
                      <RhineButton
                        size="compact"
                        onClick={() => setSuccessMap((prev) => ({ ...prev, [r.planId]: 0 }))}
                      >
                        {t("dialogs.extended.inventionOutcomeList.inventionFailed")}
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
