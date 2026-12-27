/** AI 助手停靠栏入口：读取 Shell Store 并组合会话状态 hooks 与视图。 */
import React from "react";
import { useShellStore } from "../../../stores/useShellStore";
import { AiChatOverlayView } from "./AiChatOverlayView";
import { useAiChat } from "./useAiChat";
import type { ShellStoreWithPills } from "./types";

export interface AiChatOverlayProps {
  standalone?: boolean;
  onToggleWidthPreset?: () => void;
  onPopout?: () => void;
  onDockBack?: () => void;
}

export const AiChatOverlay: React.FC<AiChatOverlayProps> = ({
  standalone = false,
  onToggleWidthPreset,
  onPopout,
  onDockBack,
}) => {
  const activeNav = useShellStore((s) => s.activeNav);
  const aiOpen = useShellStore((s) => s.aiOpen);
  const setNav = useShellStore((s) => s.setNav);
  const setAiOpen = useShellStore((s) => s.setAiOpen);
  const openDialog = useShellStore((s) => s.openDialog);
  const pushToast = useShellStore((s) => s.pushToast);
  const settingsChangedVer = useShellStore((s) => s.eventVersion.settings_changed || 0);
  const pendingPrompt = useShellStore((s) => s.pendingAiPrompt);
  const consumePendingAiPrompt = useShellStore((s) => s.consumePendingAiPrompt);
  const contextPills = useShellStore((s) => (s as ShellStoreWithPills).aiContextPills ?? []);
  const removeContextPill = useShellStore((s) => (s as ShellStoreWithPills).removeAiContextPill);
  const clearContextPills = useShellStore((s) => (s as ShellStoreWithPills).clearAiContextPills);

  const chat = useAiChat({
    activeNav,
    aiOpen: standalone ? true : aiOpen,
    settingsChangedVer,
    pendingPrompt,
    consumePendingAiPrompt,
    contextPills,
    removeContextPill,
    clearContextPills,
    setNav,
    openDialog,
    setAiOpen,
    pushToast,
  });

  return (
    <AiChatOverlayView
      {...chat}
      standalone={standalone}
      onToggleWidthPreset={onToggleWidthPreset}
      onPopout={onPopout}
      onDockBack={onDockBack}
    />
  );
};
