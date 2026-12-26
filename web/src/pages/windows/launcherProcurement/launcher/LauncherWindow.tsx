/**
 * LauncherWindow：产线启动小助手，L1-L4 面板、占用条、5 秒轮询与倒计时心跳。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { apiGet, apiSend } from "../../../../lib/api";
import { getToolOnTop, setToolOnTop, subscribeDesktopReady } from "../../../../lib/desktop";
import { useShellStore } from "../../../../stores/useShellStore";
import type { IndustryPlanRow } from "../../../../components/dialogs/IndustryDialogs";
import type { LauncherContextMenu, LauncherPayload, LauncherPlanRow } from "../types";
import { LauncherToolbar } from "./LauncherToolbar";
import { LauncherOccupancyPanel } from "./LauncherOccupancyPanel";
import { LauncherPlanList } from "./LauncherPlanList";
import { LauncherDetailPanel } from "./LauncherDetailPanel";
import { LauncherOverlays } from "./LauncherOverlays";

export const LauncherWindow: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const hydrate = useShellStore((s) => s.hydrate);
  const launcherEventTick = useShellStore(
    (s) =>
      (s.eventVersion.plans_changed || 0) +
      (s.eventVersion.inventory_changed || 0) +
      (s.eventVersion.prices_updated || 0)
  );
  const settingsTick = useShellStore((s) => s.eventVersion.settings_changed || 0);
  const prevLauncherTick = useRef(launcherEventTick);
  const prevSettingsTick = useRef(settingsTick);
  const listScrollRef = useRef<HTMLDivElement>(null);

  const [onTop, setOnTop] = useState(false);

  useEffect(() => {
    let active = true;
    const syncOnTop = () => {
      void getToolOnTop("launcher").then((val) => {
        if (active && typeof val === "boolean") setOnTop(val);
      });
    };
    syncOnTop();
    const unsub = subscribeDesktopReady(syncOnTop);
    return () => {
      active = false;
      unsub();
    };
  }, []);
  const [data, setData] = useState<LauncherPayload>({});
  const [tickOffset, setTickOffset] = useState(0);
  const [charFilter, setCharFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [showOccupancy, setShowOccupancy] = useState(true);
  const [collapsedGroups, setCollapsedGroups] = useState<Set<number>>(new Set());
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [executorChoices, setExecutorChoices] = useState<Record<number, string>>({});
  const [feedback, setFeedback] = useState("");
  const [partialTarget, setPartialTarget] = useState<IndustryPlanRow | null>(null);
  const [completeTargets, setCompleteTargets] = useState<IndustryPlanRow[]>([]);
  const [noteTarget, setNoteTarget] = useState<LauncherPlanRow | null>(null);
  const [noteDraft, setNoteDraft] = useState("");
  const [ctxMenu, setCtxMenu] = useState<LauncherContextMenu | null>(null);

  const loadLauncher = useCallback(
    (silent = false) => {
      const savedScroll = listScrollRef.current?.scrollTop ?? 0;
      const params = new URLSearchParams();
      if (charFilter) params.set("char_name", charFilter);
      if (categoryFilter) params.set("category", categoryFilter);
      const qs = params.toString() ? `?${params.toString()}` : "";
      void apiGet<LauncherPayload>(`/api/industry/launcher${qs}`)
        .then((res) => {
          setData(res);
          setTickOffset(0);
          window.requestAnimationFrame(() => {
            if (listScrollRef.current && savedScroll > 0) {
              listScrollRef.current.scrollTop = savedScroll;
            }
          });
        })
        .catch((err) => {
          if (!silent) pushToast("刷新启动台失败", String(err), "error");
        });
    },
    [charFilter, categoryFilter, pushToast]
  );

  useEffect(() => {
    loadLauncher();
  }, [loadLauncher]);

  // 5 秒轮询（保持滚动位置、选中态、折叠组与本地执行人选择不重置）
  useEffect(() => {
    const poll = window.setInterval(() => loadLauncher(true), 5000);
    return () => window.clearInterval(poll);
  }, [loadLauncher]);

  useEffect(() => {
    if (prevLauncherTick.current === launcherEventTick) return;
    prevLauncherTick.current = launcherEventTick;
    loadLauncher(true);
  }, [launcherEventTick, loadLauncher]);

  useEffect(() => {
    if (prevSettingsTick.current === settingsTick) return;
    prevSettingsTick.current = settingsTick;
    void hydrate();
  }, [settingsTick, hydrate]);

  // 每秒倒计时心跳
  useEffect(() => {
    const timer = window.setInterval(() => setTickOffset((t) => t + 1), 1000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    if (!ctxMenu) return;
    const onDown = () => setCtxMenu(null);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setCtxMenu(null);
    };
    window.addEventListener("mousedown", onDown);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", onDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [ctxMenu]);

  const toggleOnTop = async () => {
    const next = !onTop;
    setOnTop(next);
    const ok = await setToolOnTop("launcher", next);
    if (!ok) pushToast("置顶切换", "当前浏览器模式不支持 OS 级置顶", "info");
  };

  const runAction = async (
    plan: LauncherPlanRow,
    action: "start" | "revert",
    extra?: Record<string, unknown>
  ) => {
    const pickedChar = executorChoices[plan.id] ?? plan.char_name ?? plan.character;
    try {
      const res = await apiSend<{ ok?: boolean; message?: string; reason?: string }>(
        "POST",
        `/api/industry/plans/${plan.id}/status`,
        {
          action,
          ...(action === "start" && pickedChar ? { char_name: pickedChar } : {}),
          ...(extra ?? {}),
        }
      );
      if (res.ok) {
        const msg = action === "start" ? `已启动 #${plan.id}` : `已撤销 #${plan.id}`;
        setFeedback(`${msg} ${plan.product_name ?? ""}`);
        pushToast(action === "start" ? "已启动" : "已撤销", `#${plan.id} ${plan.product_name ?? ""}`, "success");
        loadLauncher(true);
      } else {
        const msg = res.message || res.reason || "状态流转失败";
        setFeedback(`操作未生效：${msg}`);
        pushToast("操作未生效", msg, "warning");
      }
    } catch (err) {
      setFeedback(`请求失败：${String(err)}`);
      pushToast("请求失败", String(err), "error");
    }
  };

  const handleStartButton = async (plan: LauncherPlanRow) => {
    setSelectedId(plan.id);
    if (plan.block_reason && plan.can_force_start) {
      const ok = await useShellStore.getState().openConfirm({
        title: "强制启动确认",
        message: `计划 #${plan.id} 存在前置提示：\n${plan.block_reason}\n\n确定强制启动吗？`,
        confirmText: "强制启动",
        danger: true,
      });
      if (!ok) return;
      void runAction(plan, "start", { allow_short: true, allow_bp_short: Boolean(plan.bp_short) });
      return;
    }
    void runAction(plan, "start");
  };

  const saveNote = async () => {
    if (!noteTarget) return;
    try {
      await apiSend("PATCH", `/api/industry/plans/${noteTarget.id}`, { notes: noteDraft });
      pushToast("备注已更新", `#${noteTarget.id}`, "success");
      setNoteTarget(null);
      loadLauncher(true);
    } catch (err) {
      pushToast("备注保存失败", String(err), "error");
    }
  };

  const toggleGroup = (gid: number) => {
    if (!gid) return;
    setCollapsedGroups((prev) => {
      const next = new Set(prev);
      if (next.has(gid)) next.delete(gid);
      else next.add(gid);
      return next;
    });
  };

  const occupancyRows = data.occupancy?.rows ?? [];
  const slotTotal = Number(data.occupancy?.slot_total || 1);
  const allPlans = data.plans ?? [];

  const visiblePlans = useMemo(() => {
    return allPlans.filter((p) => {
      const lvl = Number(p.indent ?? p.child_level ?? p.sub_level ?? 0);
      if (lvl === 0) return true;
      const gid = Number(p.group_id ?? p.group_number ?? 0);
      return !collapsedGroups.has(gid);
    });
  }, [allPlans, collapsedGroups]);

  const selectedPlan = useMemo(
    () => allPlans.find((p) => p.id === selectedId) ?? null,
    [allPlans, selectedId]
  );

  const filterSummary = `显示 ${visiblePlans.length} / ${data.total ?? allPlans.length}`;

  return (
    <div className="flex flex-col w-screen h-screen bg-[var(--bg-dark)] text-[var(--text-primary)] p-1.5 gap-1.5 min-h-0">
      <LauncherToolbar
        categoryFilter={categoryFilter}
        setCategoryFilter={setCategoryFilter}
        charFilter={charFilter}
        setCharFilter={setCharFilter}
        occupancyRows={occupancyRows}
        occupancySummary={data.occupancy?.summary}
        filterSummary={filterSummary}
        onTop={onTop}
        toggleOnTop={toggleOnTop}
        loadLauncher={loadLauncher}
      />
      <LauncherOccupancyPanel
        showOccupancy={showOccupancy}
        setShowOccupancy={setShowOccupancy}
        occupancyRows={occupancyRows}
        slotTotal={slotTotal}
        occupancySummary={data.occupancy?.summary}
      />
      <LauncherPlanList
        listScrollRef={listScrollRef}
        visiblePlans={visiblePlans}
        selectedId={selectedId}
        collapsedGroups={collapsedGroups}
        executorChoices={executorChoices}
        tickOffset={tickOffset}
        onSelect={setSelectedId}
        onContextMenu={setCtxMenu}
        onCopyName={(copyName) => setFeedback(`已复制：${copyName}`)}
        onToggleGroup={toggleGroup}
        onComplete={(plan) => setCompleteTargets([plan])}
        onStart={(plan) => void handleStartButton(plan)}
        onBlockedClick={(plan) => {
          setSelectedId(plan.id);
          setFeedback(plan.block_reason || plan.action_tip || "当前不可启动");
        }}
        onExecutorChange={(planId, charName) =>
          setExecutorChoices((prev) => ({ ...prev, [planId]: charName }))
        }
      />
      <LauncherDetailPanel
        selectedPlan={selectedPlan}
        defaultMatHangarId={data.default_mat_hangar_id}
        feedback={feedback}
        onPartialStart={setPartialTarget}
        onRevert={(plan) => void runAction(plan, "revert")}
        onComplete={(plan) => setCompleteTargets([plan])}
        onStart={(plan) => void handleStartButton(plan)}
      />
      <LauncherOverlays
        ctxMenu={ctxMenu}
        setCtxMenu={setCtxMenu}
        noteTarget={noteTarget}
        setNoteTarget={setNoteTarget}
        noteDraft={noteDraft}
        setNoteDraft={setNoteDraft}
        saveNote={saveNote}
        partialTarget={partialTarget}
        setPartialTarget={setPartialTarget}
        completeTargets={completeTargets}
        setCompleteTargets={setCompleteTargets}
        pushToast={pushToast}
        loadLauncher={loadLauncher}
      />
    </div>
  );
};
