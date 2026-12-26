/**
 * 主壳层 AppShell：像素级对齐 ui_qml/qml/shell/Main.qml（标题栏 / 工具行 / 折叠侧栏 / 内容区 / AI 停靠栏 / 状态栏）。
 */

import React, { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useShellStore } from "../../stores/useShellStore";
import { getDesktopApi, type WindowResizeEdge } from "../../lib/desktop";
import { apiGet, apiSend } from "../../lib/api";
import { useIsDesktop } from "../ui/RhineControls";
import { RhineBackground } from "./RhineBackground";
import { RhineToastOverlay, RhineTransitionOverlay } from "./RhineOverlays";
import { RhineConfirmHost } from "../ui/RhineConfirmHost";
import { SettingsDialog } from "../dialogs/SettingsDialog";
import { CharSettingsDialog, HangarSettingsDialog } from "../dialogs/ConfigDialogs";
import { InitWizardDialog } from "../dialogs/ExtendedDialogs";
import { AppShellTitleBar } from "./AppShellTitleBar";
import { AppShellToolbar } from "./AppShellToolbar";
import { AppShellSidebar } from "./AppShellSidebar";
import { AppShellStatusBar } from "./AppShellStatusBar";

interface AppShellProps {
  children: React.ReactNode;
  aiOverlay?: React.ReactNode;
}

