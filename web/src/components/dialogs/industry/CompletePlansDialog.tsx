/** 下线完成确认弹窗（CompletePlansDialog）。 */

import React, { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiSend } from "../../../lib/api";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineBadge, RhineButton } from "../../ui/RhineControls";
import {
  InventionOutcomeDialog,
  InventionOutcomeListDialog,
  type InventionListRow,
  type InventionOutcomeResult,
} from "../ExtendedDialogs";
import { getHangarDisplayLabel, type HangarOption } from "../StorageDialogs";
import { ACTIVITY_LABELS } from "./constants";
import type { IndustryPlanRow } from "./types";

interface PreflightPlanItem {
  plan_id: number;
  name: string;
  status: string;
  activity: string;
  deposit_hangar_id?: number | null;
  bp_short?: string | null;
  needs_invention_outcome?: boolean;
  invention?: {
    plan_id?: number;
    planId?: number;
    name?: string;
    product_name?: string;
    attempts?: number;
    decryptor?: string;
    runs_per_bpc?: number;
    runsPerBpc?: number;
    default_successes?: number;
    defaultSuccesses?: number;
  } | null;
}

interface PreflightResp {
  plans?: PreflightPlanItem[];
  count?: number;
  shortfalls?: { plan_id: number; name: string; reason: string }[];
  has_bp_short?: boolean;
  inventions?: Record<string, unknown>[];
  has_pending_inventions?: boolean;
  hangars?: HangarOption[];
  default_deposit_hangar_id?: number | null;
}

interface CompletePlansDialogProps {
  open: boolean;
  plans: IndustryPlanRow[];
  onOpenChange: (open: boolean) => void;
  onCompleted: (summary: string) => void;
  onError?: (title: string, detail: string) => void;
}

