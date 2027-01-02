/**
 * 应用根装配：React Router（主壳层 + 独立 OS 置顶工具窗路由）、全局 SSE 事件监听与主题初始化。
 * 注意：SplashScreen 仅在 MainWorkspace 中渲染，绝不在独立小工具窗（/window/*）内播放！
 */

import React, { Suspense, lazy, useEffect, useRef, useState } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import i18n from "./i18n";
import { apiEventSourceUrl, apiGet } from "./lib/api";
import { appQueryClient } from "./lib/queryClient";
import {
  getApiBaseUrl,
  isDesktopEnv,
  openToolWindow,
  subscribeBackendReady,
  subscribeWindowEvent,
  waitForBackendReady,
} from "./lib/desktop";
import { subscribeAiBridge } from "./lib/aiBridge";
import { useShellStore, type JobSnapshot, type PriceFreshness } from "./stores/useShellStore";
import type { NavKey } from "./theme/tokens";
import { AppShell } from "./components/shell/AppShell";
import { ChildWindowTitleBar } from "./components/shell/ChildWindowTitleBar";
import { RhineToastOverlay } from "./components/shell/RhineOverlays";
import { RhineConfirmHost } from "./components/ui/RhineConfirmHost";
import { ErrorBoundary } from "./components/ui/ErrorBoundary";

const SplashScreen = lazy(() => import("./components/shell/SplashScreen").then((m) => ({ default: m.SplashScreen })));
const AiChatOverlay = lazy(() => import("./components/ai/AiChatOverlay").then((m) => ({ default: m.AiChatOverlay })));
const AiAssistantWindow = lazy(() => import("./pages/windows/AiAssistantWindow").then((m) => ({ default: m.AiAssistantWindow })));
const AppraisalPopoutWindow = lazy(() => import("./pages/windows/AppraisalPopoutWindow").then((m) => ({ default: m.AppraisalPopoutWindow })));
const NAV_PAGE_LOADERS: Record<NavKey, () => Promise<unknown>> = {
  dashboard: () => import("./pages/dashboard/FinancialDashboardPage"),
  query: () => import("./pages/query/QueryPage"),
  estimate: () => import("./pages/estimate/EstimatePage"),
  industry: () => import("./pages/industry/IndustryPage"),
  trade: () => import("./pages/trade/MarketTradeHubPage"),
  watchlist: () => import("./pages/monitor/MarketMonitorPage"),
  contract: () => import("./pages/contract/ContractPage"),
  storage: () => import("./pages/storage/StoragePage"),
};

const prefetchedNavPages = new Set<NavKey>();

function prefetchNavPage(key: NavKey): void {
  if (prefetchedNavPages.has(key)) return;
  prefetchedNavPages.add(key);
  void NAV_PAGE_LOADERS[key]?.().catch(() => {
    prefetchedNavPages.delete(key);
  });
}

