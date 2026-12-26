/** 批量设置并行产线弹窗。 */
import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiSend } from "../../../lib/api";
import { RhineButton, RhineInput } from "../../ui/RhineControls";
import { RhineDialog } from "../../ui/RhineDialog";
import type { SimplePlanRow } from "./shared";
export const ParallelSplitDialog: React.FC<{
  open: boolean;
  plans: SimplePlanRow[];
  onOpenChange: (o: boolean) => void;
  onApplied: () => void;
  onError: (msg: string) => void;
}> = ({ open, plans, onOpenChange, onApplied, onError }) => {
  const { t } = useTranslation();
  const [parallels, setParallels] = useState(2);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (open && plans.length === 1) {
      setParallels(Math.max(1, Number(plans[0].parallels ?? 1)));
    }
  }, [open, plans]);

  const apply = async () => {
    setSaving(true);
    try {
      for (const p of plans) {
        await apiSend("PATCH", `/api/industry/plans/${p.id}`, {
          parallels: Math.min(20, Math.max(1, Math.floor(parallels))),
        });
      }
      onApplied();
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
      title={t("dialogs.advanced.parallelSplit.title")}
      subtitle={t("dialogs.advanced.parallelSplit.subtitle", { count: plans.length })}
      width={620}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>
            {t("dialogs.advanced.parallelSplit.cancel")}
          </RhineButton>
          <RhineButton variant="primary" disabled={saving || plans.length === 0} onClick={() => void apply()}>
            {saving
              ? t("dialogs.advanced.parallelSplit.applying")
              : t("dialogs.advanced.parallelSplit.applyToPlans", { count: plans.length })}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="flex items-end gap-3">
          <RhineInput
            label={t("dialogs.advanced.parallelSplit.parallelsLabel")}
            type="number"
            min={1}
            max={20}
            value={parallels}
            onChange={(e) => setParallels(Math.min(20, Math.max(1, Number(e.target.value) || 1)))}
            className="w-44"
          />
          <div className="flex items-center gap-1 pb-0.5">
            {[1, 2, 4, 6, 8, 10].map((n) => (
              <RhineButton key={n} variant={parallels === n ? "primary" : "default"} onClick={() => setParallels(n)}>
                ×{n}
              </RhineButton>
            ))}
          </div>
        </div>
        <div className="max-h-56 overflow-auto border border-[var(--border)] rounded-[2px]">
          <table className="w-full text-left border-collapse text-[11px]">
            <thead className="bg-[var(--bg-surface)] text-[var(--text-secondary)] border-b border-[var(--border)]">
              <tr>
                <th className="px-2 py-1.5">{t("dialogs.advanced.parallelSplit.colPlan")}</th>
                <th className="px-2 py-1.5 text-right">{t("dialogs.advanced.parallelSplit.colTotalRuns")}</th>
                <th className="px-2 py-1.5 text-right">{t("dialogs.advanced.parallelSplit.colOldParallels")}</th>
                <th className="px-2 py-1.5 text-right">{t("dialogs.advanced.parallelSplit.colNewParallels")}</th>
              </tr>
            </thead>
            <tbody>
              {plans.map((p) => {
                const totalRuns = Math.max(1, Number(p.runs ?? 1));
                const perLine = Math.ceil(totalRuns / Math.max(1, parallels));
                return (
                  <tr key={p.id} className="border-b border-[var(--border)]/40">
                    <td className="px-2 py-1.5 text-[var(--text-bright)]">{p.product_name || p.blueprint_name || `#${p.id}`}</td>
                    <td className="px-2 py-1.5 text-right font-mono">{totalRuns}</td>
                    <td className="px-2 py-1.5 text-right font-mono text-[var(--text-secondary)]">{p.parallels ?? 1}</td>
                    <td className="px-2 py-1.5 text-right font-mono text-[var(--primary)]">
                      {t("dialogs.advanced.parallelSplit.newParallelSummary", {
                        parallels,
                        perLine,
                      })}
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