export const CompletePlansDialog: React.FC<CompletePlansDialogProps> = ({
  open,
  plans,
  onOpenChange,
  onCompleted,
  onError,
}) => {
  const { t } = useTranslation();
  const [loading, setLoading] = useState(false);
  const [preflight, setPreflight] = useState<PreflightResp | null>(null);
  const [rowHangars, setRowHangars] = useState<Record<number, number | "">>({});
  const [allowBpShort, setAllowBpShort] = useState(false);
  const [outcomes, setOutcomes] = useState<Record<number, InventionOutcomeResult>>({});
  const [outcomeListOpen, setOutcomeListOpen] = useState(false);
  const [outcomeSingleOpen, setOutcomeSingleOpen] = useState(false);
  const [pendingSubmitAfterOutcome, setPendingSubmitAfterOutcome] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const onErrorRef = useRef(onError);
  onErrorRef.current = onError;
  const tRef = useRef(t);
  tRef.current = t;
  const planIdsKey = plans.map((p) => p.id).join(",");

  useEffect(() => {
    if (!open || !planIdsKey) return;
    let cancelled = false;
    setLoading(true);
    setAllowBpShort(false);
    setOutcomes({});
    setPendingSubmitAfterOutcome(false);
    void apiSend<PreflightResp>("POST", "/api/industry/plans/complete-preflight", {
      plan_ids: planIdsKey.split(",").map(Number),
    })
      .then((res) => {
        if (cancelled) return;
        setPreflight(res);
        const defHid = res.default_deposit_hangar_id ?? "";
        const map: Record<number, number | ""> = {};
        for (const item of res.plans ?? []) {
          map[item.plan_id] = item.deposit_hangar_id ?? defHid;
        }
        setRowHangars(map);
      })
      .catch((err) => {
        if (cancelled) return;
        onErrorRef.current?.(tRef.current("dialogs.industry.completePlans.error.preflightFailed"), String(err));
        setPreflight(null);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, planIdsKey]);

  const preflightItems = preflight?.plans ?? [];
  const hangars = preflight?.hangars ?? [];
  const shortfalls = preflight?.shortfalls ?? [];

  const inventionListRows: InventionListRow[] = useMemo(() => {
    const rows: InventionListRow[] = [];
    for (const item of preflightItems) {
      if (!item.needs_invention_outcome) continue;
      const inv = item.invention;
      const matchedPlan = plans.find((p) => p.id === item.plan_id);
      const fallbackAttempts = Math.max(
        1,
        Number(matchedPlan?.runs ?? 1) * Math.max(1, Number(matchedPlan?.parallels ?? 1))
      );
      rows.push({
        planId: item.plan_id,
        name: String(inv?.name ?? inv?.product_name ?? item.name),
        attempts: Math.max(1, Number(inv?.attempts ?? fallbackAttempts)),
        decryptor: inv?.decryptor ? String(inv.decryptor) : undefined,
        runsPerBpc: Math.max(1, Number(inv?.runs_per_bpc ?? inv?.runsPerBpc ?? 1)),
        defaultSuccesses:
          inv?.default_successes ?? inv?.defaultSuccesses ?? undefined,
      });
    }
    return rows;
  }, [preflightItems, plans]);

  const singleInvPlan = useMemo(() => {
    if (inventionListRows.length !== 1) return null;
    const row = inventionListRows[0];
    const p = plans.find((x) => x.id === row.planId);
    return {
      id: row.planId,
      product_name: row.name,
      runs: row.attempts,
      parallels: 1,
      me: p?.me_level ?? p?.me ?? 2,
      te: p?.te_level ?? p?.te ?? 4,
    };
  }, [inventionListRows, plans]);

  const missingOutcomeCount = inventionListRows.filter((r) => !(r.planId in outcomes)).length;

  const submitBatch = async (finalOutcomes: Record<number, InventionOutcomeResult>) => {
    if (plans.length === 0) return;
    setSubmitting(true);
    try {
      const items = (preflightItems.length > 0 ? preflightItems : plans.map((p) => ({ plan_id: p.id }))).map((it) => ({
        plan_id: it.plan_id,
        deposit_hangar_id: rowHangars[it.plan_id] ? Number(rowHangars[it.plan_id]) : null,
      }));
      const outcomesPayload: Record<string, { actual_bpc_count: number; actual_output_runs: number }> = {};
      for (const [k, v] of Object.entries(finalOutcomes)) {
        outcomesPayload[String(k)] = {
          actual_bpc_count: v.actualBpcCount,
          actual_output_runs: v.actualOutputRuns,
        };
      }
      const res = await apiSend<{
        ok?: boolean;
        completed?: number;
        deposited?: number;
        failed?: unknown[];
        notices?: string[];
      }>("POST", "/api/industry/plans/complete-batch", {
        items,
        default_deposit_hangar_id: preflight?.default_deposit_hangar_id ?? undefined,
        allow_bp_short: allowBpShort,
        outcomes: outcomesPayload,
      });
      if (Array.isArray(res.failed) && res.failed.length > 0) {
        onError?.(
          t("dialogs.industry.completePlans.error.partialFailed"),
          res.failed.map((f) => (typeof f === "string" ? f : JSON.stringify(f))).join(" | ")
        );
      }
      const msg = t("dialogs.industry.completePlans.completedMsg", {
        completed: Number(res.completed ?? 0),
        total: plans.length,
        deposited: Number(res.deposited ?? 0),
      });
      onCompleted(msg);
      onOpenChange(false);
    } catch (err) {
      onError?.(t("dialogs.industry.completePlans.error.batchFailed"), String(err));
    } finally {
      setSubmitting(false);
    }
  };

  const handleConfirm = () => {
    if (inventionListRows.length > 0 && missingOutcomeCount > 0) {
      setPendingSubmitAfterOutcome(true);
      if (inventionListRows.length === 1) setOutcomeSingleOpen(true);
      else setOutcomeListOpen(true);
      return;
    }
    void submitBatch(outcomes);
  };

  const setAllHangars = (hid: number | "") => {
    setRowHangars((prev) => {
      const next: Record<number, number | ""> = { ...prev };
      for (const it of preflightItems) next[it.plan_id] = hid;
      return next;
    });
  };

  return (
    <>
      <RhineDialog
        open={open}
        onOpenChange={onOpenChange}
        title={t("dialogs.industry.completePlans.title")}
        subtitle={t("dialogs.industry.completePlans.subtitle", { count: plans.length })}
        width={740}
        footer={
          <div className="flex items-center justify-between w-full gap-2 flex-wrap">
            <div className="flex items-center gap-2">
              {inventionListRows.length > 0 && (
                <RhineButton
                  size="compact"
                  onClick={() => {
                    setPendingSubmitAfterOutcome(false);
                    if (inventionListRows.length === 1) setOutcomeSingleOpen(true);
                    else setOutcomeListOpen(true);
                  }}
                >
                  {missingOutcomeCount > 0
                    ? t("dialogs.industry.completePlans.backfillWithCount", { count: missingOutcomeCount })
                    : t("dialogs.industry.completePlans.editBackfill")}
                </RhineButton>
              )}
            </div>
            <div className="flex items-center gap-2">
              <RhineButton onClick={() => onOpenChange(false)}>{t("dialogs.industry.completePlans.cancel")}</RhineButton>
              <RhineButton
                variant="primary"
                disabled={submitting || loading || plans.length === 0}
                onClick={handleConfirm}
              >
                {submitting
                  ? t("dialogs.industry.completePlans.submitting")
                  : missingOutcomeCount > 0
                  ? t("dialogs.industry.completePlans.backfillAndComplete")
                  : t("dialogs.industry.completePlans.confirm")}
              </RhineButton>
            </div>
          </div>
        }
      >
        <div className="space-y-3 text-[12px]">
          {loading ? (
            <div className="py-10 text-center text-[var(--text-secondary)]">
              {t("dialogs.industry.completePlans.loading")}
            </div>
          ) : (
            <>
              {preflight?.has_bp_short && (
                <div className="p-2.5 bg-[var(--accent-red)]/10 border border-[var(--accent-red)]/40 rounded-[2px] space-y-1 text-[11px] text-[var(--accent-red)]">
                  <div className="font-semibold">
                    {t("dialogs.industry.completePlans.shortfallWarning", { count: shortfalls.length })}
                  </div>
                  <div className="max-h-20 overflow-auto space-y-0.5">
                    {shortfalls.map((s) => (
                      <div key={s.plan_id}>
                        {t("dialogs.industry.completePlans.shortfallRow", {
                          id: s.plan_id,
                          name: s.name,
                          reason: s.reason,
                        })}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="max-h-60 overflow-auto border border-[var(--border)] rounded-[2px]">
                <table className="w-full text-left border-collapse text-[12px]">
                  <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                    <tr>
                      <th className="px-2.5 py-1.5">{t("dialogs.industry.completePlans.headers.plan")}</th>
                      <th className="px-2 py-1.5 w-20">{t("dialogs.industry.completePlans.headers.activity")}</th>
                      <th className="px-2 py-1.5 w-36">{t("dialogs.industry.completePlans.headers.preflightStatus")}</th>
                      <th className="px-2 py-1.5 w-52">{t("dialogs.industry.completePlans.headers.depositHangar")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]/50">
                    {(preflightItems.length > 0
                      ? preflightItems
                      : plans.map((p) => ({
                          plan_id: p.id,
                          name: p.product_name ?? p.bp_name ?? `#${p.id}`,
                          status: p.status ?? "",
                          activity: p.activity ?? "manufacturing",
                          deposit_hangar_id: p.deposit_hangar_id ?? null,
                          bp_short: null,
                          needs_invention_outcome: false,
                        }))
                    ).map((it) => {
                      const invFilled = outcomes[it.plan_id];
                      return (
                        <tr key={it.plan_id} className="hover:bg-[var(--bg-hover)]/30">
                          <td className="px-2.5 py-1.5 text-[var(--text-primary)] truncate max-w-[220px]" title={it.name}>
                            #{it.plan_id} {it.name}
                          </td>
                          <td className="px-2 py-1.5 text-[var(--text-secondary)]">
                            {ACTIVITY_LABELS[it.activity] ?? it.activity}
                          </td>
                          <td className="px-2 py-1.5">
                            <div className="flex items-center gap-1 flex-wrap">
                              {it.bp_short ? (
                                <RhineBadge tone="red">{t("dialogs.industry.completePlans.badge.missingBp")}</RhineBadge>
                              ) : (
                                <RhineBadge tone="green">{t("dialogs.industry.completePlans.badge.ready")}</RhineBadge>
                              )}
                              {it.needs_invention_outcome && (
                                <RhineBadge tone={invFilled ? "cyan" : "yellow"}>
                                  {invFilled
                                    ? t("dialogs.industry.completePlans.badge.filled", { count: invFilled.actualBpcCount })
                                    : t("dialogs.industry.completePlans.badge.pendingInvention")}
                                </RhineBadge>
                              )}
                            </div>
                          </td>
                          <td className="px-2 py-1.5">
                            <select
                              value={rowHangars[it.plan_id] ?? ""}
                              onChange={(e) =>
                                setRowHangars((prev) => ({
                                  ...prev,
                                  [it.plan_id]: e.target.value ? Number(e.target.value) : "",
                                }))
                              }
                              className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
                            >
                              <option value="">{t("dialogs.industry.completePlans.defaultDepositHangar")}</option>
                              {hangars.map((h) => (
                                <option key={h.id} value={h.id}>
                                  {getHangarDisplayLabel(h)}
                                </option>
                              ))}
                            </select>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {hangars.length > 0 && (
                <div className="flex items-center gap-2 text-[var(--text-secondary)]">
                  <span className="shrink-0">{t("dialogs.industry.completePlans.setAll")}</span>
                  <select
                    defaultValue=""
                    onChange={(e) => {
                      if (!e.target.value) return;
                      setAllHangars(Number(e.target.value));
                    }}
                    className="h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
                  >
                    <option value="">{t("dialogs.industry.completePlans.chooseHangar")}</option>
                    {hangars.map((h) => (
                      <option key={h.id} value={h.id}>
                        {getHangarDisplayLabel(h)}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <label className="flex items-center gap-2 text-[var(--text-secondary)] cursor-pointer">
                <input
                  type="checkbox"
                  checked={allowBpShort}
                  onChange={(e) => setAllowBpShort(e.target.checked)}
                  className="accent-[var(--primary)]"
                />
                {t("dialogs.industry.completePlans.allowBpShort")}
              </label>
            </>
          )}
        </div>
      </RhineDialog>

      <InventionOutcomeDialog
        open={outcomeSingleOpen}
        plan={singleInvPlan}
        deferSubmit={true}
        onOpenChange={setOutcomeSingleOpen}
        onError={(m) => onError?.(t("dialogs.industry.completePlans.error.inventionBackfill"), m)}
        onCompleted={(res) => {
          if (!res) return;
          const next = { ...outcomes, [res.planId]: res };
          setOutcomes(next);
          if (pendingSubmitAfterOutcome) {
            setPendingSubmitAfterOutcome(false);
            void submitBatch(next);
          }
        }}
      />

      <InventionOutcomeListDialog
        open={outcomeListOpen}
        rows={inventionListRows}
        onOpenChange={setOutcomeListOpen}
        onConfirm={(results) => {
          const next = { ...outcomes };
          for (const r of results) next[r.planId] = r;
          setOutcomes(next);
          if (pendingSubmitAfterOutcome) {
            setPendingSubmitAfterOutcome(false);
            void submitBatch(next);
          }
        }}
      />
    </>
  );
};
