/** T2 发明结果结算弹窗（单条版），负责发明结果回填、BPC 入库与下游制造计划创建。 */

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { RhineBadge, RhineButton, RhineInput } from "../../ui/RhineControls";
import { RhineDialog } from "../../ui/RhineDialog";
import type { SimplePlanRow } from "../AdvancedDialogs";
import { getHangarDisplayLabel } from "../StorageDialogs";
import type { HangarRow } from "./types";

/* ============================================================================
 * 1. T2 发明结果结算弹窗 (InventionOutcomeDialog — 单条版)
 * ========================================================================== */
export interface InventionOutcomeResult {
  planId: number;
  successes: number;
  runsPerBpc: number;
  actualBpcCount: number;
  actualOutputRuns: number;
}

export const InventionOutcomeDialog: React.FC<{
  open: boolean;
  plan: SimplePlanRow | null;
  onOpenChange: (o: boolean) => void;
  onCompleted: (result?: InventionOutcomeResult) => void;
  onError: (msg: string) => void;
  /** 若提供，则只回传回填结果而不直接调用后端 complete 接口（供 CompletePlansDialog 联动） */
  deferSubmit?: boolean;
}> = ({ open, plan, onOpenChange, onCompleted, onError, deferSubmit = false }) => {
  const { t } = useTranslation();
  const [hangars, setHangars] = useState<HangarRow[]>([]);
  const [hangarId, setHangarId] = useState<number>(1);
  const [successes, setSuccesses] = useState<number>(1);
  const [runsPerBpc, setRunsPerBpc] = useState<number>(1);
  const [expectedRate, setExpectedRate] = useState<number>(0.34);
  const [me, setMe] = useState<number>(2);
  const [te, setTe] = useState<number>(4);
  const [costPerRun, setCostPerRun] = useState<number>(0);
  const [markComplete, setMarkComplete] = useState<boolean>(true);
  const [createMfgPlan, setCreateMfgPlan] = useState<boolean>(false);
  const [downstreamProdId, setDownstreamProdId] = useState<number>(0);
  const [downstreamProdName, setDownstreamProdName] = useState<string>("");
  const [saving, setSaving] = useState(false);

  const attempts = Math.max(1, Number(plan?.runs ?? 1) * Math.max(1, Number(plan?.parallels ?? 1)));

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    if (!deferSubmit) {
      void apiGet<{ items?: HangarRow[] }>("/api/inventory/hangars")
        .then((r) => {
          if (cancelled) return;
          const list = Array.isArray(r.items) ? r.items : [];
          setHangars(list);
          if (list.length > 0) setHangarId(list[0].id);
        })
        .catch(() => {
          if (!cancelled) setHangars([]);
        });
    }
    if (plan) {
      setExpectedRate(0.34);
      setSuccesses(Math.min(attempts, Math.max(1, Math.round(attempts * 0.34))));
      setRunsPerBpc(1);
      setMe(Number(plan.me ?? 2));
      setTe(Number(plan.te ?? 4));
      setCostPerRun(0);
      setCreateMfgPlan(false);
      setDownstreamProdId(0);
      setDownstreamProdName("");
      if (!deferSubmit) {
        void apiGet<{
          unit_research_cost?: number;
          breakdown?: Record<string, unknown>;
        }>(`/api/industry/plans/${plan.id}/cost-breakdown`)
          .then((res) => {
            if (cancelled) return;
            const bd = (res.breakdown ?? {}) as Record<string, unknown>;
            const realRate = Number(bd.success_rate ?? 0);
            const realRunsPer = Number(bd.runs_per_bpc ?? 0);
            const realMe = bd.output_me !== undefined ? Number(bd.output_me) : Number(plan.me ?? 2);
            const realTe = bd.output_te !== undefined ? Number(bd.output_te) : Number(plan.te ?? 4);
            const realCost = Number(res.unit_research_cost ?? bd.bpc_unit_cost ?? 0);
            if (realRate > 0) {
              setExpectedRate(realRate);
              setSuccesses(Math.min(attempts, Math.max(0, Math.round(attempts * realRate))));
            }
            if (realRunsPer > 0) setRunsPerBpc(realRunsPer);
            setMe(Math.min(10, Math.max(0, realMe)));
            setTe(Math.min(20, Math.max(0, realTe)));
            if (realCost > 0) setCostPerRun(Math.round(realCost));
            setDownstreamProdId(Number(bd.downstream_product_type_id ?? 0));
            setDownstreamProdName(String(bd.downstream_product_name ?? ""));
          })
          .catch(() => undefined);
      }
    }
    return () => {
      cancelled = true;
    };
  }, [open, plan, deferSubmit, attempts]);

  const actualRuns = successes * runsPerBpc;
  const expected = attempts * expectedRate;
  const hintText =
    successes === 0
      ? t("dialogs.extended.inventionOutcome.hintZero")
      : Math.abs(successes - expected) > Math.max(2, attempts * 0.3)
      ? t("dialogs.extended.inventionOutcome.hintLargeGap", {
          successes,
          expected: expected.toFixed(1),
          rate: (expectedRate * 100).toFixed(1),
        })
      : t("dialogs.extended.inventionOutcome.hintExpected", {
          rate: (expectedRate * 100).toFixed(1),
          expected: expected.toFixed(1),
        });

  const handleSubmit = async () => {
    if (!plan) return;
    const resObj: InventionOutcomeResult = {
      planId: plan.id,
      successes,
      runsPerBpc,
      actualBpcCount: successes,
      actualOutputRuns: actualRuns,
    };
    if (deferSubmit) {
      onCompleted(resObj);
      onOpenChange(false);
      return;
    }
    setSaving(true);
    try {
      if (successes > 0 && plan.product_type_id) {
        await apiSend("POST", "/api/inventory/blueprints", {
          hangar_id: hangarId,
          blueprint_type_id: plan.product_type_id,
          is_bpo: false,
          me_level: me,
          te_level: te,
          runs: Math.max(1, runsPerBpc),
          quantity: successes,
          cost_per_run: Math.max(0, costPerRun),
          notes: t("dialogs.extended.inventionOutcome.noteSettlement", { id: plan.id }),
        });
      }
      if (markComplete) {
        await apiSend("POST", `/api/industry/plans/${plan.id}/status`, {
          action: "complete",
          actual_output_runs: actualRuns,
          actual_bpc_count: successes,
        });
      }
      if (createMfgPlan && successes > 0 && downstreamProdId > 0) {
        await apiSend("POST", "/api/industry/plans", {
          product_type_id: downstreamProdId,
          product_name: downstreamProdName || String(downstreamProdId),
          blueprint_type_id: plan.product_type_id,
          activity: "manufacturing",
          runs: Math.max(1, runsPerBpc),
          parallels: Math.max(1, successes),
          me_level: me,
          te_level: te,
          notes: t("dialogs.extended.inventionOutcome.noteCreatedFromPlan", { id: plan.id }),
        });
      }
      onCompleted(resObj);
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
      title={t("dialogs.extended.inventionOutcome.title")}
      subtitle={
        plan
          ? t("dialogs.extended.inventionOutcome.subtitle", {
              name: plan.product_name ?? plan.blueprint_name ?? `#${plan.id}`,
              count: attempts,
            })
          : ""
      }
      width={580}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>
            {t("dialogs.extended.inventionOutcome.cancel")}
          </RhineButton>
          <RhineButton variant="default" onClick={() => setSuccesses(0)}>
            {t("dialogs.extended.inventionOutcome.inventionFailed")}
          </RhineButton>
          <RhineButton variant="primary" disabled={saving || !plan} onClick={() => void handleSubmit()}>
            {saving
              ? t("dialogs.extended.inventionOutcome.saving")
              : t("dialogs.extended.inventionOutcome.confirm")}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="p-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] flex items-center justify-between gap-2 flex-wrap">
          <span className="text-[var(--text-secondary)]">
            {t("dialogs.extended.inventionOutcome.rateAndRunsLabel")}
          </span>
          <RhineBadge tone={successes > 0 ? "green" : "yellow"}>
            {t("dialogs.extended.inventionOutcome.rateBadge", {
              rate: ((successes / attempts) * 100).toFixed(1),
              runs: actualRuns,
            })}
          </RhineBadge>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          <RhineInput
            label={t("dialogs.extended.inventionOutcome.successfulJobsLabel", { attempts })}
            type="number"
            min={0}
            max={attempts}
            value={successes}
            onChange={(e) => setSuccesses(Math.min(attempts, Math.max(0, Number(e.target.value) || 0)))}
            className="w-24"
          />
          <RhineInput
            label={t("dialogs.extended.inventionOutcome.runsPerBpcLabel")}
            type="number"
            min={1}
            value={runsPerBpc}
            onChange={(e) => setRunsPerBpc(Math.max(1, Number(e.target.value) || 1))}
            className="w-24"
          />
          {!deferSubmit && (
            <>
              <RhineInput
                label={t("dialogs.extended.inventionOutcome.outputMeLabel")}
                type="number"
                min={0}
                max={10}
                value={me}
                onChange={(e) => setMe(Math.min(10, Math.max(0, Number(e.target.value) || 0)))}
                className="w-20"
              />
              <RhineInput
                label={t("dialogs.extended.inventionOutcome.outputTeLabel")}
                type="number"
                min={0}
                max={20}
                value={te}
                onChange={(e) => setTe(Math.min(20, Math.max(0, Number(e.target.value) || 0)))}
                className="w-20"
              />
              <RhineInput
                label={t("dialogs.extended.inventionOutcome.costPerRunLabel")}
                type="number"
                min={0}
                value={costPerRun}
                onChange={(e) => setCostPerRun(Math.max(0, Number(e.target.value) || 0))}
                className="w-28"
              />
              <label className="flex items-center gap-2 text-[12px]">
                <span className="text-[var(--text-secondary)] shrink-0">
                  {t("dialogs.extended.inventionOutcome.hangarLabel")}
                </span>
                <select
                  value={hangarId}
                  onChange={(e) => setHangarId(Number(e.target.value))}
                  className="flex-1 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
                >
                  {hangars.map((h) => (
                    <option key={h.id} value={h.id}>
                      {getHangarDisplayLabel(h)}
                    </option>
                  ))}
                </select>
              </label>
            </>
          )}
        </div>

        <div className="text-[11px] text-[var(--accent-yellow)]">{hintText}</div>

        {!deferSubmit && (
          <div className="space-y-1.5 pt-1">
            <label className="flex items-center gap-2 text-[12px] cursor-pointer">
              <input
                type="checkbox"
                checked={markComplete}
                onChange={(e) => setMarkComplete(e.target.checked)}
                className="accent-[var(--primary)]"
              />
              <span className="text-[var(--text-primary)]">
                {t("dialogs.extended.inventionOutcome.markComplete")}
              </span>
            </label>
            {successes > 0 && downstreamProdId > 0 && (
              <label className="flex items-center gap-2 text-[12px] cursor-pointer">
                <input
                  type="checkbox"
                  checked={createMfgPlan}
                  onChange={(e) => setCreateMfgPlan(e.target.checked)}
                  className="accent-[var(--accent-green)]"
                />
                <span className="text-[var(--accent-green)]">
                  {t("dialogs.extended.inventionOutcome.createManufacturingPlan", {
                    name: downstreamProdName,
                    successes,
                    runs: runsPerBpc,
                    me,
                    te,
                  })}
                </span>
              </label>
            )}
          </div>
        )}
      </div>
    </RhineDialog>
  );
};
