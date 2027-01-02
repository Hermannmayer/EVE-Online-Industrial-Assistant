/**
 * LauncherWindow：产线启动小助手，L1-L4 面板、占用条、5 秒轮询与倒计时心跳。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../../lib/api";
import { closeToolWindow, getToolOnTop, setToolOnTop, subscribeDesktopReady } from "../../../../lib/desktop";
import { useShellStore } from "../../../../stores/useShellStore";
import type { IndustryPlanRow } from "../../../../components/dialogs/IndustryDialogs";
import type { LauncherContextMenu, LauncherPayload, LauncherPlanRow } from "../types";
import { LauncherToolbar } from "./LauncherToolbar";
import { LauncherOccupancyPanel } from "./LauncherOccupancyPanel";
import { LauncherPlanList } from "./LauncherPlanList";
import { LauncherDetailPanel } from "./LauncherDetailPanel";
import { LauncherOverlays } from "./LauncherOverlays";

export const LauncherWindow: React.FC = () => {
  const { t } = useTranslation();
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

  const loadReqIdRef = useRef(0);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      loadReqIdRef.current += 1;
    };
  }, []);

  const loadLauncher = useCallback(
    (silent = false) => {
      const reqId = ++loadReqIdRef.current;
      const savedScroll = listScrollRef.current?.scrollTop ?? 0;
      const params = new URLSearchParams();
      if (charFilter) params.set("char_name", charFilter);
      if (categoryFilter) params.set("category", categoryFilter);
      const qs = params.toString() ? `?${params.toString()}` : "";
      void apiGet<LauncherPayload>(`/api/industry/launcher${qs}`)
        .then((res) => {
          if (!mountedRef.current || reqId !== loadReqIdRef.current) return;
          setData(res);
          setTickOffset(0);
          window.requestAnimationFrame(() => {
            if (listScrollRef.current && savedScroll > 0) {
              listScrollRef.current.scrollTop = savedScroll;
            }
          });
        })
        .catch((err) => {
          if (!mountedRef.current || reqId !== loadReqIdRef.current) return;
          if (!silent) pushToast(t("windows.launcher.toast.refreshFailed"), String(err), "error");
        });
    },
    [charFilter, categoryFilter, pushToast, t]
  );

  useEffect(() => {
    loadLauncher();
  }, [loadLauncher]);

  // 5 秒轮询（保持滚动位置、选中态、折叠组与本地执行人选择不重置）
  useEffect(() => {
    const poll = window.setInterval(() => {
      if (document.hidden) return;
      loadLauncher(true);
    }, 5000);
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

  // 倒计时由 LiveRemainingText 基于结束时间戳自行更新，避免整窗每秒重绘

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (ctxMenu) {
        setCtxMenu(null);
        return;
      }
      if (e.defaultPrevented || noteTarget || partialTarget || completeTargets.length > 0) return;
      const active = document.activeElement as HTMLElement | null;
      const tag = active?.tagName?.toUpperCase() ?? "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || active?.isContentEditable) return;
      if (document.querySelector('[role="dialog"], [aria-modal="true"], [role="menu"]')) return;
      e.preventDefault();
      void closeToolWindow("launcher");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [ctxMenu, noteTarget, partialTarget, completeTargets.length]);

  useEffect(() => {
    if (!ctxMenu) return;
    const onDown = () => setCtxMenu(null);
    window.addEventListener("mousedown", onDown);
    return () => {
      window.removeEventListener("mousedown", onDown);
    };
  }, [ctxMenu]);

  const toggleOnTop = async () => {
    const next = !onTop;
    setOnTop(next);
    const ok = await setToolOnTop("launcher", next);
    if (!ok) pushToast(t("windows.shell.pinToggleTitle"), t("windows.shell.pinUnsupported"), "info");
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
        const msg =
          action === "start"
            ? t("windows.launcher.feedback.started", { id: plan.id })
            : t("windows.launcher.feedback.reverted", { id: plan.id });
        setFeedback(`${msg} ${plan.product_name ?? ""}`);
        pushToast(
          action === "start" ? t("windows.launcher.toast.started") : t("windows.launcher.toast.reverted"),
          `#${plan.id} ${plan.product_name ?? ""}`,
          "success"
        );
        loadLauncher(true);
      } else {
        const msg = res.message || res.reason || t("windows.launcher.statusTransitionFailed");
        setFeedback(t("windows.launcher.feedback.noEffect", { message: msg }));
        pushToast(t("windows.launcher.toast.actionNoEffect"), msg, "warning");
      }
    } catch (err) {
      setFeedback(t("windows.launcher.feedback.requestFailed", { error: String(err) }));
      pushToast(t("windows.launcher.toast.requestFailed"), String(err), "error");
    }
  };

  const handleStartButton = async (plan: LauncherPlanRow) => {
    setSelectedId(plan.id);
    if (plan.block_reason && plan.can_force_start) {
      const ok = await useShellStore.getState().openConfirm({
        title: t("windows.launcher.forceStartTitle"),
        message: t("windows.launcher.forceStartMessage", { id: plan.id, reason: plan.block_reason }),
        confirmText: t("windows.launcher.forceStartConfirm"),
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
      pushToast(t("windows.launcher.toast.noteUpdated"), `#${noteTarget.id}`, "success");
      setNoteTarget(null);
      loadLauncher(true);
    } catch (err) {
      pushToast(t("windows.launcher.toast.noteSaveFailed"), String(err), "error");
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

  const filterSummary = t("windows.launcher.filterSummary", {
    visible: visiblePlans.length,
    total: data.total ?? allPlans.length,
  });

  return (
    <div className="flex flex-col w-full h-full bg-[var(--bg-dark)] text-[var(--text-primary)] p-1.5 gap-1.5 min-h-0">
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
        onCopyName={(copyName) => setFeedback(t("windows.launcher.feedback.copied", { name: copyName }))}
        onToggleGroup={toggleGroup}
        onComplete={(plan) => setCompleteTargets([plan])}
        onStart={(plan) => void handleStartButton(plan)}
        onBlockedClick={(plan) => {
          setSelectedId(plan.id);
          setFeedback(plan.block_reason || plan.action_tip || t("windows.launcher.blockedDefault"));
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
