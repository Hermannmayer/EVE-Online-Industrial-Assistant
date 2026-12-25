/**
 * 主壳层 AppShell：像素级对齐 ui_qml/qml/shell/Main.qml（标题栏 / 工具行 / 折叠侧栏 / 内容区 / AI 停靠栏 / 状态栏）。
 */

import React, { useEffect, useRef, useState } from "react";
import { motion } from "motion/react";
import { NAV_ITEMS, TRADE_HUBS } from "../../theme/tokens";
import { useShellStore } from "../../stores/useShellStore";
import { getDesktopApi, type WindowResizeEdge } from "../../lib/desktop";
import { apiGet, apiSend } from "../../lib/api";
import { RhineIcon } from "../ui/RhineIcon";
import { useIsDesktop, WindowPinButton } from "../ui/RhineControls";
import { RhineBackground } from "./RhineBackground";
import { RhineToastOverlay, RhineTransitionOverlay } from "./RhineOverlays";
import { RhineConfirmHost } from "../ui/RhineConfirmHost";
import { SettingsDialog } from "../dialogs/SettingsDialog";
import { CharSettingsDialog, HangarSettingsDialog } from "../dialogs/ConfigDialogs";
import { InitWizardDialog } from "../dialogs/ExtendedDialogs";

interface AppShellProps {
  children: React.ReactNode;
  aiOverlay?: React.ReactNode;
}

const HUB_NAMES = new Set<string>(TRADE_HUBS.map((h) => h.name));

function formatRegionLabel(regions: string[]): string {
  const valid = regions.filter((r) => HUB_NAMES.has(r));
  if (valid.length === HUB_NAMES.size && HUB_NAMES.size > 0) return "区域: 全部";
  if (valid.length === 0) return "区域: 无";
  if (valid.length <= 2) return `区域: ${valid.join(", ")}`;
  return `区域: ${valid.slice(0, 2).join(", ")} +${valid.length - 2}`;
}

function formatPriceAgeLabel(label: string): string {
  const trimmed = (label || "").trim();
  if (!trimmed) return "价格: 暂无数据";
  if (trimmed.startsWith("价格:") || trimmed.startsWith("价格：")) return trimmed;
  return `价格: ${trimmed}`;
}

