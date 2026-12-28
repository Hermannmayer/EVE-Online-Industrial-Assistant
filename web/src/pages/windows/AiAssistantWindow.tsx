/** 独立 OS 窗口版 AI 助手工作台（支持置顶、宽屏常驻历史抽屉与跨窗口遥控主窗）。 */
import React, { useEffect } from "react";
import { closeToolWindow, isDesktopEnv } from "../../lib/desktop";
import {
  clearAiPopoutAlive,
  markAiPopoutAlive,
  publishAiBridge,
  subscribeAiBridge,
} from "../../lib/aiBridge";
import { useShellStore } from "../../stores/useShellStore";
import { AiChatOverlay } from "../../components/ai/AiChatOverlay";

export const AiAssistantWindow: React.FC = () => {
  useEffect(() => {
    const desktop = isDesktopEnv();
    let heartbeatTimer: number | null = null;
    const onBeforeUnload = () => {
      clearAiPopoutAlive();
      publishAiBridge({ type: "ai_popout_closed", ts: Date.now() });
    };
    if (!desktop) {
      markAiPopoutAlive();
      publishAiBridge({ type: "ai_popout_opened", ts: Date.now() });
      heartbeatTimer = window.setInterval(() => {
        if (document.hidden) return;
        markAiPopoutAlive();
      }, 3000);
      window.addEventListener("beforeunload", onBeforeUnload);
    }

    const unsubscribe = subscribeAiBridge((msg) => {
      if (msg.type !== "ai_ask_prompt") return;
      const store = useShellStore.getState();
      if (Array.isArray(msg.pills) && msg.pills.length > 0) {
        for (const pill of msg.pills) {
          store.addAiContextPill(pill);
        }
      }
      useShellStore.setState({ aiOpen: true, pendingAiPrompt: msg.prompt });
    });

    return () => {
      if (heartbeatTimer !== null) window.clearInterval(heartbeatTimer);
      if (!desktop) {
        window.removeEventListener("beforeunload", onBeforeUnload);
        clearAiPopoutAlive();
        publishAiBridge({ type: "ai_popout_closed", ts: Date.now() });
      }
      unsubscribe();
    };
  }, []);

  const handleDockBack = () => {
    clearAiPopoutAlive();
    publishAiBridge({ type: "ai_popout_closed", ts: Date.now() });
    void closeToolWindow("ai-assistant");
  };

  return (
    <div className="w-full h-full min-h-0 flex flex-col bg-[var(--bg-surface)]">
      <AiChatOverlay standalone onDockBack={handleDockBack} />
    </div>
  );
};
