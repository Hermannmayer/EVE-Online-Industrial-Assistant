/** 工业制造页的数据变更动作：新增/更新/删除计划、状态流转、批量工具与可开工填充。 */

import { useCallback, useState } from "react";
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
  const [quickQuery, setQuickQuery] = useState("");
  const [quickHits, setQuickHits] = useState<SuggestHit[]>([]);
  const [optimizingAll, setOptimizingAll] = useState(false);

  const handleQuickAdd = async (nameOrHit: string | SuggestHit) => {
    setQuickHits([]);
    setQuickQuery("");
    try {
      let tid = 0;
      let label = "";
      if (typeof nameOrHit === "string") {
        const clean = nameOrHit.split(" (")[0].split("（")[0].trim();
        if (!clean) return;
        const hits = await apiGet<SuggestHit[]>(`/api/query/suggest?q=${encodeURIComponent(clean)}&limit=5`);
        if (!hits || hits.length === 0) {
          pushToast("未找到物品", `未能匹配「${clean}」`, "warning");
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
      pushToast("快速添加成功", label, "success");
      loadPlans();
    } catch (err) {
      pushToast("添加失败", String(err), "error");
    }
  };

  const handleSuggestBlueprints = async (q: string) => {
    if (!q.trim()) {
      setQuickHits((prev) => (prev.length === 0 ? prev : []));
      return;
    }
    const list = await apiGet<SuggestHit[]>(
      `/api/industry/blueprints/suggest?q=${encodeURIComponent(q)}&limit=10`
    ).catch(() => []);
    setQuickHits(list || []);
  };

  const handlePasteAdd = async (raw: string) => {
    const lines = raw
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean);
    if (lines.length === 0) return;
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
      "剪贴板批量添加完成",
      `成功添加 ${added} 项${skipped > 0 ? `，未匹配/跳过 ${skipped} 行` : ""}`,
      added > 0 ? "success" : "warning"
    );
    if (added > 0) loadPlans();
  };

  const handlePatchPlan = async (planId: number, patch: Record<string, unknown>, toastTitle?: string) => {
    try {
      await apiSend("PATCH", `/api/industry/plans/${planId}`, patch);
      if (toastTitle) pushToast(toastTitle, `#${planId}`, "success");
      loadPlans(true);
    } catch (err) {
      pushToast("更新计划失败", String(err), "error");
    }
  };

  const handleBatchMaterialsReady = async (rows: ExtendedPlanRow[], ready: 0 | 1) => {
    const valid = rows.filter((r) => !r._synthetic && r.id > 0);
    if (valid.length === 0) return;
    try {
      await Promise.all(
        valid.map((r) => apiSend("PATCH", `/api/industry/plans/${r.id}`, { materials_ready: ready }))
      );
      pushToast(ready ? "已勾选备料" : "已取消备料", `共更新 ${valid.length} 条计划`, "success");
      loadPlans(true);
    } catch (err) {
      pushToast("更新备料状态失败", String(err), "error");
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
        else failMsg = res.message || res.reason || "操作被拒绝";
      } catch (err) {
        failMsg = String(err);
      }
    }
    const label = action === "start" ? "启动产线" : action === "revert" ? "撤销启动" : "重置复用";
    if (okCount > 0) {
      pushToast(label, `成功 ${okCount}/${valid.length} 条`, okCount === valid.length ? "success" : "warning");
      loadPlans();
    } else {
      pushToast(`${label}未生效`, failMsg || "状态流转失败", "warning");
    }
  };

  const handleDelete = async (rows: ExtendedPlanRow[]) => {
    const valid = rows.filter((r) => !r._synthetic && r.id > 0);
    if (valid.length === 0) return;
    const desc =
      valid.length === 1
        ? `#${valid[0].id} (${valid[0].product_name ?? valid[0].bp_name ?? ""})`
        : `${valid.length} 条选中的生产计划`;
    const ok = await useShellStore.getState().openConfirm({
      title: "删除生产计划",
      message: `确定删除 ${desc} 及其连带子项吗？（不会返还已扣库存材料）`,
      confirmText: "确认删除",
      danger: true,
    });
    if (!ok) return;
    let removed = 0;
    for (const r of valid) {
      try {
        const res = await apiSend<{ deleted_ids?: number[] }>("DELETE", `/api/industry/plans/${r.id}`);
        removed += res.deleted_ids?.length ?? 1;
      } catch (err) {
        pushToast("删除失败", String(err), "error");
      }
    }
    clearSelection();
    pushToast("已删除产线", `共移除 ${removed} 条记录`, "success");
    loadPlans();
  };

  const commitInlineEdit = async () => {
    if (!editingCell) return;
    const { planId, col, value } = editingCell;
    setEditingCell(null);
    const field = col === 4 ? "notes" : col === 8 ? "char_name" : col === 13 ? "facility" : null;
    if (!field) return;
    await handlePatchPlan(planId, { [field]: value });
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
          "一键全部最优完成",
          `已优化 ${res.applied} 项 · 已最优 ${res.unchanged} 项 · 跳过手调 ${res.skipped_manual} 项${
            res.split_children ? ` · 并行拆线 ${res.split_children} 条` : ""
          }`,
          "success"
        );
        loadPlans(true);
        loadBlueprintAuditSummary();
      })
      .catch((err) => {
        pushToast("一键最优失败", String(err), "error");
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
        pushToast("已加入计划", `${it.name} × ${it.runs}（创建 ${r.created ?? 1} 条）`, "success");
        loadPlans(true);
      } catch (err) {
        pushToast("加入计划失败", String(err), "error");
      }
    },
    [startableHangarId, pushToast, loadPlans]
  );

  const handleAutoBindAll = () => {
    void apiSend<{ ok: boolean; bound_plans: number; total_checked: number }>(
      "POST",
      "/api/industry/plans/auto-bind-all"
    )
      .then((res) => {
        pushToast(
          "一键自动绑定完成",
          `已为 ${res.bound_plans} 条计划绑定最佳库存蓝图（共检查 ${res.total_checked} 条）`,
          "success"
        );
        loadPlans(true);
      })
      .catch((err) => pushToast("自动绑图失败", String(err), "error"));
  };

  const handleAutoAssignChars = () => {
    void apiSend<{ ok: boolean; assigned: number; overflow: number }>(
      "POST",
      "/api/industry/plans/auto-assign-chars",
      { only_unassigned: true }
    )
      .then((res) => {
        pushToast(
          "自动分配角色完成",
          `已分配 ${res.assigned} 条待产计划${res.overflow > 0 ? `（${res.overflow} 条超出总槽位待排队）` : ""}`,
          res.overflow > 0 ? "info" : "success"
        );
        loadPlans(true);
        loadBlueprintAuditSummary();
      })
      .catch((err) => pushToast("自动分配角色失败", String(err), "error"));
  };

  const handleBatchDecomposeMothers = () => {
    const mothers = visibleRows.filter(
      (r) =>
        !r._synthetic &&
        (selectedIds.size === 0 || selectedIds.has(r.id)) &&
        Number(r.indent ?? r.child_level ?? r.sub_level ?? 0) === 0
    );
    if (mothers.length === 0) {
      pushToast("提示", "请先选择母项计划", "info");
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
      pushToast("提示", "当前没有可排程的待产计划", "info");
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
