/**
 * 主壳层 AppShell：像素级对齐 ui_qml/qml/shell/Main.qml（标题栏 / 工具行 / 折叠侧栏 / 内容区 / AI 停靠栏 / 状态栏）。
 */

import React, { Suspense, lazy, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import pkg from "../../../package.json";
import { type JobSnapshot, useShellStore } from "../../stores/useShellStore";
import { getDesktopApi } from "../../lib/desktop";
import { resolveDisplayVersion } from "../../lib/projectMeta";
import { apiGet, apiSend } from "../../lib/api";
import { useIsDesktop } from "../ui/RhineControls";
import { RhineBackground } from "./RhineBackground";
import { RhineToastOverlay, RhineTransitionOverlay } from "./RhineOverlays";
import { RhineConfirmHost } from "../ui/RhineConfirmHost";
import { CloseActionDialog } from "./CloseActionDialog";
import { type NavKey } from "../../theme/tokens";
import { AppShellTitleBar } from "./AppShellTitleBar";
import { AppShellToolbar } from "./AppShellToolbar";
import { AppShellSidebar } from "./AppShellSidebar";
import { AppShellStatusBar } from "./AppShellStatusBar";
import { StarNudgeBanner } from "./StarNudgeBanner";
import { UpdateBanner } from "./UpdateBanner";

const SettingsDialog = lazy(() => import("../dialogs/SettingsDialog").then((m) => ({ default: m.SettingsDialog })));
const SyncConfigDialog = lazy(() => import("../dialogs/settings/SyncConfigDialog").then((m) => ({ default: m.SyncConfigDialog })));
const CharSettingsDialog = lazy(() => import("../dialogs/ConfigDialogs").then((m) => ({ default: m.CharSettingsDialog })));
const HangarSettingsDialog = lazy(() => import("../dialogs/ConfigDialogs").then((m) => ({ default: m.HangarSettingsDialog })));
const InitWizardDialog = lazy(() => import("../dialogs/ExtendedDialogs").then((m) => ({ default: m.InitWizardDialog })));
const AboutDialog = lazy(() => import("../dialogs/AboutDialog").then((m) => ({ default: m.AboutDialog })));
const OnboardingTourOverlay = lazy(() => import("../onboarding/OnboardingTourOverlay").then((m) => ({ default: m.OnboardingTourOverlay })));
const ShortcutHelpDialog = lazy(() => import("../onboarding/ShortcutHelpDialog").then((m) => ({ default: m.ShortcutHelpDialog })));

interface AppShellProps {
  children: React.ReactNode;
  aiOverlay?: React.ReactNode;
  onPrefetchNav?: (key: NavKey) => void;
}

export const AppShell: React.FC<AppShellProps> = ({ children, aiOverlay, onPrefetchNav }) => {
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
  const priceFreshness = useShellStore((s) => s.priceFreshness);
  const syncDomains = useShellStore((s) => s.syncDomains);
  const statusText = useShellStore((s) => s.statusText);
  const settingsRaw = useShellStore((s) => s.settingsRaw);
  const activeJobs = useShellStore((s) => s.activeJobs);
  const activeJob = useShellStore((s) => s.activeJob);
  const activeDialog = useShellStore((s) => s.activeDialog);
  const aiAlertBadge = useShellStore((s) => s.aiAlertBadge);
  const appVersion = resolveDisplayVersion(settingsRaw, pkg.version);

  const setNav = useShellStore((s) => s.setNav);
  const toggleNavCollapsed = useShellStore((s) => s.toggleNavCollapsed);
  const toggleAi = useShellStore((s) => s.toggleAi);
  const setAiOpen = useShellStore((s) => s.setAiOpen);
  const setAiWidth = useShellStore((s) => s.setAiWidth);
  const setPinnedOnTop = useShellStore((s) => s.setPinnedOnTop);
  const setSyncDomains = useShellStore((s) => s.setSyncDomains);
  const upsertActiveJob = useShellStore((s) => s.upsertActiveJob);
  const reconcileActiveJobs = useShellStore((s) => s.reconcileActiveJobs);
  const hydrate = useShellStore((s) => s.hydrate);
  const openDialog = useShellStore((s) => s.openDialog);
  const pushToast = useShellStore((s) => s.pushToast);
  const settingsTick = useShellStore((s) => s.eventVersion.settings_changed || 0);

  const [regionMenuOpen, setRegionMenuOpen] = useState(false);
  const [syncMenuOpen, setSyncMenuOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [closeDialogOpen, setCloseDialogOpen] = useState(false);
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
    if (!activeSyncJob?.id || activeSyncJob.cancelled) return;
    upsertActiveJob({ ...activeSyncJob, cancelled: true });
    try {
      await apiSend("POST", `/api/system/jobs/${activeSyncJob.id}/cancel`);
      pushToast(t("common.shell.dataSync"), t("common.shell.stopRequested"), "info");
    } catch (err) {
      upsertActiveJob({ ...activeSyncJob, cancelled: false });
      pushToast(t("common.shell.stopFailed"), String(err), "error");
    }
  };
  const isDesktop = useIsDesktop();
  const navWidth = navCollapsed ? 56 : 160;
  const maxAiWidth = Math.max(
    320,
    Math.min(Math.round(bodyWidth * 0.7), bodyWidth - navWidth - 360)
  );
  const aiOverlayMode = aiOpen && bodyWidth - navWidth < 700;
  const effectiveAiWidth = Math.round(
    aiOverlayMode
      ? Math.min(Math.max(300, bodyWidth - navWidth - 16), 440)
      : Math.min(Math.max(340, aiWidth), maxAiWidth)
  );

  const refreshSyncStatus = () => {
    void apiGet<typeof syncDomains>("/api/system/data-sync/status")
      .then((list) => {
        if (Array.isArray(list)) setSyncDomains(list);
      })
      .catch(() => {});
    void apiGet<{ jobs?: JobSnapshot[] } | JobSnapshot[]>("/api/system/jobs?limit=15")
      .then((res) => {
        const list = Array.isArray(res) ? res : Array.isArray(res?.jobs) ? res.jobs : [];
        reconcileActiveJobs(list);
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
      setAiWidth(Math.min(maxAiWidth, Math.max(340, startW + delta)));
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
    const prev = pinnedOnTop;
    const next = !prev;
    setPinnedOnTop(next);
    const api = getDesktopApi();
    if (api?.window_set_on_top) {
      try {
        await api.window_set_on_top(next);
        pushToast(
          t("common.shell.alwaysOnTop"),
          next ? t("common.shell.pinOn") : t("common.shell.pinOff"),
          "info"
        );
      } catch (err) {
        setPinnedOnTop(prev);
        pushToast(t("common.shell.alwaysOnTop"), String(err), "error");
      }
    }
  };

  const toggleMaximize = async () => {
    try {
      const res = await getDesktopApi()?.window_toggle_maximize?.();
      if (res && typeof res.maximized === "boolean") setMaximized(res.maximized);
    } catch {
      // ignore desktop bridge maximize errors
    }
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

  const handleToggleAutoUpdate = () => {
    const next = !useShellStore.getState().autoUpdateEnabled;
    useShellStore.setState({ autoUpdateEnabled: next });
    void apiGet<{ config: { auto_sync_enabled: boolean; domains: Record<string, unknown> } }>(
      "/api/system/data-sync/config"
    )
      .then((res) => {
        const nextCfg = {
          ...(res?.config ?? { domains: {} }),
          auto_sync_enabled: next,
        };
        return apiSend<{ ok: boolean; statuses?: typeof syncDomains }>(
          "PUT",
          "/api/system/data-sync/config",
          nextCfg
        );
      })
      .then((res) => {
        if (Array.isArray(res?.statuses)) setSyncDomains(res.statuses);
        else refreshSyncStatus();
      })
      .catch(() => {
        void apiSend("PATCH", "/api/system/settings", { auto_update_enabled: next }).catch(() => {
          useShellStore.setState({ autoUpdateEnabled: !next });
        });
      });
    pushToast(
      t("store.autoUpdateTitle"),
      next ? t("common.shell.autoUpdateEnabledMsg") : t("common.shell.autoUpdatePausedMsg"),
      "info"
    );
  };

  const freshnessColor =
    priceFreshness.color === "green"
      ? "var(--accent-green)"
      : priceFreshness.color === "yellow"
      ? "var(--accent-yellow)"
      : priceFreshness.color === "gray"
      ? "var(--text-secondary)"
      : "var(--accent-red)";

  const logoSrc = themeId === "rhine-lab-light" ? "/assets/logo_light.png" : "/assets/logo_dark.png";
  const isPlate = rhine.logo_style === "plate";
  const reticleColor = logoHovered
    ? "color-mix(in srgb, var(--primary) 95%, transparent)"
    : "color-mix(in srgb, var(--primary) 48%, transparent)";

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
    if (!api?.window_close) {
      window.close();
      return;
    }
    const action = useShellStore.getState().settingsRaw.close_action;
    if (action === "tray") {
      if (api.window_hide_to_tray) void api.window_hide_to_tray();
      else void api.window_close();
      return;
    }
    if (action === "exit") {
      void api.window_close();
      return;
    }
    setCloseDialogOpen(true);
  };

  const handleCloseActionChoose = async (choice: "tray" | "exit", remember: boolean) => {
    setCloseDialogOpen(false);
    if (remember) {
      try {
        await apiSend("PATCH", "/api/system/settings", { close_action: choice });
        useShellStore.setState((st) => ({
          settingsRaw: { ...st.settingsRaw, close_action: choice },
        }));
      } catch (err) {
        pushToast(t("shell.closeDialog.saveFailed"), String(err), "error");
      }
    }
    const api = getDesktopApi();
    if (choice === "tray") {
      if (api?.window_hide_to_tray) void api.window_hide_to_tray();
      else void api?.window_close?.();
      return;
    }
    if (api?.window_close) void api.window_close();
    else window.close();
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
      {/* 1. 莱茵标题栏（对齐 ShellTitleBar.qml） */}
      <AppShellTitleBar
        pinnedOnTop={pinnedOnTop}
        maximized={maximized}
        onTogglePin={togglePinWindow}
        onMinimize={minimizeWindow}
        onMaximize={maximizeWindow}
        onClose={closeWindow}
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
        syncDomains={syncDomains}
        autoUpdateEnabled={autoUpdateEnabled}
        onCancelSync={cancelActiveSync}
        onRunSync={runSync}
        onToggleAutoUpdate={handleToggleAutoUpdate}
        onOpenSyncConfig={() => {
          setSyncMenuOpen(false);
          openDialog("sync-config");
        }}
        onOpenShortcuts={() => setShortcutsOpen(true)}
        onOpenAbout={() => openDialog("about")}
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
          onSelectNav={setNav}
          onPrefetchNav={onPrefetchNav}
          onToggleNavCollapsed={toggleNavCollapsed}
          onOpenHangar={() => openDialog("hangar-settings")}
          onOpenChar={() => openDialog("char-settings")}
          onOpenSystem={() => openDialog("settings", 0)}
        />

        {/* 中间内容区 */}
        <main className="relative flex-1 min-w-0 min-h-0 overflow-hidden bg-[var(--bg-dark)]">
          <RhineBackground />
          <div className="relative z-10 w-full h-full min-h-0 flex flex-col overflow-hidden">
            <UpdateBanner />
            <div className="flex-1 min-h-0 overflow-hidden">{children}</div>
            <StarNudgeBanner appVersion={appVersion} />
          </div>
          <RhineTransitionOverlay />
          <RhineToastOverlay />
        </main>

        {/* 右侧停靠 AI 助手边栏（可见拖拽条，宽度 340px~70%，双击重置为 420px；极窄视口自动改为覆盖抽屉） */}
        {aiOpen && !aiOverlayMode && (
          <>
            <div
              onMouseDown={startAiResize}
              onDoubleClick={() => setAiWidth(420)}
              title={t("common.shell.aiSidebarResizeHint")}
              className="group w-[8px] -ml-[4px] z-20 shrink-0 cursor-col-resize flex items-center justify-center bg-transparent hover:bg-[var(--primary)]/15 transition-colors select-none"
            >
              <span className="w-[2px] h-10 rounded-full bg-[var(--border)] group-hover:bg-[var(--primary)] group-hover:h-16 transition-all" />
            </div>
            <aside
              style={{ width: effectiveAiWidth }}
              className="shrink-0 h-full border-l border-[var(--border)] bg-[var(--bg-surface)] flex flex-col min-h-0"
            >
              {aiOverlay}
            </aside>
          </>
        )}
        {aiOpen && aiOverlayMode && (
          <div className="fixed inset-y-0 right-0 z-40 flex flex-col bg-[var(--bg-surface)] border-l border-[var(--border)] shadow-2xl" style={{ width: effectiveAiWidth, maxWidth: "calc(100vw - 56px)" }}>
            {aiOverlay}
          </div>
        )}
      </div>

      {/* 4. 状态栏（对齐 ShellStatusBar.qml） */}
      <AppShellStatusBar
        activeJob={activeJob}
        statusText={statusText}
        appVersion={appVersion}
        onOpenAbout={() => openDialog("about")}
      />

      <Suspense fallback={null}>
        <OnboardingTourOverlay />
        {shortcutsOpen && (
          <ShortcutHelpDialog open={shortcutsOpen} onOpenChange={setShortcutsOpen} />
        )}
        {activeDialog === "settings" && <SettingsDialog />}
        {activeDialog === "about" && <AboutDialog />}
        {activeDialog === "sync-config" && (
          <SyncConfigDialog
            onSaved={() => {
              refreshSyncStatus();
              void hydrate();
            }}
          />
        )}
        {activeDialog === "char-settings" && <CharSettingsDialog />}
        {activeDialog === "hangar-settings" && <HangarSettingsDialog />}
        {activeDialog === "init-wizard" && (
          <InitWizardDialog
            open={activeDialog === "init-wizard"}
            onOpenChange={(o) => {
              if (!o) useShellStore.getState().closeDialog();
            }}
            onOpenChar={() => openDialog("char-settings")}
            onOpenHangar={() => openDialog("hangar-settings")}
            onTriggerSync={(domain) => void runSync(domain, false)}
          />
        )}
      </Suspense>
      <CloseActionDialog
        open={closeDialogOpen}
        onOpenChange={setCloseDialogOpen}
        onChoose={handleCloseActionChoose}
      />
      <RhineConfirmHost />
    </div>
  );
};
