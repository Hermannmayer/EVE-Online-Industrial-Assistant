/**
 * 主壳层 AppShell：1:1 复刻 ui_qml/qml/shell/Main.qml（标题栏 / 工具行 / 折叠侧栏 / 内容区 / AI 停靠栏 / 状态栏）。
 */

import React, { useEffect, useRef, useState } from "react";
import { motion } from "motion/react";
import { NAV_ITEMS, TRADE_HUBS } from "../../theme/tokens";
import { useShellStore } from "../../stores/useShellStore";
import { getDesktopApi, isDesktopEnv } from "../../lib/desktop";
import { apiGet, apiSend } from "../../lib/api";
import { RhineIcon } from "../ui/RhineIcon";
import { RhineBackground } from "./RhineBackground";
import { RhineToastOverlay, RhineTransitionOverlay } from "./RhineOverlays";
import { SettingsDialog } from "../dialogs/SettingsDialog";
import { CharSettingsDialog, HangarSettingsDialog } from "../dialogs/ConfigDialogs";

interface AppShellProps {
  children: React.ReactNode;
  aiOverlay?: React.ReactNode;
}

export const AppShell: React.FC<AppShellProps> = ({ children, aiOverlay }) => {
  const initialized = useShellStore((s) => s.initialized);
  const themeId = useShellStore((s) => s.themeId);
  const rhine = useShellStore((s) => s.rhine);
  const activeNav = useShellStore((s) => s.activeNav);
  const navCollapsed = useShellStore((s) => s.navCollapsed);
  const aiOpen = useShellStore((s) => s.aiOpen);
  const aiWidth = useShellStore((s) => s.aiWidth);
  const pinnedOnTop = useShellStore((s) => s.pinnedOnTop);
  const autoUpdateEnabled = useShellStore((s) => s.autoUpdateEnabled);
  const updateRegions = useShellStore((s) => s.updateRegions);
  const priceFreshness = useShellStore((s) => s.priceFreshness);
  const syncDomains = useShellStore((s) => s.syncDomains);
  const statusText = useShellStore((s) => s.statusText);
  const activeJob = useShellStore((s) => s.activeJob);
  const aiAlertBadge = useShellStore((s) => s.aiAlertBadge);

  const setNav = useShellStore((s) => s.setNav);
  const toggleNavCollapsed = useShellStore((s) => s.toggleNavCollapsed);
  const toggleAi = useShellStore((s) => s.toggleAi);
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
  const regionMenuRef = useRef<HTMLDivElement>(null);
  const syncMenuRef = useRef<HTMLDivElement>(null);
  const draggingAi = useRef(false);
  const prevSettingsTick = useRef(settingsTick);

  useEffect(() => {
    if (prevSettingsTick.current === settingsTick) return;
    prevSettingsTick.current = settingsTick;
    void hydrate();
  }, [settingsTick, hydrate]);

  const isSyncBusy = activeJob?.kind === "data_sync";

  const refreshSyncStatus = () => {
    void apiGet<typeof syncDomains>("/api/system/data-sync/status")
      .then((list) => {
        if (Array.isArray(list)) setSyncDomains(list);
      })
      .catch(() => {});
  };

  // 窄窗口自适应：宽度小于 1040px 时自动折叠左侧导航栏，释放内容区宽度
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

  // 全局快捷键 Ctrl+/ 切换右侧 AI 边栏 & Esc 关闭下拉菜单
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "/") {
        e.preventDefault();
        toggleAi();
      } else if (e.key === "Escape") {
        setRegionMenuOpen(false);
        setSyncMenuOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toggleAi]);

  // 点击下拉菜单外部自动关闭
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
    const startW = aiWidth;
    const onMove = (ev: MouseEvent) => {
      if (!draggingAi.current) return;
      const delta = startX - ev.clientX;
      setAiWidth(startW + delta);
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
    if (e.detail >= 2) return; // 双击走最大化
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
      : "var(--accent-red)";

  const logoSrc = themeId === "rhine-lab-light" ? "/assets/logo_light.png" : "/assets/logo_dark.png";
  const desktop = isDesktopEnv();

  return (
    <div className="flex flex-col w-screen h-screen overflow-hidden bg-[var(--bg-dark)] text-[var(--text-primary)]">
      {/* 1. 32px 莱茵标题栏（支持双击最大化 + 原生 Aero Snap 拖动交棒） */}
      <header
        onMouseDown={handleHeaderMouseDown}
        onDoubleClick={handleHeaderDoubleClick}
        className="relative h-8 shrink-0 flex items-center justify-between bg-[var(--bg-surface)] border-b border-[var(--border)] select-none pywebview-drag-region"
      >
        <div className="rhine-scanbar absolute top-0 left-0 right-0 pointer-events-none" />
        <div className="flex items-center gap-2 pl-3 text-[12px]">
          <span className="inline-block w-2 h-2 bg-[var(--primary)]" />
          <span className="font-semibold tracking-wide text-[var(--text-bright)]">EVE 商人助手</span>
          <span className="text-[10px] tracking-widest text-[var(--text-secondary)] font-mono">
            // RHINE LAB TERMINAL
          </span>
          {desktop && (
            <span className="text-[10px] px-1.5 py-0.2 bg-[var(--primary)]/15 text-[var(--primary)] border border-[var(--primary)]/40 rounded-[2px]">
              WEBVIEW2
            </span>
          )}
        </div>
        <div className="no-drag flex items-center h-full">
          <button
            type="button"
            title={pinnedOnTop ? "取消始终置顶" : "OS 级始终置顶"}
            onClick={() => void toggleOnTop()}
            className={`w-10 h-full flex items-center justify-center cursor-pointer hover:bg-[var(--bg-hover)] ${
              pinnedOnTop ? "text-[var(--primary)]" : "text-[var(--text-secondary)]"
            }`}
          >
            <RhineIcon name="push-pin" size={14} />
          </button>
          <button
            type="button"
            title="最小化到托盘"
            onClick={() => void getDesktopApi()?.window_hide_to_tray?.()}
            className="w-10 h-full flex items-center justify-center cursor-pointer text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]"
          >
            <RhineIcon name="bell" size={13} />
          </button>
          <button
            type="button"
            title="最小化"
            onClick={() => void getDesktopApi()?.window_minimize?.()}
            className="w-10 h-full flex items-center justify-center cursor-pointer text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]"
          >
            <RhineIcon name="minus" size={14} />
          </button>
          <button
            type="button"
            title={maximized ? "还原" : "最大化"}
            onClick={() => void toggleMaximize()}
            className="w-10 h-full flex items-center justify-center cursor-pointer text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]"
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
            className="w-10 h-full flex items-center justify-center cursor-pointer text-[var(--text-secondary)] hover:bg-[var(--accent-red)] hover:text-white"
          >
            <RhineIcon name="x" size={14} />
          </button>
        </div>
      </header>

      {/* 2. 36px 工具行 */}
      <div className="h-9 shrink-0 flex items-center justify-between px-3 bg-[var(--bg-surface)]/95 border-b border-[var(--border)] text-[12px]">
        <div className="flex items-center gap-3">
          {/* 区域多选下拉 */}
          <div ref={regionMenuRef} className="relative">
            <button
              type="button"
              onClick={() => {
                setRegionMenuOpen((v) => !v);
                setSyncMenuOpen(false);
              }}
              className="flex items-center gap-1.5 px-2 py-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] hover:border-[var(--primary)]/60 cursor-pointer"
            >
              <RhineIcon name="globe" size={13} className="text-[var(--primary)]" />
              <span>更新区域：{updateRegions.length} 个</span>
              <RhineIcon name="caret-down" size={11} className="text-[var(--text-secondary)]" />
            </button>
            {regionMenuOpen && (
              <div className="absolute left-0 top-full mt-1 z-50 w-44 bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl p-1">
                {TRADE_HUBS.map((hub) => (
                  <label
                    key={hub.name}
                    className="flex items-center gap-2 px-2 py-1.5 hover:bg-[var(--bg-hover)] cursor-pointer rounded-[2px]"
                  >
                    <input
                      type="checkbox"
                      checked={updateRegions.includes(hub.name)}
                      onChange={() => toggleRegion(hub.name)}
                    />
                    <span className="w-2 h-2 rounded-full" style={{ backgroundColor: hub.color }} />
                    <span>{hub.label}</span>
                  </label>
                ))}
              </div>
            )}
          </div>

          <div className="h-4 w-[1px] bg-[var(--border)]" />

          {/* 价格时效 */}
          <div className="flex items-center gap-1.5 text-[var(--text-secondary)]">
            <span className="inline-block w-2.5 h-2.5 rounded-full" style={{ backgroundColor: freshnessColor }} />
            <span className="tabular-nums">行情：{priceFreshness.label}</span>
          </div>

          {/* 自动更新开关 */}
          <button
            type="button"
            onClick={toggleAutoUpdate}
            className={`flex items-center gap-1 px-2 py-0.5 border rounded-[2px] cursor-pointer transition-colors ${
              autoUpdateEnabled
                ? "border-[var(--accent-green)]/50 text-[var(--accent-green)] bg-[var(--accent-green)]/10"
                : "border-[var(--border)] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]"
            }`}
          >
            <RhineIcon name="clock" size={12} />
            <span>{autoUpdateEnabled ? "自动更新: 开" : "自动更新: 关"}</span>
          </button>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={toggleAi}
            className={`flex items-center gap-1.5 px-2.5 py-1 border rounded-[2px] cursor-pointer transition-colors ${
              aiOpen
                ? "bg-[var(--primary)] text-[var(--text-on-primary)] border-[var(--primary)] font-medium"
                : "bg-[var(--bg-surface-light)] border-[var(--border)] hover:border-[var(--primary)]/60"
            }`}
            title="Ctrl+/ 快速切换 AI 助手"
          >
            <RhineIcon name="star" size={13} />
            <span>{aiOpen ? "隐藏 AI" : "AI 助手"}</span>
          </button>

          <div ref={syncMenuRef} className="relative">
            <button
              type="button"
              onClick={() => {
                setSyncMenuOpen((v) => {
                  const next = !v;
                  if (next) refreshSyncStatus();
                  return next;
                });
                setRegionMenuOpen(false);
              }}
              className="flex items-center gap-1.5 px-2.5 py-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] hover:border-[var(--primary)]/60 cursor-pointer"
            >
              <RhineIcon name="arrows-clockwise" size={13} className={isSyncBusy ? "animate-spin text-[var(--primary)]" : ""} />
              <span>{isSyncBusy ? "同步中…" : "数据同步"}</span>
              <RhineIcon name="caret-down" size={11} className="text-[var(--text-secondary)]" />
            </button>
            {syncMenuOpen && (
              <div className="absolute right-0 top-full mt-1 z-50 w-64 bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl p-1">
                <button
                  type="button"
                  disabled={isSyncBusy}
                  onClick={() => void runSync("smart", false)}
                  className="w-full text-left px-2.5 py-1.5 hover:bg-[var(--bg-hover)] disabled:opacity-45 disabled:cursor-not-allowed rounded-[2px] cursor-pointer flex items-center gap-2"
                >
                  <RhineIcon name="lightning" size={13} className="text-[var(--accent-yellow)]" />
                  {isSyncBusy ? "同步中…" : "智能增量同步"}
                </button>
                <button
                  type="button"
                  disabled={isSyncBusy}
                  onClick={() => void runSync("prices", true)}
                  className="w-full text-left px-2.5 py-1.5 hover:bg-[var(--bg-hover)] disabled:opacity-45 disabled:cursor-not-allowed rounded-[2px] cursor-pointer flex items-center gap-2"
                >
                  <RhineIcon name="arrows-clockwise" size={13} className="text-[var(--primary)]" />
                  {isSyncBusy ? "同步中…" : "拉取实时行情与 PLEX"}
                </button>
                {syncDomains.length > 0 && (
                  <>
                    <div className="my-1 border-t border-[var(--border)]" />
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
                        <button
                          key={domainKey}
                          type="button"
                          disabled={isSyncBusy}
                          onClick={() => void runSync(domainKey, true)}
                          className="w-full text-left px-2.5 py-1 hover:bg-[var(--bg-hover)] disabled:opacity-45 disabled:cursor-not-allowed rounded-[2px] cursor-pointer flex items-center justify-between text-[11px] gap-2"
                        >
                          <span className="truncate">{d.label}</span>
                          <span className={isFresh ? "text-[var(--accent-green)] shrink-0" : "text-[var(--accent-yellow)] shrink-0"}>
                            {ageText}
                          </span>
                        </button>
                      );
                    })}
                  </>
                )}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* 3. 主体区：左侧导航 + 中间内容区 + 右侧 AI 停靠栏 */}
      <div className="flex-1 flex min-h-0 overflow-hidden">
        {/* 左侧导航栏 */}
        <motion.aside
          animate={{ width: navCollapsed ? 56 : 160 }}
          transition={{ duration: 0.2, ease: "easeOut" }}
          className="shrink-0 flex flex-col bg-[var(--bg-surface)] border-r border-[var(--border)] overflow-hidden"
        >
          {/* Logo 区（点击切换 cell/plate，对齐 QML ShellSidebar） */}
          <button
            type="button"
            onClick={() => setRhineOption("logo_style", rhine.logo_style === "cell" ? "plate" : "cell")}
            title="点击切换 Logo 样式 (Cell / Plate)"
            className={`mx-2 my-2.5 p-2 flex items-center justify-center rounded-[2px] border cursor-pointer transition-all ${
              rhine.logo_style === "plate"
                ? "border-[var(--primary)] bg-[var(--bg-surface-light)] rhine-frame"
                : "border-[var(--border)]/60 bg-[var(--bg-dark)]/40 hover:border-[var(--primary)]/50"
            }`}
          >
            <img src={logoSrc} alt="Logo" className={`${navCollapsed ? "w-7 h-7" : "w-11 h-11"} object-contain`} />
          </button>

          {/* 7 个主导航项 */}
          <nav className="flex-1 flex flex-col gap-0.5 px-1.5 overflow-y-auto">
            {NAV_ITEMS.map((item) => {
              const active = activeNav === item.key;
              return (
                <button
                  key={item.key}
                  type="button"
                  onClick={() => setNav(item.key)}
                  title={navCollapsed ? item.label : undefined}
                  className={`relative flex items-center gap-2.5 px-2.5 py-2 rounded-[2px] text-[12px] cursor-pointer transition-colors ${
                    active
                      ? "bg-[var(--row-selected-bg)] text-[var(--text-bright)] font-medium"
                      : "text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  {active && (
                    <motion.span
                      layoutId="nav-active-bar"
                      transition={{ type: "spring", stiffness: 420, damping: 32 }}
                      className="absolute left-0 top-1 bottom-1 w-[3px] rounded-r-[2px]"
                      style={{ backgroundColor: item.accentVar }}
                    />
                  )}
                  <RhineIcon
                    name={item.icon}
                    size={16}
                    color={active ? item.accentVar : undefined}
                  />
                  {!navCollapsed && (
                    <span className="truncate flex-1 text-left">{item.label}</span>
                  )}
                  {!navCollapsed && item.key === "watchlist" && aiAlertBadge > 0 && (
                    <span className="px-1 text-[10px] rounded-full bg-[var(--accent-red)] text-white">
                      {aiAlertBadge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>

          {/* 底部折叠与 3 个快捷入口 */}
          <div className="border-t border-[var(--border)] p-1.5 space-y-1 shrink-0">
            <button
              type="button"
              onClick={toggleNavCollapsed}
              className="w-full flex items-center justify-center gap-1.5 py-1.5 text-[11px] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-bright)] rounded-[2px] cursor-pointer"
            >
              <span>{navCollapsed ? "»" : "« 收起侧栏"}</span>
            </button>
            {!navCollapsed && (
              <div className="grid grid-cols-3 gap-1">
                <button
                  type="button"
                  onClick={() => openDialog("hangar-settings")}
                  className="flex flex-col items-center py-1.5 text-[10px] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-bright)] rounded-[2px] border border-transparent hover:border-[var(--border)] cursor-pointer"
                >
                  <RhineIcon name="warehouse" size={14} className="mb-0.5" />
                  机库
                </button>
                <button
                  type="button"
                  onClick={() => openDialog("char-settings")}
                  className="flex flex-col items-center py-1.5 text-[10px] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-bright)] rounded-[2px] border border-transparent hover:border-[var(--border)] cursor-pointer"
                >
                  <RhineIcon name="user" size={14} className="mb-0.5" />
                  人物
                </button>
                <button
                  type="button"
                  onClick={() => openDialog("settings", 0)}
                  className="flex flex-col items-center py-1.5 text-[10px] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-bright)] rounded-[2px] border border-transparent hover:border-[var(--border)] cursor-pointer"
                >
                  <RhineIcon name="gear-six" size={14} className="mb-0.5" />
                  系统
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

        {/* 右侧停靠 AI 助手边栏 */}
        {aiOpen && (
          <>
            <div
              onMouseDown={startAiResize}
              className="w-1.5 shrink-0 cursor-col-resize bg-transparent hover:bg-[var(--primary)]/50 transition-colors"
            />
            <aside
              style={{ width: aiWidth }}
              className="shrink-0 h-full border-l border-[var(--border)] bg-[var(--bg-surface)] flex flex-col min-h-0"
            >
              {aiOverlay}
            </aside>
          </>
        )}
      </div>

      {/* 4. 24px 状态栏 */}
      <footer className="h-6 shrink-0 flex items-center justify-between px-3 bg-[var(--bg-surface)] border-t border-[var(--border)] text-[11px] text-[var(--text-secondary)]">
        <div className="flex items-center gap-2 min-w-0">
          <span className="inline-block w-1.5 h-1.5 bg-[var(--primary)] shrink-0" />
          <span className="truncate">{activeJob ? `${activeJob.title}：${activeJob.message || activeJob.status}` : statusText}</span>
        </div>
        <div className="flex items-center gap-3 shrink-0">
          {activeJob && (
            <div className="relative w-40 h-3.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] overflow-hidden">
              {activeJob.total > 0 ? (
                <div
                  className="h-full bg-[var(--primary)] transition-all duration-150"
                  style={{ width: `${Math.min(100, Math.round((activeJob.current / activeJob.total) * 100))}%` }}
                />
              ) : (
                <div className="h-full w-1/3 bg-[var(--primary)] rhine-indeterminate" />
              )}
            </div>
          )}
          <span className="font-mono text-[10px] opacity-65">RHINE // 2.0</span>
        </div>
      </footer>

      {/* 全局弹窗 */}
      <SettingsDialog />
      <CharSettingsDialog />
      <HangarSettingsDialog />
    </div>
  );
};
