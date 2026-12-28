/** 独立 OS 窗口版 AI 助手工作台（支持置顶、宽屏常驻历史抽屉与跨窗口遥控主窗）。 */
import React, { useEffect } from "react";
import { closeToolWindow } from "../../lib/desktop";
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
    markAiPopoutAlive();
    publishAiBridge({ type: "ai_popout_opened", ts: Date.now() });
    const heartbeatTimer = window.setInterval(() => {
      if (document.hidden) return;
      markAiPopoutAlive();
    }, 3000);
    const onBeforeUnload = () => {
      clearAiPopoutAlive();
      publishAiBridge({ type: "ai_popout_closed", ts: Date.now() });
    };
    window.addEventListener("beforeunload", onBeforeUnload);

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
      window.clearInterval(heartbeatTimer);
      window.removeEventListener("beforeunload", onBeforeUnload);
      unsubscribe();
      clearAiPopoutAlive();
      publishAiBridge({ type: "ai_popout_closed", ts: Date.now() });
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