export const AppShell: React.FC<AppShellProps> = ({ children, aiOverlay }) => {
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
      pushToast("数据同步", "已发送停止请求", "info");
    } catch (err) {
      pushToast("停止失败", String(err), "error");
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
      pushToast("窗口置顶", next ? "主窗口已启用 OS 级始终置顶" : "已取消始终置顶", "info");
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
      pushToast("数据同步", `已启动同步任务：${domain}`, "info");
    } catch (err) {
      pushToast("同步失败", String(err), "error");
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
    autoUpdateEnabled && autoUpdateInterval > 0 ? `每 ${autoUpdateInterval} 分钟` : "自动更新: 关";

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
      <header
        onMouseDown={handleHeaderMouseDown}
        onDoubleClick={handleHeaderDoubleClick}
        style={{ height: "max(32px, calc(var(--fs-md) + 16px))" }}
        className="relative shrink-0 flex items-center justify-between bg-[var(--bg-surface)]/90 select-none"
      >
        <div
          className="absolute top-0 left-0 right-0 h-[2px] pointer-events-none"
          style={{
            background:
              "linear-gradient(90deg, var(--primary) 0%, color-mix(in srgb, var(--primary) 35%, transparent) 38%, transparent 100%)",
          }}
        />
        <div className="flex items-center gap-2 pl-3 min-w-0">
          <img src="/assets/app.png" alt="" className="w-4 h-4 object-contain shrink-0" draggable={false} />
          <span
            className="font-bold tracking-wide text-[var(--text-bright)] truncate"
            style={{ fontSize: "var(--fs-md)" }}
          >
            EVE 商人助手
          </span>
          {pinnedOnTop && (
            <span
              className="px-1 py-0.2 rounded-[2px] font-mono font-bold bg-[var(--primary)]/20 text-[var(--primary)] border border-[var(--primary)]/50 shrink-0"
              style={{ fontSize: "calc(9px * var(--font-scale, 1))" }}
            >
              PIN
            </span>
          )}
          <span
            className="font-mono tracking-[0.12em] shrink-0"
            style={{
              fontSize: "calc(9px * var(--font-scale, 1))",
              color: "color-mix(in srgb, var(--primary) 72%, transparent)",
            }}
          >
            // RHINE LAB TERMINAL
          </span>
        </div>
        <div className="no-drag flex items-center h-full shrink-0">
          <div className="flex items-center px-1.5 h-full">
            <WindowPinButton
              compact
              pinned={pinnedOnTop}
              onToggle={() => void toggleOnTop()}
              title={pinnedOnTop ? "取消窗口置顶" : "窗口置顶（点击切换开/关）"}
            />
          </div>
          <button
            type="button"
            title="最小化"
            onClick={() => void getDesktopApi()?.window_minimize?.()}
            className="h-full w-10 flex items-center justify-center cursor-default text-[var(--text-primary)] hover:bg-[var(--bg-hover)] transition-colors"
          >
            <RhineIcon name="minus" size={14} />
          </button>
          <button
            type="button"
            title={maximized ? "还原" : "最大化"}
            onClick={() => void toggleMaximize()}
            className="h-full w-10 flex items-center justify-center cursor-default text-[var(--text-primary)] hover:bg-[var(--bg-hover)] transition-colors"
          >
            <RhineIcon name={maximized ? "copy" : "square"} size={12} />
          </button>
          <button
            type="button"
            title="关闭"
            onClick={() => {
              const api = getDesktopApi();
              if (api?.window_close) void api.window_close();
              else window.close();
            }}
            className="h-full w-10 flex items-center justify-center cursor-default text-[var(--text-primary)] hover:bg-[var(--accent-red)] hover:text-white transition-colors"
          >
            <RhineIcon name="x" size={14} />
          </button>
        </div>
      </header>

      {/* 2. 工具行（已合并为单一「数据同步中心」胶囊） */}
      <div
        style={{ height: "max(36px, calc(var(--fs-base) + 24px))", fontSize: "var(--fs-base)" }}
        className="shrink-0 flex items-center justify-end gap-2 px-3 bg-[var(--bg-surface)]/90 border-b border-[var(--border)]"
      >
        <button
          type="button"
          onClick={toggleAi}
          title={aiConfigured ? "AI 助手 (Ctrl+/)" : "尚未配置 AI，点击前往设置"}
          style={{
            fontSize: "var(--fs-base)",
            color: aiOpen ? "var(--primary)" : "var(--text-primary)",
          }}
          className="flex items-center gap-1 px-2 py-1 rounded-[2px] bg-transparent border-0 hover:bg-[var(--bg-hover)] cursor-pointer transition-colors"
        >
          <RhineIcon name="star" size={13} />
          <span className="whitespace-nowrap">{aiOpen ? "隐藏 AI" : "AI 助手"}</span>
        </button>

        <div ref={syncMenuRef} className="relative">
          <button
            type="button"
            title="数据同步中心（行情 / 历史 / 工业指数 / LP / 区域与自动拉取）"
            onClick={() => {
              setSyncMenuOpen((v) => {
                const next = !v;
                if (next) refreshSyncStatus();
                return next;
              });
              setRegionMenuOpen(false);
            }}
            style={{
              fontSize: "var(--fs-base)",
              color: isSyncBusy ? "var(--accent-cyan)" : "var(--text-primary)",
            }}
            className="flex items-center gap-1.5 px-2.5 py-1 rounded-[2px] bg-[var(--bg-surface-light)]/70 border border-[var(--border)]/80 hover:bg-[var(--bg-hover)] cursor-pointer transition-colors"
          >
            {isSyncBusy ? (
              <RhineIcon name="arrows-clockwise" size={13} className="animate-spin text-[var(--accent-cyan)]" />
            ) : (
              <span
                className="inline-block w-2.5 h-2.5 rounded-full shrink-0"
                style={{ backgroundColor: freshnessColor }}
              />
            )}
            <span className="tabular-nums whitespace-nowrap" style={{ fontSize: "var(--fs-sm)" }}>
              {isSyncBusy
                ? `同步中 · ${activeSyncJob?.message || activeSyncJob?.title || "处理中"}`
                : `${formatPriceAgeLabel(priceFreshness.label)} · ${formatRegionLabel(updateRegions).replace(/^区域:\s*/, "")}`}
            </span>
            <RhineIcon name="caret-down" size={11} />
          </button>

          {syncMenuOpen && (
            <div
              style={{ fontSize: "var(--fs-base)" }}
              className="absolute right-0 top-full mt-1 z-50 w-80 bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl p-2 space-y-2"
            >
              {/* 段 1：主控按钮（运行中替换为进度 + 停止按钮） */}
              {isSyncBusy ? (
                <div className="flex items-center justify-between gap-2 px-2.5 py-2 rounded-[2px] bg-[var(--accent-cyan)]/10 border border-[var(--accent-cyan)]/40">
                  <div className="min-w-0 flex items-center gap-2">
                    <RhineIcon name="arrows-clockwise" size={13} className="animate-spin text-[var(--accent-cyan)] shrink-0" />
                    <span className="text-[12px] text-[var(--text-bright)] truncate">
                      {activeSyncJob?.message || activeSyncJob?.title || "正在同步…"}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => void cancelActiveSync()}
                    className="shrink-0 px-2 py-0.5 rounded-[2px] text-[11px] bg-[var(--accent-red)]/15 text-[var(--accent-red)] border border-[var(--accent-red)]/50 hover:bg-[var(--accent-red)]/25 cursor-pointer"
                  >
                    停止
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => void runSync("smart", false)}
                  className="w-full px-2.5 py-2 rounded-[2px] bg-[var(--primary)]/15 hover:bg-[var(--primary)]/25 border border-[var(--primary)]/50 cursor-pointer flex items-center justify-between gap-2 transition-colors"
                >
                  <span className="flex items-center gap-2 font-semibold text-[var(--text-bright)]">
                    <RhineIcon name="lightning" size={13} className="text-[var(--primary)]" />
                    智能增量同步
                  </span>
                  <span className="text-[11px] text-[var(--text-secondary)]">按过期项自动补齐</span>
                </button>
              )}

              {/* 段 2：5 个数据域（每域独立刷新，不再重复主按钮） */}
              {syncDomains.length > 0 && (
                <div className="space-y-0.5 border-t border-[var(--border)]/70 pt-1.5">
                  {syncDomains.map((d) => {
                    const raw = d as unknown as Record<string, unknown>;
                    const isFresh =
                      typeof raw.isFresh === "boolean"
                        ? raw.isFresh
                        : typeof raw.stale === "boolean"
                        ? !raw.stale
                        : false;
                    const rawAge =
                      typeof raw.ageText === "string" && raw.ageText
                        ? raw.ageText
                        : typeof raw.last_updated === "string" && raw.last_updated
                        ? raw.last_updated
                        : "";
                    const ageText = rawAge || (isFresh ? "新鲜" : "待更新");
                    const domainKey = String(raw.domain ?? raw.key ?? d.label);
                    return (
                      <div
                        key={domainKey}
                        style={{ fontSize: "var(--fs-sm)" }}
                        className="flex items-center justify-between gap-2 px-2 py-1 rounded-[2px] hover:bg-[var(--bg-hover)]/60"
                      >
                        <span className="truncate text-[var(--text-primary)]">
                          <span className={isFresh ? "text-[var(--accent-green)] mr-1" : "text-[var(--accent-yellow)] mr-1"}>
                            {isFresh ? "✓" : "•"}
                          </span>
                          {d.label}
                        </span>
                        <div className="flex items-center gap-1.5 shrink-0">
                          <span className={isFresh ? "text-[var(--accent-green)] tabular-nums" : "text-[var(--accent-yellow)] tabular-nums"}>
                            {ageText}
                          </span>
                          <button
                            type="button"
                            disabled={isSyncBusy}
                            onClick={() => void runSync(domainKey, true)}
                            className="px-1.5 py-0.5 rounded-[2px] text-[10px] border border-[var(--border)] text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:border-[var(--primary)] disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
                          >
                            刷新
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}

              {/* 段 3：内嵌行情拉取区域 & 自动更新配置 */}
              <div className="border-t border-[var(--border)]/70 pt-2 space-y-2">
                <div className="space-y-1">
                  <div className="text-[11px] text-[var(--text-secondary)] px-1">行情拉取区域（勾选要同步的星域）</div>
                  <div className="flex flex-wrap gap-1 px-1">
                    {TRADE_HUBS.map((hub) => {
                      const active = updateRegions.includes(hub.name);
                      return (
                        <button
                          key={hub.name}
                          type="button"
                          onClick={() => toggleRegion(hub.name)}
                          className={`px-2 py-0.5 rounded-[2px] text-[11px] border cursor-pointer flex items-center gap-1 transition-colors ${
                            active
                              ? "border-[var(--primary)] bg-[var(--primary)]/15 text-[var(--text-bright)]"
                              : "border-[var(--border)] bg-[var(--bg-surface)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                          }`}
                        >
                          <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ backgroundColor: hub.color }} />
                          {hub.name}
                        </button>
                      );
                    })}
                  </div>
                </div>
                <div className="flex items-center justify-between px-1 pt-0.5">
                  <span className="text-[11px] text-[var(--text-secondary)]">定时自动拉取实时行情</span>
                  <button
                    type="button"
                    onClick={toggleAutoUpdate}
                    style={{
                      color: autoUpdateEnabled ? "var(--accent-green)" : "var(--text-secondary)",
                    }}
                    className="flex items-center gap-1 px-2 py-0.5 rounded-[2px] text-[11px] border border-[var(--border)] hover:bg-[var(--bg-hover)] cursor-pointer"
                  >
                    <RhineIcon name="clock" size={11} />
                    <span>{autoUpdateText}</span>
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* 3. 主体区：左侧导航 + 中间内容区 + 右侧 AI 停靠栏 */}
      <div ref={bodyRef} className="flex-1 flex min-h-0 overflow-hidden">
        {/* 左侧导航栏（对齐 ShellNavPanel.qml） */}
        <motion.aside
          animate={{ width: navWidth }}
          transition={{ duration: 0.15, ease: "easeOut" }}
          className="shrink-0 flex flex-col bg-[var(--bg-surface)]/90 overflow-hidden"
        >
          {/* Logo 区（cell 呼吸径向光晕 + 四角 7px L 准星 / plate 切角铭牌 + 左侧 3×22 主色竖条） */}
          <button
            type="button"
            onClick={() => setRhineOption("logo_style", isPlate ? "cell" : "plate")}
            onMouseEnter={() => setLogoHovered(true)}
            onMouseLeave={() => setLogoHovered(false)}
            title="点击切换 Logo 样式 (Cell / Plate)"
            style={{ width: navCollapsed ? 44 : 132, height: navCollapsed ? 38 : 44 }}
            className="relative mx-auto mt-3 mb-3 flex items-center justify-center shrink-0 cursor-pointer bg-transparent border-0 p-0"
          >
            {isPlate ? (
              <>
                <svg
                  className="absolute inset-0 w-full h-full pointer-events-none"
                  viewBox={navCollapsed ? "0 0 44 38" : "0 0 132 44"}
                  preserveAspectRatio="none"
                >
                  <path
                    d={
                      navCollapsed
                        ? "M6 1 L43 1 L43 31 L37 37 L1 37 L1 6 Z"
                        : "M8 1 L131 1 L131 35 L123 43 L1 43 L1 8 Z"
                    }
                    fill="color-mix(in srgb, var(--bg-surface-light) 76%, transparent)"
                    stroke="color-mix(in srgb, var(--primary) 52%, transparent)"
                    strokeWidth="1"
                  />
                </svg>
                <span
                  className="absolute left-[3px] top-1/2 -translate-y-1/2 w-[3px] bg-[var(--primary)] pointer-events-none"
                  style={{ height: navCollapsed ? 18 : 22 }}
                />
              </>
            ) : (
              <span className="absolute inset-0 pointer-events-none">
                <span
                  className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 rounded-full"
                  style={{
                    width: navCollapsed ? 36 : 86,
                    height: navCollapsed ? 28 : 40,
                    background:
                      "radial-gradient(ellipse at center, color-mix(in srgb, var(--primary) 22%, transparent) 0%, transparent 72%)",
                    animation: "rhine-pulse-slow 4.4s ease-in-out infinite",
                  }}
                />
                <span
                  className="absolute top-0 w-[7px] h-[1px] transition-colors"
                  style={{ left: navCollapsed ? 2 : 12, backgroundColor: reticleColor }}
                />
                <span
                  className="absolute top-0 w-[1px] h-[7px] transition-colors"
                  style={{ left: navCollapsed ? 2 : 12, backgroundColor: reticleColor }}
                />
                <span
                  className="absolute top-0 w-[7px] h-[1px] transition-colors"
                  style={{ right: navCollapsed ? 2 : 12, backgroundColor: reticleColor }}
                />
                <span
                  className="absolute top-0 w-[1px] h-[7px] transition-colors"
                  style={{ right: navCollapsed ? 2 : 12, backgroundColor: reticleColor }}
                />
                <span
                  className="absolute bottom-0 w-[7px] h-[1px] transition-colors"
                  style={{ left: navCollapsed ? 2 : 12, backgroundColor: reticleColor }}
                />
                <span
                  className="absolute bottom-0 w-[1px] h-[7px] transition-colors"
                  style={{ left: navCollapsed ? 2 : 12, backgroundColor: reticleColor }}
                />
                <span
                  className="absolute bottom-0 w-[7px] h-[1px] transition-colors"
                  style={{ right: navCollapsed ? 2 : 12, backgroundColor: reticleColor }}
                />
                <span
                  className="absolute bottom-0 w-[1px] h-[7px] transition-colors"
                  style={{ right: navCollapsed ? 2 : 12, backgroundColor: reticleColor }}
                />
              </span>
            )}
            <img
              src={logoSrc}
              alt="Logo"
              className="relative z-10 object-contain"
              style={{
                maxHeight: navCollapsed ? 24 : 36,
                maxWidth: navCollapsed ? 32 : 114,
              }}
            />
          </button>

          {/* 7 个主导航项（图标常驻各自强调色 + 选中指示条恒为主色） */}
          <nav className="flex-1 flex flex-col gap-0 px-1 overflow-y-auto">
            {NAV_ITEMS.map((item) => {
              const active = activeNav === item.key;
              return (
                <button
                  key={item.key}
                  type="button"
                  onClick={() => setNav(item.key)}
                  title={navCollapsed ? item.label : undefined}
                  style={{
                    height: "max(28px, calc(var(--fs-base) + 16px))",
                    fontSize: "var(--fs-base)",
                    paddingLeft: navCollapsed ? 16 : 8,
                    paddingRight: navCollapsed ? 8 : 6,
                    borderColor: active
                      ? "color-mix(in srgb, var(--primary) 42%, transparent)"
                      : "transparent",
                  }}
                  className={`relative flex items-center gap-2 rounded-[2px] border cursor-pointer transition-colors ${
                    active
                      ? "bg-[var(--row-selected-bg)] text-[var(--text-bright)] font-semibold"
                      : "text-[var(--text-secondary)] hover:bg-[var(--row-hover-bg)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  {active && (
                    <motion.span
                      layoutId="nav-active-bar"
                      transition={{ type: "spring", stiffness: 420, damping: 28 }}
                      className="absolute left-0 top-1/2 -translate-y-1/2 w-[3px] h-4 rounded-[1px] bg-[var(--primary)]"
                    />
                  )}
                  <RhineIcon name={item.icon} size={16} color={item.accentVar} />
                  {!navCollapsed && <span className="truncate flex-1 text-left">{item.label}</span>}
                  {!navCollapsed && item.key === "watchlist" && aiAlertBadge > 0 && (
                    <span
                      style={{ fontSize: "var(--fs-xs)" }}
                      className="px-1 rounded-full bg-[var(--accent-red)] text-white"
                    >
                      {aiAlertBadge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>

          {/* 折叠按钮与底部 3 个快捷入口（移除上方多余分割线，18px 图标 + 详细 tooltip） */}
          <div className="px-1.5 pb-1 shrink-0">
            <button
              type="button"
              onClick={toggleNavCollapsed}
              title={navCollapsed ? "展开导航栏" : "收起导航栏以扩大工作区"}
              style={{ fontSize: "var(--fs-sm)", height: "max(24px, calc(var(--fs-sm) + 13px))" }}
              className="w-full mb-1 flex items-center justify-center text-[var(--text-secondary)] hover:bg-[var(--row-hover-bg)] hover:text-[var(--text-bright)] rounded-[2px] cursor-pointer transition-colors"
            >
              <span>{navCollapsed ? "»" : "« 收起侧栏"}</span>
            </button>
            {!navCollapsed && (
              <div className="flex items-center justify-center gap-0.5 h-[50px]">
                <button
                  type="button"
                  title="机库设置：所在星系 / 设施类型 / 改装件 / 设施税 / 默认机库"
                  onClick={() => openDialog("hangar-settings")}
                  style={{ fontSize: "var(--fs-xs)" }}
                  className="w-[46px] h-[46px] flex flex-col items-center justify-center gap-0.5 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] rounded-[2px] cursor-pointer transition-colors"
                >
                  <RhineIcon name="warehouse" size={18} />
                  <span>机库</span>
                </button>
                <button
                  type="button"
                  title="人物设置"
                  onClick={() => openDialog("char-settings")}
                  style={{ fontSize: "var(--fs-xs)" }}
                  className="w-[46px] h-[46px] flex flex-col items-center justify-center gap-0.5 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] rounded-[2px] cursor-pointer transition-colors"
                >
                  <RhineIcon name="user" size={18} />
                  <span>人物</span>
                </button>
                <button
                  type="button"
                  title="系统设置"
                  onClick={() => openDialog("settings", 0)}
                  style={{ fontSize: "var(--fs-xs)" }}
                  className="w-[46px] h-[46px] flex flex-col items-center justify-center gap-0.5 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] rounded-[2px] cursor-pointer transition-colors"
                >
                  <RhineIcon name="gear-six" size={18} />
                  <span>系统</span>
                </button>
              </div>
            )}
          </div>
        </motion.aside>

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
      <footer
        style={{
          height: "max(24px, calc(var(--fs-sm) + 13px))",
          fontSize: "var(--fs-sm)",
          borderTopColor: "color-mix(in srgb, var(--header-border) 65%, transparent)",
        }}
        className="shrink-0 flex items-center justify-between px-2.5 bg-[var(--bg-surface)] border-t text-[var(--text-secondary)]"
      >
        <div className="flex items-center gap-1.5 min-w-0">
          <span className="inline-block w-[5px] h-[5px] bg-[var(--primary)] shrink-0" />
          <span className="truncate">
            {activeJob ? `${activeJob.title}：${activeJob.message || activeJob.status}` : statusText}
          </span>
        </div>
        {activeJob && (
          <div className="relative w-[160px] h-[16px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] overflow-hidden shrink-0 ml-2">
            {activeJob.total > 0 ? (
              <div
                className="h-full bg-[var(--primary)] transition-all duration-150"
                style={{
                  width: `${Math.max(0, Math.min(100, Math.round((activeJob.current / activeJob.total) * 100)))}%`,
                }}
              />
            ) : (
              <div className="h-full w-[35%] bg-[var(--primary)] rhine-indeterminate" />
            )}
          </div>
        )}
      </footer>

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
