/**
 * ManufacturableWindow pure helpers and plan-submission actions (zero hardcoded CJK).
 */

import type { TFunction } from "i18next";
import { apiSend, fmtNum } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import { useOnboardingStore } from "../../../stores/useOnboardingStore";
import { DASH, calcRunsForDuration } from "./mfgModel";
import type { MfgAddPlanTarget, MfgBatchAddPlanTarget, MfgRow } from "./types";

type ToastFn = (title: string, message: string, level: "success" | "warning" | "error" | "info") => void;
type TranslateFn = TFunction;

/** Format one manufacturable row as tab-separated values and copy it to the clipboard. */
export function copyMfgRowTsv(row: MfgRow, t: TranslateFn, pushToast: ToastFn): void {
  const parts = [
    String(row.type_id),
    row.zh_name || "",
    row.en_name || "",
    row.buy_price !== null ? String(row.buy_price) : DASH,
    row.sell_price !== null ? String(row.sell_price) : DASH,
    row.cost_per_unit !== null ? String(row.cost_per_unit) : DASH,
    row.profit_per_unit !== null ? String(row.profit_per_unit) : DASH,
    row.daily_profit !== null && row.daily_profit !== undefined ? String(row.daily_profit) : DASH,
    row.isk_per_hour !== null && row.isk_per_hour !== undefined ? String(row.isk_per_hour) : DASH,
    fmtNum(row.runs_per_day, 2),
    row.daily_order_count !== null ? String(row.daily_order_count) : DASH,
    row.daily_volume !== null ? String(row.daily_volume) : DASH,
    row.status_text || "",
    row.margin_pct !== null ? `${row.margin_pct.toFixed(1)}%` : DASH,
  ];
  void copyToClipboard(parts.join("\t"));
  pushToast(t("windows.commerce.mfg.toast.rowCopied"), row.zh_name || row.en_name, "success");
}

/** Submit a research/copying/invention plan for a single manufacturable row. */
export async function submitMfgResearchPlan(
  row: MfgRow,
  activity: "copying" | "invention" | "research_material",
  ctx: { charName: string; hub: string; t: TranslateFn; pushToast: ToastFn; onPlansAdded?: () => void }
): Promise<void> {
  const label = row.zh_name || row.en_name || String(row.type_id);
  const kindLabel =
    activity === "copying"
      ? ctx.t("windows.commerce.mfg.planKind.copying")
      : activity === "invention"
      ? ctx.t("windows.commerce.mfg.planKind.invention")
      : ctx.t("windows.commerce.mfg.planKind.research");
  try {
    await apiSend("POST", "/api/industry/plans", {
      product_type_id: row.type_id,
      product_name: label,
      activity,
      runs: 1,
      parallels: 1,
      char_name: ctx.charName,
      mat_hub: ctx.hub,
      sell_hub: ctx.hub,
    });
    ctx.pushToast(ctx.t("windows.commerce.mfg.toast.addedToPlan", { kind: kindLabel }), label, "success");
    ctx.onPlansAdded?.();
  } catch (err) {
    ctx.pushToast(ctx.t("windows.commerce.mfg.toast.addToPlanFailed", { kind: kindLabel }), String(err), "error");
  }
}

/** Submit a single manufacturing plan created from the add-plan dialog. */
export async function submitMfgSinglePlan(
  target: MfgAddPlanTarget,
  ctx: {
    charName: string;
    hub: string;
    t: TranslateFn;
    pushToast: ToastFn;
    onDone: () => void;
    onPlansAdded?: () => void;
  }
): Promise<void> {
  const { row, runs, parallels, me, te, planMode, targetHours, rounding, queryBpTe } = target;
  const finalRuns =
    planMode === "duration"
      ? calcRunsForDuration(row.runs_per_day, targetHours ?? 24, queryBpTe ?? te, te, rounding ?? "floor").runs
      : Math.max(1, runs);
  const label = row.zh_name || row.en_name || String(row.type_id);
  try {
    await apiSend("POST", "/api/industry/plans", {
      product_type_id: row.type_id,
      product_name: label,
      activity: "manufacturing",
      runs: Math.max(1, finalRuns),
      parallels: Math.max(1, parallels),
      me_level: Math.max(0, Math.min(10, me)),
      te_level: Math.max(0, Math.min(20, te)),
      char_name: ctx.charName,
      mat_hub: ctx.hub,
      sell_hub: ctx.hub,
    });
    ctx.onDone();
    ctx.pushToast(ctx.t("windows.commerce.mfg.toast.addedToManufacturing"), label, "success");
    ctx.onPlansAdded?.();
  } catch (err) {
    ctx.pushToast(ctx.t("windows.commerce.mfg.toast.addToManufacturingFailed"), String(err), "error");
  }
}

/** Submit a batch of manufacturing plans for the currently selected rows. */
export async function submitMfgBatchPlans(
  target: MfgBatchAddPlanTarget,
  ctx: {
    charName: string;
    hub: string;
    t: TranslateFn;
    pushToast: ToastFn;
    onDone: () => void;
    onPlansAdded?: () => void;
  }
): Promise<void> {
  const { rows: chosen, runs, parallels, me, te, planMode, targetHours, rounding, queryBpTe } = target;
  const results = await Promise.allSettled(
    chosen.map((row) => {
      const finalRuns =
        planMode === "duration"
          ? calcRunsForDuration(row.runs_per_day, targetHours ?? 24, queryBpTe ?? te, te, rounding ?? "floor").runs
          : Math.max(1, runs);
      return apiSend("POST", "/api/industry/plans", {
        product_type_id: row.type_id,
        product_name: row.zh_name || row.en_name || String(row.type_id),
        activity: "manufacturing",
        runs: Math.max(1, finalRuns),
        parallels: Math.max(1, parallels),
        me_level: Math.max(0, Math.min(10, me)),
        te_level: Math.max(0, Math.min(20, te)),
        char_name: ctx.charName,
        mat_hub: ctx.hub,
        sell_hub: ctx.hub,
      });
    })
  );
  const okCount = results.filter((r) => r.status === "fulfilled").length;
  const failedCount = results.length - okCount;
  ctx.onDone();
  if (failedCount === 0) {
    ctx.pushToast(
      ctx.t("windows.commerce.mfg.toast.batchAdded"),
      ctx.t("windows.commerce.mfg.toast.batchAddedMsg", { ok: okCount }),
      "success"
    );
  } else {
    ctx.pushToast(
      ctx.t("windows.commerce.mfg.toast.batchAdded"),
      ctx.t("windows.commerce.mfg.toast.batchPartialMsg", { ok: okCount, failed: failedCount }),
      okCount > 0 ? "warning" : "error"
    );
  }
  if (okCount > 0) {
    useOnboardingStore.getState().markStepCompleted("first_action");
    ctx.onPlansAdded?.();
  }
}