export const AppShell: React.FC<AppShellProps> = ({ children, aiOverlay }) => {
  const { t } = useTranslation();
  const initialized = useShellStore((s) => s.initialized);
  const themeId = useShellStore((s) => s.themeId);
  const rhine = useShellStore((s) => s.rhine);
  const activeNav = useShellStore((s) => s.activeNav);
  const navCollapsed = useShellStore((s) => s.navCollapsed);
  const aiOpen = useShellStore((s) => s.aiOpen);
  const aiWidth = useShellStore((s) => s.aiWidth);
  const aiConfigured = useShellStore((s) => s.aiConfigured);
  const pinnedOnTop = useShellStore((s) => s.pinnedOnTop);
  const autoUpdateEnabled = useShellStore((s) => s.autoUpdateEnabled);
  const autoUpdateInterval = useShellStore((s) => s.autoUpdateInterval);
  const updateRegions = useShellStore((s) => s.updateRegions);
  const priceFreshness = useShellStore((s) => s.priceFreshness);
  const syncDomains = useShellStore((s) => s.syncDomains);
  const statusText = useShellStore((s) => s.statusText);
  const activeJobs = useShellStore((s) => s.activeJobs);
  const activeJob = useShellStore((s) => s.activeJob);
  const activeDialog = useShellStore((s) => s.activeDialog);
  const aiAlertBadge = useShellStore((s) => s.aiAlertBadge);

  const setNav = useShellStore((s) => s.setNav);
  const toggleNavCollapsed = useShellStore((s) => s.toggleNavCollapsed);
  const toggleAi = useShellStore((s) => s.toggleAi);
  const setAiOpen = useShellStore((s) => s.setAiOpen);
  const setAiWidth = useShellStore((s) => s.setAiWidth);
  const setPinnedOnTop = useShellStore((s) => s.setPinnedOnTop);
  const toggleAutoUpdate = useShellStore((s) => s.toggleAutoUpdate);
  const toggleRegion = useShellStore((s) => s.toggleRegion);
  const setRhineOption = useShellStore((s) => s.setRhineOption);
  const setSyncDomains = useShellStore((s) => s.setSyncDomains);
  const hydrate = useShellStore((s) => s.hydrate);
  const openDialog = useShellStore((s) => s.openDialog);
  const pushToast = useShellStore((s) => s.pushToast);
  const settingsTick = useShellStore((s) => s.eventVersion.settings_changed || 0);

  const [regionMenuOpen, setRegionMenuOpen] = useState(false);
  const [syncMenuOpen, setSyncMenuOpen] = useState(false);
  const [maximized, setMaximized] = useState(false);
  const [bodyWidth, setBodyWidth] = useState(() =>
    typeof window !== "undefined" ? window.innerWidth : 1280
  );
  const [logoHovered, setLogoHovered] = useState(false);

  const bodyRef = useRef<HTMLDivElement>(null);
  const regionMenuRef = useRef<HTMLDivElement>(null);
  const syncMenuRef = useRef<HTMLDivElement>(null);
  const draggingAi = useRef(false);
  const prevSettingsTick = useRef(settingsTick);

  useEffect(() => {
    if (prevSettingsTick.current === settingsTick) return;
    prevSettingsTick.current = settingsTick;
    void hydrate();
  }, [settingsTick, hydrate]);

  useEffect(() => {
    const el = bodyRef.current;
    if (!el) return;
    const sync = () => setBodyWidth(el.clientWidth || window.innerWidth);
    sync();
    if (typeof ResizeObserver !== "undefined") {
      const ro = new ResizeObserver(sync);
      ro.observe(el);
      return () => ro.disconnect();
    }
    window.addEventListener("resize", sync);
    return () => window.removeEventListener("resize", sync);
  }, []);

  const activeSyncJob = Object.values(activeJobs).find((j) => j.status === "running" && j.kind === "data_sync") ?? null;
  const isSyncBusy = activeSyncJob !== null;
  const cancelActiveSync = async () => {
    if (!activeSyncJob?.id) return;
    try {
      await apiSend("POST", `/api/system/jobs/${activeSyncJob.id}/cancel`);
      pushToast(t("common.shell.dataSync"), t("common.shell.stopRequested"), "info");
    } catch (err) {
      pushToast(t("common.shell.stopFailed"), String(err), "error");
    }
  };
  const isDesktop = useIsDesktop();
  const navWidth = navCollapsed ? 56 : 160;
  const maxAiWidth = Math.max(300, Math.min(bodyWidth * 0.48, bodyWidth - navWidth - 480));
  const effectiveAiWidth = Math.round(Math.min(Math.max(300, aiWidth), maxAiWidth));

  const refreshSyncStatus = () => {
    void apiGet<typeof syncDomains>("/api/system/data-sync/status")
      .then((list) => {
        if (Array.isArray(list)) setSyncDomains(list);
      })
      .catch(() => {});
  };

  useEffect(() => {
    let timer: number | null = null;
    const syncWinState = () => {
      const api = getDesktopApi();
      if (!api?.window_get_state) return;
      void api
        .window_get_state()
        .then((res) => {
          if (res && typeof res.maximized === "boolean") setMaximized(res.maximized);
          if (res && typeof res.on_top === "boolean") setPinnedOnTop(res.on_top);
        })
        .catch(() => {});
    };
    const onResize = () => {
      if (timer !== null) window.clearTimeout(timer);
      timer = window.setTimeout(syncWinState, 120);
    };
    syncWinState();
    window.addEventListener("resize", onResize);
    return () => {
      if (timer !== null) window.clearTimeout(timer);
      window.removeEventListener("resize", onResize);
    };
  }, [isDesktop, setPinnedOnTop]);

  useEffect(() => {
    const syncNarrowLayout = () => {
      if (window.innerWidth < 1040 && !useShellStore.getState().navCollapsed) {
        useShellStore.setState({ navCollapsed: true });
      }
    };
    syncNarrowLayout();
    window.addEventListener("resize", syncNarrowLayout);
    return () => window.removeEventListener("resize", syncNarrowLayout);
  }, [initialized]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "/") {
        e.preventDefault();
        toggleAi();
        return;
      }
      if (e.key === "Escape") {
        if (e.defaultPrevented) return;
        if (regionMenuOpen || syncMenuOpen) {
          setRegionMenuOpen(false);
          setSyncMenuOpen(false);
          return;
        }
        if (activeDialog !== null) return;
        if (document.querySelector('[role="dialog"], [aria-modal="true"]')) return;
        if (aiOpen) setAiOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toggleAi, setAiOpen, aiOpen, activeDialog, regionMenuOpen, syncMenuOpen]);

  useEffect(() => {
    if (!regionMenuOpen && !syncMenuOpen) return;
    const onMouseDown = (e: MouseEvent) => {
      const target = e.target as Node | null;
      if (regionMenuOpen && regionMenuRef.current && target && !regionMenuRef.current.contains(target)) {
        setRegionMenuOpen(false);
      }
      if (syncMenuOpen && syncMenuRef.current && target && !syncMenuRef.current.contains(target)) {
        setSyncMenuOpen(false);
      }
    };
    window.addEventListener("mousedown", onMouseDown);
    return () => window.removeEventListener("mousedown", onMouseDown);
  }, [regionMenuOpen, syncMenuOpen]);

  const startAiResize = (e: React.MouseEvent) => {
    e.preventDefault();
    draggingAi.current = true;
    const startX = e.clientX;
    const startW = effectiveAiWidth;
    const onMove = (ev: MouseEvent) => {
      if (!draggingAi.current) return;
      const delta = startX - ev.clientX;
      setAiWidth(Math.min(640, Math.min(maxAiWidth, Math.max(300, startW + delta))));
    };
    const onUp = () => {
      draggingAi.current = false;
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  const toggleOnTop = async () => {
    const next = !pinnedOnTop;
    setPinnedOnTop(next);
    const api = getDesktopApi();
    if (api?.window_set_on_top) {
      await api.window_set_on_top(next);
      pushToast(
        t("common.shell.alwaysOnTop"),
        next ? t("common.shell.pinOn") : t("common.shell.pinOff"),
        "info"
      );
    }
  };

  const handleHeaderMouseDown = (e: React.MouseEvent<HTMLElement>) => {
    if (e.button !== 0) return;
    const target = e.target as HTMLElement | null;
    if (target?.closest(".no-drag, button, input, select, a")) return;
    if (e.detail >= 2) return;
    void getDesktopApi()?.window_begin_move?.();
  };

  const toggleMaximize = async () => {
    const res = await getDesktopApi()?.window_toggle_maximize?.();
    if (res && typeof res.maximized === "boolean") setMaximized(res.maximized);
  };

  const handleHeaderDoubleClick = (e: React.MouseEvent<HTMLElement>) => {
    const target = e.target as HTMLElement | null;
    if (target?.closest(".no-drag, button, input, select, a")) return;
    void toggleMaximize();
  };

  const runSync = async (domain: string, force = false) => {
    if (isSyncBusy) return;
    setSyncMenuOpen(false);
    try {
      await apiSend("POST", `/api/system/data-sync/${domain}?force=${force ? "true" : "false"}`);
      pushToast(t("common.shell.dataSync"), t("common.shell.syncStarted", { domain }), "info");
    } catch (err) {
      pushToast(t("common.shell.syncFailed"), String(err), "error");
    }
  };

  const freshnessColor =
    priceFreshness.color === "green"
      ? "var(--accent-green)"
      : priceFreshness.color === "yellow"
      ? "var(--accent-yellow)"
      : priceFreshness.color === "gray"
      ? "var(--text-secondary)"
      : "var(--accent-red)";

  const autoUpdateText =
    autoUpdateEnabled && autoUpdateInterval > 0
      ? t("common.shell.autoUpdateEvery", { count: autoUpdateInterval })
      : t("common.shell.autoUpdateOff");

  const logoSrc = themeId === "rhine-lab-light" ? "/assets/logo_light.png" : "/assets/logo_dark.png";
  const isPlate = rhine.logo_style === "plate";
  const reticleColor = logoHovered
    ? "color-mix(in srgb, var(--primary) 95%, transparent)"
    : "color-mix(in srgb, var(--primary) 48%, transparent)";

  const startEdgeResize = (edge: WindowResizeEdge) => (e: React.MouseEvent) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    void getDesktopApi()?.window_begin_resize?.(edge);
  };

  const togglePinWindow = () => {
    void toggleOnTop();
  };

  const minimizeWindow = () => {
    void getDesktopApi()?.window_minimize?.();
  };

  const maximizeWindow = () => {
    void toggleMaximize();
  };

  const closeWindow = () => {
    const api = getDesktopApi();
    if (api?.window_close) void api.window_close();
    else window.close();
  };

  const toggleLogoStyle = () => {
    setRhineOption("logo_style", isPlate ? "cell" : "plate");
  };

  const toggleSyncMenu = () => {
    setSyncMenuOpen((v) => {
      const next = !v;
      if (next) refreshSyncStatus();
      return next;
    });
    setRegionMenuOpen(false);
  };

  return (
    <div
      className={`relative flex flex-col w-screen h-screen overflow-hidden bg-[var(--bg-dark)] text-[var(--text-primary)] ${
        isDesktop && !maximized ? "border border-[var(--border)]" : ""
      }`}
    >
      {isDesktop && !maximized && (
        <>
          <div onMouseDown={startEdgeResize("top")} className="fixed top-0 left-[10px] right-[10px] h-[5px] z-[9999] cursor-n-resize" />
          <div onMouseDown={startEdgeResize("bottom")} className="fixed bottom-0 left-[10px] right-[10px] h-[5px] z-[9999] cursor-s-resize" />
          <div onMouseDown={startEdgeResize("left")} className="fixed left-0 top-[10px] bottom-[10px] w-[5px] z-[9999] cursor-w-resize" />
          <div onMouseDown={startEdgeResize("right")} className="fixed right-0 top-[10px] bottom-[10px] w-[5px] z-[9999] cursor-e-resize" />
          <div onMouseDown={startEdgeResize("top-left")} className="fixed top-0 left-0 w-[10px] h-[10px] z-[9999] cursor-nw-resize" />
          <div onMouseDown={startEdgeResize("top-right")} className="fixed top-0 right-0 w-[10px] h-[10px] z-[9999] cursor-ne-resize" />
          <div onMouseDown={startEdgeResize("bottom-left")} className="fixed bottom-0 left-0 w-[10px] h-[10px] z-[9999] cursor-sw-resize" />
          <div onMouseDown={startEdgeResize("bottom-right")} className="fixed bottom-0 right-0 w-[10px] h-[10px] z-[9999] cursor-se-resize" />
        </>
      )}
      {/* 1. 莱茵标题栏（对齐 ShellTitleBar.qml） */}
      <AppShellTitleBar
        pinnedOnTop={pinnedOnTop}
        maximized={maximized}
        onTogglePin={togglePinWindow}
        onMinimize={minimizeWindow}
        onMaximize={maximizeWindow}
        onClose={closeWindow}
        onMouseDown={handleHeaderMouseDown}
        onDoubleClick={handleHeaderDoubleClick}
      />

      <AppShellToolbar
        aiOpen={aiOpen}
        aiConfigured={aiConfigured}
        onToggleAi={toggleAi}
        syncMenuRef={syncMenuRef}
        syncMenuOpen={syncMenuOpen}
        onToggleSyncMenu={toggleSyncMenu}
        isSyncBusy={isSyncBusy}
        activeSyncJob={activeSyncJob}
        freshnessColor={freshnessColor}
        priceFreshness={priceFreshness}
        updateRegions={updateRegions}
        syncDomains={syncDomains}
        autoUpdateEnabled={autoUpdateEnabled}
        autoUpdateText={autoUpdateText}
        onCancelSync={cancelActiveSync}
        onRunSync={runSync}
        onToggleRegion={toggleRegion}
        onToggleAutoUpdate={toggleAutoUpdate}
      />

      {/* 3. 主体区：左侧导航 + 中间内容区 + 右侧 AI 停靠栏 */}
      <div ref={bodyRef} className="flex-1 flex min-h-0 overflow-hidden">
        {/* 左侧导航栏（对齐 ShellNavPanel.qml） */}
        <AppShellSidebar
          navCollapsed={navCollapsed}
          navWidth={navWidth}
          isPlate={isPlate}
          logoSrc={logoSrc}
          reticleColor={reticleColor}
          activeNav={activeNav}
          aiAlertBadge={aiAlertBadge}
          onLogoHoverChange={setLogoHovered}
          onToggleLogoStyle={toggleLogoStyle}
          onSelectNav={setNav}
          onToggleNavCollapsed={toggleNavCollapsed}
          onOpenHangar={() => openDialog("hangar-settings")}
          onOpenChar={() => openDialog("char-settings")}
          onOpenSystem={() => openDialog("settings", 0)}
        />

        {/* 中间内容区 */}
        <main className="relative flex-1 min-w-0 min-h-0 overflow-hidden bg-[var(--bg-dark)]">
          <RhineBackground />
          <div className="relative z-10 w-full h-full min-h-0 overflow-hidden">{children}</div>
          <RhineTransitionOverlay />
          <RhineToastOverlay />
        </main>

        {/* 右侧停靠 AI 助手边栏（保底内容区 480px） */}
        {aiOpen && (
          <>
            <div
              onMouseDown={startAiResize}
              className="w-[5px] -ml-[2px] z-20 shrink-0 cursor-col-resize bg-transparent hover:bg-[var(--primary)]/50 transition-colors"
            />
            <aside
              style={{ width: effectiveAiWidth }}
              className="shrink-0 h-full border-l border-[var(--border)] bg-[var(--bg-surface)] flex flex-col min-h-0"
            >
              {aiOverlay}
            </aside>
          </>
        )}
      </div>

      {/* 4. 状态栏（对齐 ShellStatusBar.qml） */}
      <AppShellStatusBar activeJob={activeJob} statusText={statusText} />

      {/* 全局弹窗 */}
      <SettingsDialog />
      <CharSettingsDialog />
      <HangarSettingsDialog />
      <RhineConfirmHost />
      <InitWizardDialog
        open={activeDialog === "init-wizard"}
        onOpenChange={(o) => {
          if (!o) useShellStore.getState().closeDialog();
        }}
        onOpenChar={() => openDialog("char-settings")}
        onOpenHangar={() => openDialog("hangar-settings")}
        onTriggerSync={(domain) => void runSync(domain, false)}
      />
    </div>
  );
};
