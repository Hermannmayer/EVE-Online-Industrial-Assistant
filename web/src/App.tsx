/**
 * 应用根装配：React Router（主壳层 + 独立 OS 置顶工具窗路由）、全局 SSE 事件监听与主题初始化。
 * 注意：SplashScreen 仅在 MainWorkspace 中渲染，绝不在独立小工具窗（/window/*）内播放！
 */

import React, { useEffect } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { apiGet } from "./lib/api";
import { useShellStore, type JobSnapshot, type PriceFreshness } from "./stores/useShellStore";
import { AppShell } from "./components/shell/AppShell";
import { SplashScreen } from "./components/shell/SplashScreen";
import { RhineToastOverlay } from "./components/shell/RhineOverlays";
import { AiChatOverlay } from "./components/ai/AiChatOverlay";
import { AllItemsBrowser, QueryPage } from "./pages/query/QueryPage";
import { InitWizardWindow } from "./components/dialogs/ExtendedDialogs";
import { EstimatePage } from "./pages/estimate/EstimatePage";
import { IndustryPage } from "./pages/industry/IndustryPage";
import { TradePage } from "./pages/trade/TradePage";
import { ContractPage } from "./pages/contract/ContractPage";
import { MarketMonitorPage } from "./pages/monitor/MarketMonitorPage";
import { StoragePage } from "./pages/storage/StoragePage";
import { LauncherWindow, ProcurementWindow } from "./pages/windows/LauncherAndProcurement";
import { ManufacturableWindow, TradeCartWindow } from "./pages/windows/CommerceWindows";
import {
  BlueprintsSummaryWindow,
  CharUsageWindow,
  CompareItemsWindow,
  CostBreakdownWindow,
  MarketAdviceWindow,
  MaterialCoverageWindow,
  MaterialsSummaryWindow,
  OutputsSummaryWindow,
  PlanMaterialsWindow,
  ResearchCostWindow,
} from "./pages/windows/ViewerWindows";

const MainWorkspace: React.FC = () => {
  const activeNav = useShellStore((s) => s.activeNav);

  return (
    <>
      <SplashScreen />
      <AppShell aiOverlay={<AiChatOverlay />}>
        {activeNav === "query" && <QueryPage />}
        {activeNav === "estimate" && <EstimatePage />}
        {activeNav === "industry" && <IndustryPage />}
        {activeNav === "trade" && <TradePage />}
        {activeNav === "watchlist" && <MarketMonitorPage />}
        {activeNav === "contract" && <ContractPage />}
        {activeNav === "storage" && <StoragePage />}
      </AppShell>
    </>
  );
};

const ChildWindowFrame: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <div className="relative w-screen h-screen overflow-hidden bg-[var(--bg-dark)] text-[var(--text-primary)]">
    {children}
    <RhineToastOverlay offsetTop={44} avoidAiDock={false} />
  </div>
);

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
    const onStorage = (e: StorageEvent) => {
      if (e.key !== "eve_ask_ai_bridge" || !e.newValue) return;
      try {
        const payload = JSON.parse(e.newValue) as { prompt?: string };
        const prompt = typeof payload?.prompt === "string" ? payload.prompt.trim() : "";
        if (!prompt) return;
        const store = useShellStore.getState();
        store.setAiOpen(true);
        store.askAi(prompt);
        window.dispatchEvent(new CustomEvent("eve-ask-ai", { detail: { prompt } }));
      } catch {
        // ignore malformed bridge payload
      }
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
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
      pollTimer = window.setInterval(syncJobs, 5000);
    };

    const es = new EventSource("/api/events/stream");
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
          setStatusText(`${job.title}：${job.status === "completed" ? "完成" : job.message || job.status}`);
          pushToast(
            job.title,
            job.status === "completed" ? "后台任务已完成" : job.error || job.message || job.status,
            job.status === "completed" ? "success" : job.status === "failed" ? "error" : "info"
          );
        } else if (msg.event === "prices_updated") {
          bumpEvent("prices_updated");
          pushToast("行情已更新", "本地市场价格快照已刷新", "success");
        } else if (msg.event === "query_orders_updated") {
          bumpEvent("query_orders_updated");
        } else if (msg.event !== "connected") {
          bumpEvent(msg.event);
        }
      } catch {
        // ignore keep-alive or malformed frame
      }
    };
    return () => {
      cancelled = true;
      stopPoll();
      es.close();
    };
  }, [setPriceFreshness, upsertActiveJob, removeActiveJob, reconcileActiveJobs, setStatusText, pushToast, bumpEvent]);

  return (
    <BrowserRouter>
      <Routes>
        <Route
          path="/window/launcher"
          element={
            <ChildWindowFrame>
              <LauncherWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/procurement"
          element={
            <ChildWindowFrame>
              <ProcurementWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/trade-cart"
          element={
            <ChildWindowFrame>
              <TradeCartWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/manufacturable"
          element={
            <ChildWindowFrame>
              <ManufacturableWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/all-items"
          element={
            <ChildWindowFrame>
              <AllItemsBrowser standalone />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/plan-materials"
          element={
            <ChildWindowFrame>
              <PlanMaterialsWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/market-advice"
          element={
            <ChildWindowFrame>
              <MarketAdviceWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/compare"
          element={
            <ChildWindowFrame>
              <CompareItemsWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/cost-breakdown"
          element={
            <ChildWindowFrame>
              <CostBreakdownWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/research-cost"
          element={
            <ChildWindowFrame>
              <ResearchCostWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/summary/materials"
          element={
            <ChildWindowFrame>
              <MaterialsSummaryWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/summary/outputs"
          element={
            <ChildWindowFrame>
              <OutputsSummaryWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/summary/blueprints"
          element={
            <ChildWindowFrame>
              <BlueprintsSummaryWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/char-usage"
          element={
            <ChildWindowFrame>
              <CharUsageWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/material-coverage"
          element={
            <ChildWindowFrame>
              <MaterialCoverageWindow />
            </ChildWindowFrame>
          }
        />
        <Route
          path="/window/init-wizard"
          element={
            <ChildWindowFrame>
              <InitWizardWindow />
            </ChildWindowFrame>
          }
        />
        <Route path="*" element={<MainWorkspace />} />
      </Routes>
    </BrowserRouter>
  );
}