const FinancialDashboardPage = lazy(() => import("./pages/dashboard/FinancialDashboardPage").then((m) => ({ default: m.FinancialDashboardPage })));
const QueryPage = lazy(() => import("./pages/query/QueryPage").then((m) => ({ default: m.QueryPage })));
const AllItemsBrowser = lazy(() => import("./pages/query/QueryPage").then((m) => ({ default: m.AllItemsBrowser })));
const InitWizardWindow = lazy(() => import("./components/dialogs/ExtendedDialogs").then((m) => ({ default: m.InitWizardWindow })));
const EstimatePage = lazy(() => import("./pages/estimate/EstimatePage").then((m) => ({ default: m.EstimatePage })));
const IndustryPage = lazy(() => import("./pages/industry/IndustryPage").then((m) => ({ default: m.IndustryPage })));
const MarketTradeHubPage = lazy(() => import("./pages/trade/MarketTradeHubPage").then((m) => ({ default: m.MarketTradeHubPage })));
const ContractPage = lazy(() => import("./pages/contract/ContractPage").then((m) => ({ default: m.ContractPage })));
const MarketMonitorPage = lazy(() => import("./pages/monitor/MarketMonitorPage").then((m) => ({ default: m.MarketMonitorPage })));
const StoragePage = lazy(() => import("./pages/storage/StoragePage").then((m) => ({ default: m.StoragePage })));
const CharSettingsDialog = lazy(() => import("./components/dialogs/ConfigDialogs").then((m) => ({ default: m.CharSettingsDialog })));
const HangarSettingsDialog = lazy(() => import("./components/dialogs/ConfigDialogs").then((m) => ({ default: m.HangarSettingsDialog })));
const LauncherWindow = lazy(() => import("./pages/windows/LauncherAndProcurement").then((m) => ({ default: m.LauncherWindow })));
const ProcurementWindow = lazy(() => import("./pages/windows/LauncherAndProcurement").then((m) => ({ default: m.ProcurementWindow })));
const ManufacturableWindow = lazy(() => import("./pages/windows/CommerceWindows").then((m) => ({ default: m.ManufacturableWindow })));
const TradeCartWindow = lazy(() => import("./pages/windows/CommerceWindows").then((m) => ({ default: m.TradeCartWindow })));
const BlueprintsSummaryWindow = lazy(() => import("./pages/windows/ViewerWindows").then((m) => ({ default: m.BlueprintsSummaryWindow })));
const CharUsageWindow = lazy(() => import("./pages/windows/ViewerWindows").then((m) => ({ default: m.CharUsageWindow })));
const CompareItemsWindow = lazy(() => import("./pages/windows/ViewerWindows").then((m) => ({ default: m.CompareItemsWindow })));
const CostBreakdownWindow = lazy(() => import("./pages/windows/ViewerWindows").then((m) => ({ default: m.CostBreakdownWindow })));
const MarketAdviceWindow = lazy(() => import("./pages/windows/ViewerWindows").then((m) => ({ default: m.MarketAdviceWindow })));
const MaterialCoverageWindow = lazy(() => import("./pages/windows/ViewerWindows").then((m) => ({ default: m.MaterialCoverageWindow })));
const MaterialsSummaryWindow = lazy(() => import("./pages/windows/ViewerWindows").then((m) => ({ default: m.MaterialsSummaryWindow })));
const OutputsSummaryWindow = lazy(() => import("./pages/windows/ViewerWindows").then((m) => ({ default: m.OutputsSummaryWindow })));
const PlanMaterialsWindow = lazy(() => import("./pages/windows/ViewerWindows").then((m) => ({ default: m.PlanMaterialsWindow })));
const ResearchCostWindow = lazy(() => import("./pages/windows/ViewerWindows").then((m) => ({ default: m.ResearchCostWindow })));

const RouteFallback: React.FC = () => <div className="w-full h-full bg-[var(--bg-dark)]" />;

const VALID_NAV_KEYS = new Set<NavKey>(["dashboard", "query", "estimate", "industry", "trade", "watchlist", "contract", "storage"]);

