/**
 * 应用根装配：React Router（主壳层 + 独立 OS 置顶工具窗路由）、全局 SSE 事件监听与主题初始化。
 * 注意：SplashScreen 仅在 MainWorkspace 中渲染，绝不在独立小工具窗（/window/*）内播放！
 */

import React, { useEffect } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { useShellStore, type JobSnapshot, type PriceFreshness } from "./stores/useShellStore";
import { AppShell } from "./components/shell/AppShell";
import { SplashScreen } from "./components/shell/SplashScreen";
import { RhineToastOverlay } from "./components/shell/RhineOverlays";
import { AiChatOverlay } from "./components/ai/AiChatOverlay";
import { QueryPage } from "./pages/query/QueryPage";
import { EstimatePage } from "./pages/estimate/EstimatePage";
import { IndustryPage } from "./pages/industry/IndustryPage";
import { TradePage } from "./pages/trade/TradePage";
import { ContractPage } from "./pages/contract/ContractPage";
import { MarketMonitorPage } from "./pages/monitor/MarketMonitorPage";
import { StoragePage } from "./pages/storage/StoragePage";
import { LauncherWindow, ProcurementWindow } from "./pages/windows/LauncherAndProcurement";
import { ManufacturableWindow, TradeCartWindow } from "./pages/windows/CommerceWindows";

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
  const setActiveJob = useShellStore((s) => s.setActiveJob);
  const setStatusText = useShellStore((s) => s.setStatusText);
  const pushToast = useShellStore((s) => s.pushToast);
  const bumpEvent = useShellStore((s) => s.bumpEvent);

  useEffect(() => {
    void hydrate();
  }, [hydrate]);

  useEffect(() => {
    const es = new EventSource("/api/events/stream");
    es.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data) as { event: string; data: Record<string, unknown> };
        if (msg.event === "price_freshness") {
          setPriceFreshness(msg.data as unknown as PriceFreshness);
        } else if (msg.event === "job_progress") {
          setActiveJob(msg.data as unknown as JobSnapshot);
        } else if (msg.event === "job_done") {
          const job = msg.data as unknown as JobSnapshot;
          setActiveJob(null);
          setStatusText(`${job.title}：${job.status === "completed" ? "完成" : job.message || job.status}`);
          pushToast(
            job.title,
            job.status === "completed" ? "后台任务已完成" : job.error || job.message || job.status,
            job.status === "completed" ? "success" : job.status === "failed" ? "error" : "info"
          );
        } else if (msg.event === "prices_updated") {
          bumpEvent("prices_updated");
          pushToast("行情已更新", "本地市场价格快照已刷新", "success");
        } else if (msg.event !== "connected") {
          bumpEvent(msg.event);
        }
      } catch {
        // ignore keep-alive or malformed frame
      }
    };
    return () => es.close();
  }, [setPriceFreshness, setActiveJob, setStatusText, pushToast, bumpEvent]);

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
        <Route path="*" element={<MainWorkspace />} />
      </Routes>
    </BrowserRouter>
  );
}
