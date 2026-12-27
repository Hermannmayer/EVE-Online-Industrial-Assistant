/**
 * AI 助手停靠栏的状态与动作编排，并派生上下文用量、活跃会话与提案视图数据。
 */
import { useMemo } from "react";
import { useTranslation } from "react-i18next";
import type { useShellStore } from "../../../stores/useShellStore";
import type { NavKey } from "../../../theme/tokens";
import { DEFAULT_QUICK_PROMPTS, QUICK_PROMPTS_BY_PAGE } from "./constants";
import { formatUsageText } from "./helpers";
import type { AiContextPill } from "./types";
import { useAiChatActions } from "./useAiChatActions";
import { useAiChatState } from "./useAiChatState";
import { useAiChatStream } from "./useAiChatStream";

type ShellState = ReturnType<typeof useShellStore.getState>;

interface UseAiChatParams {
  activeNav: NavKey;
  aiOpen: boolean;
  settingsChangedVer: number;
  pendingPrompt: string | null;
  consumePendingAiPrompt: () => string | null;
  contextPills: AiContextPill[];
  removeContextPill?: (id: string) => void;
  clearContextPills?: () => void;
  setNav: ShellState["setNav"];
  openDialog: ShellState["openDialog"];
  setAiOpen: ShellState["setAiOpen"];
  pushToast: ShellState["pushToast"];
}

export function useAiChat({
  activeNav,
  aiOpen,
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
}: UseAiChatParams) {
  const { t } = useTranslation();
  const state = useAiChatState({ aiOpen, settingsChangedVer });
  const { stopStream, sendPrompt } = useAiChatStream({
    state,
    activeNav,
    contextPills,
    clearContextPills,
    pendingPrompt,
    consumePendingAiPrompt,
    setNav,
    pushToast,
  });
  const actions = useAiChatActions({ state, stopStream, pushToast });

  const quickPrompts = useMemo(
    () => (QUICK_PROMPTS_BY_PAGE[activeNav] || DEFAULT_QUICK_PROMPTS).map((key) => t(key)),
    [activeNav, t]
  );

  const activeSession = useMemo(
    () => state.sessions.find((s) => s.id === state.activeSessionId) || null,
    [state.sessions, state.activeSessionId]
  );

  const contextRatio = Math.min(
    1,
    Math.max(0, Number(state.usage?.context_usage_ratio ?? state.usage?.usage_ratio ?? 0))
  );
  const contextTokensText =
    state.usage?.context_tokens_text ||
    (state.usage?.context_tokens && state.usage?.context_window
      ? `${Math.round(state.usage.context_tokens / 1000)}K / ${Math.round(state.usage.context_window / 1000)}K (${Math.round(contextRatio * 100)}%)`
      : "");
  const contextCompacted = Boolean(state.usage?.context_compacted);
  const showContextBanner =
    !state.bannerDismissed &&
    (Boolean(state.usage?.suggest_new_session && state.usage?.context_banner_text) ||
      contextRatio >= 0.75 ||
      contextCompacted);
  const contextBannerText =
    state.usage?.context_banner_text ||
    (contextCompacted
      ? t("common.ai.context.compactedBanner")
      : t("common.ai.context.usageBanner", { percent: Math.round(contextRatio * 100) }));
  const usageText = formatUsageText(state.usage, t);
  const proposalEntries = Object.entries(state.proposals).filter(
    ([, p]) =>
      Boolean(p) &&
      ((Array.isArray(p.items) && p.items.length > 0) ||
        (Array.isArray(p.sub_proposals) && p.sub_proposals.length > 0) ||
        (Array.isArray(p.steps) && p.steps.length > 0))
  );
  const hasProposals = proposalEntries.length > 0;
  const isEmptySession = state.messages.length === 0;

  return {
    ...state,
    activeSession,
    stopStream: () => stopStream(),
    stopSessionStream: stopStream,
    sendPrompt,
    ...actions,
    quickPrompts,
    contextRatio,
    contextTokensText,
    contextCompacted,
    showContextBanner,
    contextBannerText,
    usageText,
    proposalEntries,
    hasProposals,
    isEmptySession,
    setNav,
    openDialog,
    setAiOpen,
    pushToast,
    contextPills,
    removeContextPill,
  };
}

export type AiChatController = ReturnType<typeof useAiChat>;