const MainWorkspace: React.FC = () => {
  const activeNav = useShellStore((s) => s.activeNav);
  const aiWidth = useShellStore((s) => s.aiWidth);
  const setAiWidth = useShellStore((s) => s.setAiWidth);
  const setAiOpen = useShellStore((s) => s.setAiOpen);
  const setNav = useShellStore((s) => s.setNav);
  const setAiPendingFilter = useShellStore((s) => s.setAiPendingFilter);
  const mountedNavsRef = useRef<Set<NavKey>>(new Set([activeNav]));
  mountedNavsRef.current.add(activeNav);
  const mountedNavs = mountedNavsRef.current;

  useEffect(() => {
    const orderedKeys: NavKey[] = ["industry", "watchlist", "trade", "contract", "storage", "estimate", "query"];
    let cancelled = false;
    let idleId: number | null = null;
    const timer = window.setTimeout(() => {
      if (cancelled) return;
      const runPrefetch = () => {
        if (cancelled) return;
        for (const key of orderedKeys) {
          if (key !== activeNav) prefetchNavPage(key);
        }
      };
      if (typeof window.requestIdleCallback === "function") {
        idleId = window.requestIdleCallback(runPrefetch, { timeout: 2500 });
      } else {
        runPrefetch();
      }
    }, 1200);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
      if (idleId !== null && typeof window.cancelIdleCallback === "function") {
        window.cancelIdleCallback(idleId);
      }
    };
    // 仅在主工作区首次挂载后预热其余主页面 chunk
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    return subscribeAiBridge((msg) => {
      if (msg.type === "ai_popout_opened") {
        setAiOpen(false);
      } else if (msg.type === "ai_popout_closed") {
        setAiOpen(true);
      } else if (msg.type === "ai_ui_action") {
        const navRaw = String(msg.nav || "").trim() as NavKey;
        if (VALID_NAV_KEYS.has(navRaw)) {
          setNav(navRaw);
          if (msg.filters || msg.entity) {
            setAiPendingFilter({ nav: navRaw, filters: msg.filters, entity: msg.entity, ts: msg.ts });
          }
        }
      }
    });
  }, [setAiOpen, setNav, setAiPendingFilter]);

  const handleToggleWidthPreset = () => {
    const half = Math.round(window.innerWidth * 0.5);
    if (aiWidth < 520) setAiWidth(Math.min(680, half));
    else if (aiWidth < Math.max(760, half - 40)) setAiWidth(half);
    else setAiWidth(420);
  };

  const handlePopoutAi = () => {
    setAiOpen(false);
    void openToolWindow("ai-assistant", "/window/ai", i18n.t("windows.titles.aiAssistant"), 920, 720, false);
  };

  const panelClass = (key: NavKey) => (activeNav === key ? "w-full h-full min-h-0" : "hidden");

  return (
    <>
      <Suspense fallback={null}>
        <SplashScreen />
      </Suspense>
      <AppShell
        onPrefetchNav={prefetchNavPage}
        aiOverlay={
          <Suspense fallback={null}>
            <AiChatOverlay onToggleWidthPreset={handleToggleWidthPreset} onPopout={handlePopoutAi} />
          </Suspense>
        }
      >
        <ErrorBoundary>
          {mountedNavs.has("dashboard") && (
            <div className={panelClass("dashboard")}>
              <Suspense fallback={<RouteFallback />}>
                <FinancialDashboardPage active={activeNav === "dashboard"} />
              </Suspense>
            </div>
          )}
          {mountedNavs.has("query") && (
            <div className={panelClass("query")}>
              <Suspense fallback={<RouteFallback />}>
                <QueryPage active={activeNav === "query"} />
              </Suspense>
            </div>
          )}
          {mountedNavs.has("estimate") && (
            <div className={panelClass("estimate")}>
              <Suspense fallback={<RouteFallback />}>
                <EstimatePage active={activeNav === "estimate"} />
              </Suspense>
            </div>
          )}
          {mountedNavs.has("industry") && (
            <div className={panelClass("industry")}>
              <Suspense fallback={<RouteFallback />}>
                <IndustryPage active={activeNav === "industry"} />
              </Suspense>
            </div>
          )}
          {mountedNavs.has("trade") && (
            <div className={panelClass("trade")}>
              <Suspense fallback={<RouteFallback />}>
                <MarketTradeHubPage active={activeNav === "trade"} />
              </Suspense>
            </div>
          )}
          {mountedNavs.has("watchlist") && (
            <div className={panelClass("watchlist")}>
              <Suspense fallback={<RouteFallback />}>
                <MarketMonitorPage active={activeNav === "watchlist"} />
              </Suspense>
            </div>
          )}
          {mountedNavs.has("contract") && (
            <div className={panelClass("contract")}>
              <Suspense fallback={<RouteFallback />}>
                <ContractPage active={activeNav === "contract"} />
              </Suspense>
            </div>
          )}
          {mountedNavs.has("storage") && (
            <div className={panelClass("storage")}>
              <Suspense fallback={<RouteFallback />}>
                <StoragePage active={activeNav === "storage"} />
              </Suspense>
            </div>
          )}
        </ErrorBoundary>
      </AppShell>
    </>
  );
};

export const ChildWindowFrame: React.FC<{ title?: string; titleKey?: string; children: React.ReactNode }> = ({
  title,
  titleKey,
  children,
}) => {
  const activeDialog = useShellStore((s) => s.activeDialog);
  const [maximized, setMaximized] = useState(false);
  const [, setLangVersion] = useState(0);

  useEffect(() => {
    const onLangChanged = () => setLangVersion((v) => v + 1);
    i18n.on("languageChanged", onLangChanged);
    return () => {
      i18n.off("languageChanged", onLangChanged);
    };
  }, []);

  const resolvedTitle = titleKey ? i18n.t(titleKey) : title;
  return (
    <div
      className={`relative flex flex-col w-screen h-screen overflow-hidden bg-[var(--bg-dark)] text-[var(--text-primary)] ${
        maximized ? "" : "border border-[var(--border)]"
      }`}
    >
      <ChildWindowTitleBar title={resolvedTitle} onMaximizedChange={setMaximized} />
      <div className="relative flex-1 min-h-0 overflow-hidden">
        <ErrorBoundary>
          <Suspense fallback={<RouteFallback />}>{children}</Suspense>
        </ErrorBoundary>
        <Suspense fallback={null}>
          {activeDialog === "char-settings" && <CharSettingsDialog />}
          {activeDialog === "hangar-settings" && <HangarSettingsDialog />}
        </Suspense>
        <RhineToastOverlay offsetTop={12} avoidAiDock={false} />
        <RhineConfirmHost />
      </div>
    </div>
  );
};

