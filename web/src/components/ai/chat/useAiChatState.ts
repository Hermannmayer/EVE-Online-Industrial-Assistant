/**
 * AI 助手停靠栏的会话、消息、用量与提案状态，以及加载与滚动副作用。
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { apiGet } from "../../../lib/api";
import { getProposalPid, normalizeMsg } from "./helpers";
import type {
  AiProposal,
  AppliedUndoState,
  ChatMsg,
  ProposalDraftState,
  SessionSummary,
  UsageResp,
} from "./types";

interface UseAiChatStateParams {
  aiOpen: boolean;
  settingsChangedVer: number;
}

export function useAiChatState({ aiOpen, settingsChangedVer }: UseAiChatStateParams) {
  const [aiConfigured, setAiConfigured] = useState<boolean | null>(null);
  const [aiModelName, setAiModelName] = useState<string>("");
  const [supportsImage, setSupportsImage] = useState<boolean>(false);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string>("");
  const [messages, setMessages] = useState<ChatMsg[]>([]);
  const [input, setInput] = useState("");
  const [pastedImage, setPastedImage] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [statusText, setStatusText] = useState("");
  const [showScrollBottom, setShowScrollBottom] = useState(false);
  const [scanTick, setScanTick] = useState(0);

  // Usage / Context window / Compact banner
  const [usage, setUsage] = useState<UsageResp | null>(null);
  const [bannerDismissed, setBannerDismissed] = useState(false);
  const [compacting, setCompacting] = useState(false);

  // Multi-proposal card state keyed by pid
  const [proposals, setProposals] = useState<Record<string, AiProposal>>({});
  const [proposalDrafts, setProposalDrafts] = useState<Record<string, ProposalDraftState>>({});
  const [appliedUndoMap, setAppliedUndoMap] = useState<Record<string, AppliedUndoState>>({});

  const scrollRef = useRef<HTMLDivElement>(null);
  const autoFollowRef = useRef(true);
  const abortRef = useRef<AbortController | null>(null);
  const activeReqIdRef = useRef<string>("");
  const fileInputRef = useRef<HTMLInputElement>(null);

  const upsertProposal = useCallback((next: AiProposal) => {
    const pid = getProposalPid(next);
    const normalized: AiProposal = { ...next, pid, proposal_id: next.proposal_id || pid };
    const checked: Record<number, boolean> = {};
    const buyThresholds: Record<number, string> = {};
    const sellThresholds: Record<number, string> = {};
    const items = Array.isArray(normalized.items) ? normalized.items : [];
    items.forEach((it, i) => {
      checked[i] = true;
      if (it.buy_threshold !== undefined && it.buy_threshold !== null) {
        buyThresholds[i] = String(it.buy_threshold);
      }
      if (it.sell_threshold !== undefined && it.sell_threshold !== null) {
        sellThresholds[i] = String(it.sell_threshold);
      }
    });
    setProposals((prev) => ({ ...prev, [pid]: normalized }));
    setProposalDrafts((prev) => ({
      ...prev,
      [pid]: {
        checked,
        runOverrides: {},
        buyThresholds,
        sellThresholds,
        busy: false,
      },
    }));
  }, []);

  const removeProposal = useCallback((pid: string) => {
    setProposals((prev) => {
      const next = { ...prev };
      delete next[pid];
      return next;
    });
    setProposalDrafts((prev) => {
      const next = { ...prev };
      delete next[pid];
      return next;
    });
    setAppliedUndoMap((prev) => {
      const next = { ...prev };
      delete next[pid];
      return next;
    });
  }, []);

  const clearAllProposals = useCallback(() => {
    setProposals({});
    setProposalDrafts({});
    setAppliedUndoMap({});
  }, []);

  const loadUsage = useCallback(async (sid?: string) => {
    const query = sid ? `?session_id=${encodeURIComponent(sid)}` : "";
    try {
      const res = await apiGet<UsageResp>(`/api/ai/usage${query}`);
      setUsage(res);
    } catch {
      // ignore if endpoint not ready
    }
  }, []);

  const loadSessions = useCallback(
    async (syncMessages = false) => {
      try {
        const res = await apiGet<{ items: SessionSummary[]; active_session_id?: string }>("/api/ai/sessions");
        const items = res.items || [];
        setSessions(items);
        const aid = res.active_session_id || items.find((s) => s.active)?.id || items[0]?.id || "";
        setActiveSessionId(aid);
        if (syncMessages && aid) {
          const mres = await apiGet<{ messages: Record<string, unknown>[] }>(
            `/api/ai/sessions/${encodeURIComponent(aid)}/messages`
          );
          setMessages(Array.isArray(mres.messages) ? mres.messages.map(normalizeMsg) : []);
          void loadUsage(aid);
        }
      } catch {
        // ignore
      }
    },
    [loadUsage]
  );

  useEffect(() => {
    void apiGet<{ configured: boolean; model: string; supports_image?: boolean }>("/api/ai/config")
      .then((res) => {
        setAiConfigured(Boolean(res.configured));
        setAiModelName(res.model || "");
        setSupportsImage(Boolean(res.supports_image));
      })
      .catch(() => {});
    void loadSessions(true);
    void loadUsage(activeSessionId || undefined);
  }, [loadSessions, loadUsage, settingsChangedVer]);

  // 展开时触发 420ms 激光扫描线动画
  useEffect(() => {
    if (aiOpen) {
      setScanTick((t) => t + 1);
    }
  }, [aiOpen]);

  const handleScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    const distFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    const nearBottom = distFromBottom < 48;
    autoFollowRef.current = nearBottom;
    setShowScrollBottom(!nearBottom);
  };

  const scrollToBottom = () => {
    const el = scrollRef.current;
    if (!el) return;
    el.scrollTop = el.scrollHeight;
    autoFollowRef.current = true;
    setShowScrollBottom(false);
  };

  useEffect(() => {
    if (autoFollowRef.current && scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, running, proposals]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  return {
    aiConfigured,
    setAiConfigured,
    aiModelName,
    setAiModelName,
    supportsImage,
    setSupportsImage,
    sessions,
    setSessions,
    activeSessionId,
    setActiveSessionId,
    messages,
    setMessages,
    input,
    setInput,
    pastedImage,
    setPastedImage,
    running,
    setRunning,
    statusText,
    setStatusText,
    showScrollBottom,
    setShowScrollBottom,
    scanTick,
    setScanTick,
    usage,
    setUsage,
    bannerDismissed,
    setBannerDismissed,
    compacting,
    setCompacting,
    proposals,
    setProposals,
    proposalDrafts,
    setProposalDrafts,
    appliedUndoMap,
    setAppliedUndoMap,
    scrollRef,
    autoFollowRef,
    abortRef,
    activeReqIdRef,
    fileInputRef,
    upsertProposal,
    removeProposal,
    clearAllProposals,
    loadUsage,
    loadSessions,
    handleScroll,
    scrollToBottom,
  };
}

export type AiChatState = ReturnType<typeof useAiChatState>;
