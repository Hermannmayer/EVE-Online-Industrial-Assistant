/** 工业制造页的数据变更动作：新增/更新/删除计划、状态流转、批量工具与可开工填充。 */

import { useCallback, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";
import { toSimplePlan } from "../helpers";
import type { useIndustryDialogs } from "./useIndustryDialogs";
import type {
  EditingCell,
  ExtendedPlanRow,
  StartableItem,
  SuggestHit,
  ToastFn,
} from "../types";

interface Params {
  pushToast: ToastFn;
  loadPlans: (silent?: boolean) => void;
  loadBlueprintAuditSummary: () => void;
  loadStartable: (hidOverride?: number) => void;
  startableHangarId: number;
  startableItems: StartableItem[];
  plans: ExtendedPlanRow[];
  visibleRows: ExtendedPlanRow[];
  selectedIds: Set<number>;
  clearSelection: () => void;
  editingCell: EditingCell | null;
  setEditingCell: (value: EditingCell | null) => void;
  dialogs: ReturnType<typeof useIndustryDialogs>;
}

export function useIndustryActions({
  pushToast,
  loadPlans,
  loadBlueprintAuditSummary,
  loadStartable,
  startableHangarId,
  startableItems,
  plans,
  visibleRows,
  selectedIds,
  clearSelection,
  editingCell,
  setEditingCell,
  dialogs,
}: Params) {
  const { t } = useTranslation();
  const [quickQuery, setQuickQuery] = useState("");
  const [quickHits, setQuickHits] = useState<SuggestHit[]>([]);
  const [optimizingAll, setOptimizingAll] = useState(false);
  const quickAddingRef = useRef(false);
  const pasteAddingRef = useRef(false);
  const autoBindingRef = useRef(false);
  const autoAssigningRef = useRef(false);
  const inlineCommittingRef = useRef(false);

  const handleQuickAdd = async (nameOrHit: string | SuggestHit) => {
    if (quickAddingRef.current) return;
    quickAddingRef.current = true;
    try {
      let tid = 0;
      let label = "";
      if (typeof nameOrHit === "string") {
        const clean = nameOrHit.split(" (")[0].split("（")[0].trim();
        if (!clean) return;
        const hits = await apiGet<SuggestHit[]>(`/api/query/suggest?q=${encodeURIComponent(clean)}&limit=5`);
        if (!hits || hits.length === 0) {
          pushToast(t("industry.actions.notFound"), t("industry.actions.notFoundMsg", { name: clean }), "warning");
          return;
        }
        tid = hits[0].type_id;
        label = hits[0].zh_name || hits[0].en_name;
      } else {
        tid = nameOrHit.type_id;
        label = nameOrHit.zh_name || nameOrHit.en_name;
      }
      await apiSend("POST", "/api/industry/plans", {
        product_type_id: tid,
        product_name: label,
        runs: 1,
        parallels: 1,
      });
      setQuickHits([]);
      setQuickQuery("");
      pushToast(t("industry.actions.quickAddSuccess"), label, "success");
      loadPlans();
    } catch (err) {
      pushToast(t("industry.actions.addFailed"), String(err), "error");
    } finally {
      quickAddingRef.current = false;
    }
  };

  const suggestReqRef = useRef(0);
  const handleSuggestBlueprints = async (q: string) => {
    const reqId = ++suggestReqRef.current;
    if (!q.trim()) {
      setQuickHits((prev) => (prev.length === 0 ? prev : []));
      return;
    }
    const list = await apiGet<SuggestHit[]>(
      `/api/industry/blueprints/suggest?q=${encodeURIComponent(q)}&limit=10`
    ).catch(() => []);
    if (reqId !== suggestReqRef.current) return;
    setQuickHits(list || []);
  };

  const handlePasteAdd = async (raw: string) => {
    if (pasteAddingRef.current) return;
    const lines = raw
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean);
    if (lines.length === 0) return;
    pasteAddingRef.current = true;
    try {
      let added = 0;
      let skipped = 0;
      for (const line of lines) {
        const parts = line.split(/\t|\s{2,}/).map((p) => p.trim()).filter(Boolean);
        const name = parts[0] || "";
        const runsParsed = parts.length > 1 ? Number(parts[1].replace(/,/g, "")) : 1;
        const runs = Number.isFinite(runsParsed) && runsParsed > 0 ? Math.round(runsParsed) : 1;
        if (!name) continue;
        try {
          const hits = await apiGet<SuggestHit[]>(
            `/api/industry/blueprints/suggest?q=${encodeURIComponent(name)}&limit=3`
          );
          const best =
            hits.find((h) => h.zh_name === name || h.en_name === name) || hits[0];
          if (!best) {
            skipped += 1;
            continue;
          }
          await apiSend("POST", "/api/industry/plans", {
            product_type_id: best.type_id,
            product_name: best.zh_name || best.en_name,
            runs,
            parallels: 1,
          });
          added += 1;
        } catch {
          skipped += 1;
        }
      }
      setQuickQuery("");
      setQuickHits([]);
      pushToast(
        t("industry.actions.pasteDone"),
        `${t("industry.actions.pasteDoneMsg", { count: added })}${
          skipped > 0 ? t("industry.actions.pasteSkipped", { count: skipped }) : ""
        }`,
        added > 0 ? "success" : "warning"
      );
      if (added > 0) loadPlans();
    } finally {
      pasteAddingRef.current = false;
    }
  };

  const handlePatchPlan = async (planId: number, patch: Record<string, unknown>, toastTitle?: string): Promise<boolean> => {
    try {
      await apiSend("PATCH", `/api/industry/plans/${planId}`, patch);
      if (toastTitle) pushToast(toastTitle, `#${planId}`, "success");
      loadPlans(true);
      return true;
    } catch (err) {
      pushToast(t("industry.actions.updateFailed"), String(err), "error");
      return false;
    }
  };

  const handleBatchMaterialsReady = async (rows: ExtendedPlanRow[], ready: 0 | 1) => {
    const valid = rows.filter((r) => !r._synthetic && r.id > 0);
    if (valid.length === 0) return;
    try {
      await Promise.all(
        valid.map((r) => apiSend("PATCH", `/api/industry/plans/${r.id}`, { materials_ready: ready }))
      );
      pushToast(
        ready ? t("industry.actions.materialsReadyOn") : t("industry.actions.materialsReadyOff"),
        t("industry.actions.plansUpdatedMsg", { count: valid.length }),
        "success"
      );
      loadPlans(true);
    } catch (err) {
      pushToast(t("industry.actions.materialsFailed"), String(err), "error");
    }
  };

  const handleStatusAction = async (
    rows: ExtendedPlanRow[],
    action: "start" | "revert" | "reset_for_reuse",
    extra?: Record<string, unknown>
  ) => {
    const valid = rows.filter((r) => !r._synthetic && r.id > 0);
    if (valid.length === 0) return;
    let okCount = 0;
    let failMsg = "";
    for (const r of valid) {
      try {
        const res = await apiSend<{ ok?: boolean; message?: string; reason?: string }>(
          "POST",
          `/api/industry/plans/${r.id}/status`,
          { action, ...(extra ?? {}) }
        );
        if (res.ok) okCount += 1;
        else failMsg = res.message || res.reason || t("industry.actions.rejected");
      } catch (err) {
        failMsg = String(err);
      }
    }
    const label =
      action === "start"
        ? t("industry.actions.actionStart")
        : action === "revert"
        ? t("industry.actions.actionRevert")
        : t("industry.actions.actionReset");
    if (okCount > 0) {
      pushToast(
        label,
        t("industry.actions.statusSuccessMsg", { ok: okCount, total: valid.length }),
        okCount === valid.length ? "success" : "warning"
      );
      loadPlans();
    } else {
      pushToast(
        t("industry.actions.actionNotEffective", { label }),
        failMsg || t("industry.actions.statusFailed"),
        "warning"
      );
    }
  };

  const handleDelete = async (rows: ExtendedPlanRow[]) => {
    const valid = rows.filter((r) => !r._synthetic && r.id > 0);
    if (valid.length === 0) return;
    const desc =
      valid.length === 1
        ? `#${valid[0].id} (${valid[0].product_name ?? valid[0].bp_name ?? ""})`
        : t("industry.actions.deleteSelectedDesc", { count: valid.length });
    const ok = await useShellStore.getState().openConfirm({
      title: t("industry.actions.deleteTitle"),
      message: t("industry.actions.deleteMessage", { desc }),
      confirmText: t("industry.actions.deleteConfirm"),
      danger: true,
    });
    if (!ok) return;
    let removed = 0;
    let failed = 0;
    for (const r of valid) {
      try {
        const res = await apiSend<{ deleted_ids?: number[] }>("DELETE", `/api/industry/plans/${r.id}`);
        removed += res.deleted_ids?.length ?? 1;
      } catch (err) {
        failed += 1;
        pushToast(t("industry.actions.deleteFailed"), String(err), "error");
      }
    }
    if (failed === 0) {
      clearSelection();
    }
    if (removed > 0) {
      pushToast(t("industry.actions.deleted"), t("industry.actions.deletedMsg", { count: removed }), "success");
    }
    loadPlans();
  };

  const commitInlineEdit = async () => {
    if (!editingCell || inlineCommittingRef.current) return;
    const { planId, col, value } = editingCell;
    const field = col === 4 ? "notes" : col === 8 ? "char_name" : col === 13 ? "facility" : null;
    if (!field) {
      setEditingCell(null);
      return;
    }
    const target = plans.find((r) => !r._synthetic && r.id === planId);
    const prevValue = String((target as Record<string, unknown> | undefined)?.[field] ?? "");
    if (prevValue === value) {
      setEditingCell(null);
      return;
    }
    inlineCommittingRef.current = true;
    try {
      const ok = await handlePatchPlan(planId, { [field]: value });
      if (ok) setEditingCell(null);
    } finally {
      inlineCommittingRef.current = false;
    }
  };

  const handleToggleMaterialsReady = (p: ExtendedPlanRow) => {
    void handlePatchPlan(p.id, { materials_ready: p.materials_ready ? 0 : 1 });
  };

  const handleOptimizeAll = () => {
    setOptimizingAll(true);
    void apiSend<{
      ok: boolean;
      applied: number;
      unchanged: number;
      skipped_manual: number;
      split_children?: number;
    }>("POST", "/api/industry/plans/apply-optimal-all")
      .then((res) => {
        pushToast(
          t("industry.actions.optimizeDone"),
          t("industry.actions.optimizeDoneMsg", {
            applied: res.applied,
            unchanged: res.unchanged,
            skipped: res.skipped_manual,
            split: res.split_children
              ? ` · ${t("industry.actions.optimizeSplit", { count: res.split_children })}`
              : "",
          }),
          "success"
        );
        loadPlans(true);
        loadBlueprintAuditSummary();
      })
      .catch((err) => {
        pushToast(t("industry.actions.optimizeFailed"), String(err), "error");
      })
      .finally(() => setOptimizingAll(false));
  };

  const handleFillStartable = useCallback(
    async (it: StartableItem) => {
      try {
        const res = await apiSend("POST", "/api/industry/startable/fill", {
          hangar_id: startableHangarId || undefined,
          items: [
            {
              product_type_id: it.product_type_id,
              name: it.name,
              blueprint_type_id: it.blueprint_type_id,
              me_level: it.me_level,
              te_level: it.te_level,
              runs: Math.max(1, it.runs),
              parallels: 1,
            },
          ],
        });
        const r = res as { created?: number };
        pushToast(
          t("industry.dialogs.addedToPlan"),
          t("industry.actions.addedMsg", { name: it.name, runs: it.runs, count: r.created ?? 1 }),
          "success"
        );
        loadPlans(true);
      } catch (err) {
        pushToast(t("industry.actions.addToPlanFailed"), String(err), "error");
      }
    },
    [startableHangarId, pushToast, loadPlans, t]
  );

  const handleAutoBindAll = () => {
    if (autoBindingRef.current) return;
    autoBindingRef.current = true;
    void apiSend<{ ok: boolean; bound_plans: number; total_checked: number }>(
      "POST",
      "/api/industry/plans/auto-bind-all"
    )
      .then((res) => {
        pushToast(
          t("industry.actions.autoBindDone"),
          t("industry.actions.autoBindDoneMsg", { bound: res.bound_plans, checked: res.total_checked }),
          "success"
        );
        loadPlans(true);
      })
      .catch((err) => pushToast(t("industry.actions.autoBindFailed"), String(err), "error"))
      .finally(() => {
        autoBindingRef.current = false;
      });
  };

  const handleAutoAssignChars = () => {
    if (autoAssigningRef.current) return;
    autoAssigningRef.current = true;
    void apiSend<{ ok: boolean; assigned: number; overflow: number }>(
      "POST",
      "/api/industry/plans/auto-assign-chars",
      { only_unassigned: true }
    )
      .then((res) => {
        pushToast(
          t("industry.actions.autoAssignDone"),
          `${t("industry.actions.autoAssignDoneMsg", { assigned: res.assigned })}${
            res.overflow > 0 ? t("industry.actions.autoAssignOverflow", { count: res.overflow }) : ""
          }`,
          res.overflow > 0 ? "info" : "success"
        );
        loadPlans(true);
        loadBlueprintAuditSummary();
      })
      .catch((err) => pushToast(t("industry.actions.autoAssignFailed"), String(err), "error"))
      .finally(() => {
        autoAssigningRef.current = false;
      });
  };

  const handleBatchDecomposeMothers = () => {
    const mothers = visibleRows.filter(
      (r) =>
        !r._synthetic &&
        (selectedIds.size === 0 || selectedIds.has(r.id)) &&
        Number(r.indent ?? r.child_level ?? r.sub_level ?? 0) === 0
    );
    if (mothers.length === 0) {
      pushToast(t("industry.actions.notice"), t("industry.actions.selectMotherFirst"), "info");
      return;
    }
    dialogs.setDecomposeTargets(mothers.map(toSimplePlan));
  };

  const handleBatchParallel = () => {
    const picked = visibleRows.filter((r) => !r._synthetic && selectedIds.has(r.id));
    dialogs.setParallelTargets((picked.length > 0 ? picked : plans.filter((r) => !r._synthetic)).map(toSimplePlan));
  };

  const handleOpenMassParallel = () => {
    const picked = visibleRows.filter((r) => !r._synthetic && selectedIds.has(r.id));
    const fallback = plans.filter((r) => !r._synthetic && (r.status || "pending").toLowerCase() === "pending");
    const targets = picked.length > 0 ? picked : fallback;
    if (targets.length === 0) {
      pushToast(t("industry.actions.notice"), t("industry.actions.noPendingPlans"), "info");
      return;
    }
    dialogs.setParallelTargets(targets.map(toSimplePlan));
  };

  const handleOpenStartableFill = () => {
    if (startableItems.length === 0) loadStartable();
    dialogs.setStartableFillOpen(true);
  };

  return {
    quickQuery,
    setQuickQuery,
    quickHits,
    setQuickHits,
    optimizingAll,
    handleQuickAdd,
    handleSuggestBlueprints,
    handlePasteAdd,
    handlePatchPlan,
    handleBatchMaterialsReady,
    handleStatusAction,
    handleDelete,
    commitInlineEdit,
    handleToggleMaterialsReady,
    handleOptimizeAll,
    handleFillStartable,
    handleAutoBindAll,
    handleAutoAssignChars,
    handleBatchDecomposeMothers,
    handleBatchParallel,
    handleOpenMassParallel,
    handleOpenStartableFill,
  };
}