export default function App() {
  const hydrate = useShellStore((s) => s.hydrate);
  const setPriceFreshness = useShellStore((s) => s.setPriceFreshness);
  const upsertActiveJob = useShellStore((s) => s.upsertActiveJob);
  const removeActiveJob = useShellStore((s) => s.removeActiveJob);
  const reconcileActiveJobs = useShellStore((s) => s.reconcileActiveJobs);
  const setStatusText = useShellStore((s) => s.setStatusText);
  const pushToast = useShellStore((s) => s.pushToast);
  const bumpEvent = useShellStore((s) => s.bumpEvent);

  useEffect(() => {
    void hydrate();
  }, [hydrate]);

  useEffect(() => {
    const isEditable = (target: EventTarget | null) => {
      const el = target as HTMLElement | null;
      if (!el) return false;
      const tag = el.tagName?.toUpperCase();
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
      return Boolean(el.isContentEditable || el.closest('[contenteditable="true"]'));
    };

    const onContextMenu = (e: MouseEvent) => {
      if (e.defaultPrevented) return;
      if (isEditable(e.target)) return;
      e.preventDefault();
    };

    const onWheel = (e: WheelEvent) => {
      if (e.ctrlKey || e.metaKey) e.preventDefault();
    };

    const onKeyDown = (e: KeyboardEvent) => {
      const ctrl = e.ctrlKey || e.metaKey;
      if (e.key === "F5" || (ctrl && (e.key === "r" || e.key === "R"))) {
        e.preventDefault();
        return;
      }
      if (e.altKey && (e.key === "ArrowLeft" || e.key === "ArrowRight")) {
        e.preventDefault();
        return;
      }
      if (ctrl && (e.key === "+" || e.key === "-" || e.key === "=" || e.key === "0")) {
        e.preventDefault();
      }
    };

    const onDragStart = (e: DragEvent) => {
      if (isEditable(e.target)) return;
      e.preventDefault();
    };

    window.addEventListener("contextmenu", onContextMenu);
    window.addEventListener("wheel", onWheel, { passive: false });
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("dragstart", onDragStart);
    return () => {
      window.removeEventListener("contextmenu", onContextMenu);
      window.removeEventListener("wheel", onWheel);
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("dragstart", onDragStart);
    };
  }, []);

  useEffect(() => {
    const dispatchPrompt = (rawPrompt: unknown) => {
      const prompt = typeof rawPrompt === "string" ? rawPrompt.trim() : "";
      if (!prompt) return;
      const store = useShellStore.getState();
      store.setAiOpen(true);
      store.askAi(prompt);
      window.dispatchEvent(new CustomEvent("eve-ask-ai", { detail: { prompt } }));
    };
    const onStorage = (e: StorageEvent) => {
      if (e.key !== "eve_ask_ai_bridge" || !e.newValue) return;
      try {
        dispatchPrompt((JSON.parse(e.newValue) as { prompt?: string })?.prompt);
      } catch {
        // ignore malformed bridge payload
      }
    };
    const unsubIpc = subscribeWindowEvent("ask_ai", (payload) => {
      dispatchPrompt((payload as { prompt?: string } | null)?.prompt);
    });
    window.addEventListener("storage", onStorage);
    return () => {
      unsubIpc();
      window.removeEventListener("storage", onStorage);
    };
  }, []);

  useEffect(() => {
    let pollTimer: number | null = null;
    let cancelled = false;

    const syncJobs = () => {
      void apiGet<{ jobs?: JobSnapshot[] } | JobSnapshot[]>("/api/system/jobs?limit=15")
        .then((res) => {
          if (cancelled) return;
          const list = Array.isArray(res) ? res : Array.isArray(res?.jobs) ? res.jobs : [];
          reconcileActiveJobs(list);
        })
        .catch(() => {
          // ignore transient polling failure
        });
    };

    const stopPoll = () => {
      if (pollTimer !== null) {
        window.clearInterval(pollTimer);
        pollTimer = null;
      }
    };

    const startPoll = () => {
      if (pollTimer !== null) return;
      pollTimer = window.setInterval(() => { if (!document.hidden) void syncJobs(); }, 5000);
    };

    let es: EventSource | null = null;
    const connectSse = () => {
      if (cancelled) return;
      if (es) es.close();
      es = new EventSource(apiEventSourceUrl("/api/events/stream"));
      es.onopen = () => {
        stopPoll();
        syncJobs();
      };
      es.onerror = () => {
        startPoll();
      };
      es.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data) as { event: string; data: Record<string, unknown> };
          if (msg.event === "price_freshness") {
            setPriceFreshness(msg.data as unknown as PriceFreshness);
          } else if (msg.event === "job_progress") {
            upsertActiveJob(msg.data as unknown as JobSnapshot);
          } else if (msg.event === "job_done") {
            const job = msg.data as unknown as JobSnapshot;
            if (job?.id) removeActiveJob(job.id);
            setStatusText(`${job.title}: ${job.status === "completed" ? i18n.t("events.done") : job.message || job.status}`);
            pushToast(
              job.title,
              job.status === "completed" ? i18n.t("events.backgroundDone") : job.error || job.message || job.status,
              job.status === "completed" ? "success" : job.status === "failed" ? "error" : "info"
            );
          } else if (msg.event === "prices_updated") {
            bumpEvent("prices_updated");
            pushToast(i18n.t("events.pricesTitle"), i18n.t("events.pricesMessage"), "success");
          } else if (msg.event === "query_orders_updated") {
            void appQueryClient.invalidateQueries({ queryKey: ["query"] });
            bumpEvent("query_orders_updated");
            const errs = Array.isArray(msg.data?.errors) ? msg.data.errors.map(String).filter(Boolean) : [];
            if (errs.length > 0) {
              pushToast(
                i18n.t("query.orderActions.esiSyncTitle"),
                errs.length === 1 ? errs[0] : `${errs[0]} (+${errs.length - 1})`,
                "warning"
              );
            }
          } else if (msg.event !== "connected") {
            bumpEvent(msg.event);
          }
        } catch {
          // ignore keep-alive or malformed frame
        }
      };
    };

    const unsubBackend = subscribeBackendReady(() => {
      connectSse();
    });
    if (isDesktopEnv() && !getApiBaseUrl()) {
      void waitForBackendReady()
        .then(() => connectSse())
        .catch(() => startPoll());
    } else {
      connectSse();
    }

    return () => {
      cancelled = true;
      unsubBackend();
      stopPoll();
      if (es) es.close();
    };
  }, [setPriceFreshness, upsertActiveJob, removeActiveJob, reconcileActiveJobs, setStatusText, pushToast, bumpEvent]);

  return (
    <BrowserRouter>
      <Routes>
        <Route
          path="/window/launcher"
          element={
            <ChildWindowFrame titleKey="windows.titles.launcher">
              <LauncherWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/procurement"
          element={
            <ChildWindowFrame titleKey="windows.titles.procurement">
              <ProcurementWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/trade-cart"
          element={
            <ChildWindowFrame titleKey="windows.titles.tradeCart">
              <TradeCartWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/manufacturable"
          element={
            <ChildWindowFrame titleKey="windows.titles.manufacturable">
              <ManufacturableWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/all-items"
          element={
            <ChildWindowFrame titleKey="windows.titles.allItems">
              <AllItemsBrowser standalone />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/plan-materials"
          element={
            <ChildWindowFrame titleKey="windows.titles.planMaterials">
              <PlanMaterialsWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/market-advice"
          element={
            <ChildWindowFrame titleKey="windows.titles.marketAdvice">
              <MarketAdviceWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/compare"
          element={
            <ChildWindowFrame titleKey="windows.titles.compare">
              <CompareItemsWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/cost-breakdown"
          element={
            <ChildWindowFrame titleKey="windows.titles.costBreakdown">
              <CostBreakdownWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/research-cost"
          element={
            <ChildWindowFrame titleKey="windows.titles.researchCost">
              <ResearchCostWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/summary/materials"
          element={
            <ChildWindowFrame titleKey="windows.titles.materialsSummary">
              <MaterialsSummaryWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/summary/outputs"
          element={
            <ChildWindowFrame titleKey="windows.titles.outputsSummary">
              <OutputsSummaryWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/summary/blueprints"
          element={
            <ChildWindowFrame titleKey="windows.titles.blueprintsSummary">
              <BlueprintsSummaryWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/char-usage"
          element={
            <ChildWindowFrame titleKey="windows.titles.charUsage">
              <CharUsageWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/material-coverage"
          element={
            <ChildWindowFrame titleKey="windows.titles.materialCoverage">
              <MaterialCoverageWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/ai"
          element={
            <ChildWindowFrame titleKey="windows.titles.aiAssistant">
              <AiAssistantWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/appraisal"
          element={
            <ChildWindowFrame titleKey="windows.appraisal.title">
              <AppraisalPopoutWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/init-wizard"
          element={
            <ChildWindowFrame titleKey="windows.titles.initWizard">
              <InitWizardWindow />
            </ChildWindowFrame>
          }
        />
        <Route path="*" element={<MainWorkspace />} />
      </Routes>
    </BrowserRouter>
  );
}
