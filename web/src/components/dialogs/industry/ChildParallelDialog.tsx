/** 子项并行配置弹窗（ChildParallelDialog）。 */

import React, { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiSend, fmtNum } from "../../../lib/api";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineButton } from "../../ui/RhineControls";

interface ChildParallelRow {
  plan_id: number;
  product_type_id: number;
  name: string;
  duration: string;
  demand: number;
  available: number;
  net_demand: number;
  per_run: number;
  parallels: number;
  runs: number;
  output: number;
  locked: boolean;
  short: boolean;
  check: string;
  check_token: string;
}

interface ChildParallelResp {
  plan_id?: number;
  rows?: ChildParallelRow[];
  can_accept?: boolean;
  count?: number;
  updated?: number;
  skipped_locked?: number[];
}

export const ChildParallelDialog: React.FC<{
  open: boolean;
  planId: number | null;
  planIds?: number[];
  planName?: string;
  onOpenChange: (o: boolean) => void;
  onSaved: () => void;
  onError: (msg: string) => void;
}> = ({ open, planId, planIds, planName, onOpenChange, onSaved, onError }) => {
  const { t } = useTranslation();
  const [rows, setRows] = useState<ChildParallelRow[]>([]);
  const [canAccept, setCanAccept] = useState(true);
  const [overrides, setOverrides] = useState<Record<number, number>>({});
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const previewReqRef = useRef(0);

  const loadPreview = async (pid: number, ov: Record<number, number>) => {
    const reqId = ++previewReqRef.current;
    setLoading(true);
    try {
      const res = await apiSend<ChildParallelResp>("POST", `/api/industry/plans/${pid}/child-parallel/preview`, {
        plan_ids: planIds && planIds.length > 0 ? planIds : [pid],
        overrides: Object.entries(ov).map(([k, v]) => ({ plan_id: Number(k), parallels: v })),
      });
      if (reqId !== previewReqRef.current) return;
      setRows(Array.isArray(res.rows) ? res.rows : []);
      setCanAccept(res.can_accept !== false);
    } catch (err) {
      if (reqId !== previewReqRef.current) return;
      onError(String(err));
    } finally {
      if (reqId === previewReqRef.current) setLoading(false);
    }
  };

  useEffect(() => {
    if (!open || !planId) return;
    setOverrides({});
    void loadPreview(planId, {});
    return () => {
      previewReqRef.current += 1;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, planId]);

  const handleParChange = (childId: number, val: number) => {
    if (!planId) return;
    const clamped = Math.max(1, Math.min(1000, Math.floor(val) || 1));
    const next = { ...overrides, [childId]: clamped };
    setOverrides(next);
    void loadPreview(planId, next);
  };

  const handleSave = async () => {
    if (!planId || !canAccept) return;
    setSaving(true);
    try {
      await apiSend<ChildParallelResp>("POST", `/api/industry/plans/${planId}/child-parallel/apply`, {
        plan_ids: planIds && planIds.length > 0 ? planIds : [planId],
        updates: rows
          .filter((r) => !r.locked)
          .map((r) => ({ plan_id: r.plan_id, parallels: overrides[r.plan_id] ?? r.parallels })),
      });
      onSaved();
      onOpenChange(false);
    } catch (err) {
      onError(String(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("dialogs.industry.childParallel.title")}
      subtitle={planId ? `#${planId} ${planName ?? ""}` : undefined}
      width={840}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>{t("dialogs.industry.childParallel.cancel")}</RhineButton>
          <RhineButton
            variant="primary"
            disabled={saving || loading || !canAccept || rows.length === 0}
            onClick={() => void handleSave()}
          >
            {saving ? t("dialogs.industry.childParallel.saving") : t("dialogs.industry.childParallel.save")}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="text-[11px] text-[var(--text-secondary)]">
          {t("dialogs.industry.childParallel.description")}
        </div>
        {rows.length === 0 && !loading ? (
          <div className="py-10 text-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
            {t("dialogs.industry.childParallel.empty")}
          </div>
        ) : (
          <div className="max-h-[52vh] overflow-auto border border-[var(--border)] rounded-[2px]">
            <table className="w-full text-left border-collapse text-[12px]">
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  <th className="px-2 py-1.5">{t("dialogs.industry.childParallel.headers.child")}</th>
                  <th className="px-2 py-1.5 text-right w-20">{t("dialogs.industry.childParallel.headers.totalDemand")}</th>
                  <th className="px-2 py-1.5 text-right w-20">{t("dialogs.industry.childParallel.headers.totalOutput")}</th>
                  <th className="px-2 py-1.5 text-center w-24">{t("dialogs.industry.childParallel.headers.parallels")}</th>
                  <th className="px-2 py-1.5 text-right w-20">{t("dialogs.industry.childParallel.headers.runsPerLine")}</th>
                  <th className="px-2 py-1.5">{t("dialogs.industry.childParallel.headers.checkStatus")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]/40">
                {rows.map((r) => (
                  <tr key={r.plan_id} className={r.locked ? "bg-[var(--bg-surface)]/70" : "hover:bg-[var(--bg-hover)]/40"}>
                    <td className="px-2 py-1.5 text-[var(--text-bright)]">
                      {r.name}
                      {r.duration && <span className="ml-1 text-[10px] text-[var(--text-secondary)]">({r.duration})</span>}
                    </td>
                    <td className="px-2 py-1.5 text-right font-mono">{fmtNum(r.demand)}</td>
                    <td className="px-2 py-1.5 text-right font-mono">{fmtNum(r.output)}</td>
                    <td className="px-2 py-1.5 text-center">
                      <input
                        type="number"
                        min={1}
                        max={1000}
                        disabled={r.locked}
                        value={overrides[r.plan_id] ?? r.parallels}
                        onChange={(e) => handleParChange(r.plan_id, Number(e.target.value))}
                        className="w-20 h-6 px-1.5 text-right font-mono bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] disabled:opacity-45"
                      />
                    </td>
                    <td className="px-2 py-1.5 text-right font-mono text-[var(--text-secondary)]">{fmtNum(r.runs)}</td>
                    <td
                      className={`px-2 py-1.5 text-[11px] ${
                        r.check_token === "ACCENT_RED" ? "text-[var(--accent-red)]" : "text-[var(--accent-green)]"
                      }`}
                    >
                      {r.check}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </RhineDialog>
  );
};
