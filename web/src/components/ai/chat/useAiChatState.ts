/**
 * AI 助手停靠栏的多会话状态机：按 sessionId 隔离消息缓存、并行流式状态、未读完成标记与提案状态。
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { apiGet } from "../../../lib/api";
import { getProposalPid, normalizeMsg } from "./helpers";
import type {
  AiProposal,
  AppliedUndoState,
  ChatMsg,
  ExecutionMode,
  ProposalDraftState,
  SessionSummary,
  UsageResp,
} from "./types";

const EXECUTION_MODE_STORAGE_KEY = "eve_ai_execution_mode";

function readInitialExecutionMode(): ExecutionMode {
  if (typeof window === "undefined") return "confirm";
  try {
    const raw = window.localStorage.getItem(EXECUTION_MODE_STORAGE_KEY);
    return raw === "auto" ? "auto" : "confirm";
  } catch {
    return "confirm";
  }
}

interface UseAiChatStateParams {
  aiOpen: boolean;
  settingsChangedVer: number;
}

export function useAiChatState({ aiOpen, settingsChangedVer }: UseAiChatStateParams) {
  const [aiConfigured, setAiConfigured] = useState<boolean | null>(null);
  const [aiModelName, setAiModelName] = useState<string>("");
  const [supportsImage, setSupportsImage] = useState<boolean>(false);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [activeSessionId, setActiveSessionIdState] = useState<string>("");
  const [messagesBySession, setMessagesBySession] = useState<Record<string, ChatMsg[]>>({});
  const [runningBySession, setRunningBySession] = useState<Record<string, boolean>>({});
  const [unreadDoneSessions, setUnreadDoneSessions] = useState<Record<string, boolean>>({});
  const [executionMode, setExecutionModeState] = useState<ExecutionMode>(readInitialExecutionMode);
  const [input, setInput] = useState("");
  const [pastedImage, setPastedImage] = useState<string | null>(null);
  const [statusText, setStatusText] = useState("");
  const [showScrollBottom, setShowScrollBottom] = useState(false);
  const [scanTick, setScanTick] = useState(0);

  const [usage, setUsage] = useState<UsageResp | null>(null);
  const [bannerDismissed, setBannerDismissed] = useState(false);
  const [compacting, setCompacting] = useState(false);

  const [proposals, setProposals] = useState<Record<string, AiProposal>>({});
  const [proposalDrafts, setProposalDrafts] = useState<Record<string, ProposalDraftState>>({});
  const [appliedUndoMap, setAppliedUndoMap] = useState<Record<string, AppliedUndoState>>({});

  const scrollRef = useRef<HTMLDivElement>(null);
  const autoFollowRef = useRef(true);
  const abortMapRef = useRef<Record<string, AbortController>>({});
  const reqIdMapRef = useRef<Record<string, string>>({});
  const activeSessionIdRef = useRef<string>("");
  const runningBySessionRef = useRef<Record<string, boolean>>({});
  const hasLoadedSessionsRef = useRef(false);
  const sessionsReqIdRef = useRef(0);
  const fileInputRef = useRef<HTMLInputElement>(null);

  runningBySessionRef.current = runningBySession;

  const setActiveSessionId = useCallback((sid: string) => {
    activeSessionIdRef.current = sid;
    setActiveSessionIdState(sid);
  }, []);

  const setExecutionMode = useCallback((mode: ExecutionMode) => {
    setExecutionModeState(mode);
    try {
      window.localStorage.setItem(EXECUTION_MODE_STORAGE_KEY, mode);
    } catch {
      // ignore storage errors
    }
  }, []);

  const messages = useMemo(
    () => messagesBySession[activeSessionId] ?? [],
    [messagesBySession, activeSessionId]
  );

  const running = useMemo(
    () => Boolean(runningBySession[activeSessionId]),
    [runningBySession, activeSessionId]
  );

  const setSessionMessages = useCallback((sid: string, next: ChatMsg[]) => {
    setMessagesBySession((prev) => ({ ...prev, [sid]: next }));
  }, []);

  const updateSessionMessages = useCallback(
    (sid: string, updater: (prev: ChatMsg[]) => ChatMsg[]) => {
      setMessagesBySession((prev) => {
        const current = prev[sid] ?? [];
        const updated = updater(current);
        if (updated === current) return prev;
        return { ...prev, [sid]: updated };
      });
    },
    []
  );

  const setMessages = useCallback(
    (updater: ChatMsg[] | ((prev: ChatMsg[]) => ChatMsg[])) => {
      const sid = activeSessionIdRef.current;
      if (typeof updater === "function") {
        updateSessionMessages(sid, updater);
      } else {
        setSessionMessages(sid, updater);
      }
    },
    [setSessionMessages, updateSessionMessages]
  );

  const setSessionRunning = useCallback((sid: string, isRunning: boolean) => {
    if (isRunning) {
      runningBySessionRef.current = { ...runningBySessionRef.current, [sid]: true };
    } else if (sid in runningBySessionRef.current) {
      const nextRef = { ...runningBySessionRef.current };
      delete nextRef[sid];
      runningBySessionRef.current = nextRef;
    }
    setRunningBySession((prev) => {
      if (Boolean(prev[sid]) === isRunning) return prev;
      const next = { ...prev };
      if (isRunning) next[sid] = true;
      else delete next[sid];
      return next;
    });
  }, []);

  const markUnreadDone = useCallback((sid: string) => {
    if (!sid) return;
    setUnreadDoneSessions((prev) => (prev[sid] ? prev : { ...prev, [sid]: true }));
  }, []);

  const clearUnreadDone = useCallback((sid: string) => {
    if (!sid) return;
    setUnreadDoneSessions((prev) => {
      if (!prev[sid]) return prev;
      const next = { ...prev };
      delete next[sid];
      return next;
    });
  }, []);

  const migrateSessionKey = useCallback((fromSid: string, toSid: string) => {
    if (fromSid === toSid || !toSid) return;
    setMessagesBySession((prev) => {
      if (!(fromSid in prev)) return prev;
      const next = { ...prev };
      next[toSid] = next[fromSid];
      delete next[fromSid];
      return next;
    });
    setRunningBySession((prev) => {
      if (!(fromSid in prev)) return prev;
      const next = { ...prev };
      next[toSid] = next[fromSid];
      delete next[fromSid];
      return next;
    });
    if (abortMapRef.current[fromSid]) {
      abortMapRef.current[toSid] = abortMapRef.current[fromSid];
      delete abortMapRef.current[fromSid];
    }
    if (reqIdMapRef.current[fromSid]) {
      reqIdMapRef.current[toSid] = reqIdMapRef.current[fromSid];
      delete reqIdMapRef.current[fromSid];
    }
  }, []);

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

  const usageReqSeqRef = useRef(0);
  const loadUsage = useCallback(async (sid?: string) => {
    const seq = ++usageReqSeqRef.current;
    const query = sid ? `?session_id=${encodeURIComponent(sid)}` : "";
    try {
      const res = await apiGet<UsageResp>(`/api/ai/usage${query}`);
      if (seq !== usageReqSeqRef.current) return;
      if (sid && activeSessionIdRef.current && sid !== activeSessionIdRef.current) return;
      setUsage(res);
    } catch {
      // ignore if endpoint not ready
    }
  }, [activeSessionIdRef]);

  const loadSessions = useCallback(
    async (syncMessages = false, query?: string) => {
      const reqId = ++sessionsReqIdRef.current;
      try {
        const qs = query && query.trim() ? `?q=${encodeURIComponent(query.trim())}` : "";
        const res = await apiGet<{ items: SessionSummary[]; active_session_id?: string }>(
          `/api/ai/sessions${qs}`
        );
        if (reqId !== sessionsReqIdRef.current && (!query || !query.trim())) return res.items || [];
        const items = res.items || [];
        if (!query || !query.trim()) {
          setSessions(items);
          const currentAid = activeSessionIdRef.current;
          const aid =
            syncMessages || !currentAid
              ? res.active_session_id || items.find((s) => s.active)?.id || items[0]?.id || ""
              : currentAid;
          if (aid && aid !== currentAid) {
            setActiveSessionId(aid);
          }
          if (syncMessages && aid) {
            const mres = await apiGet<{ messages: Record<string, unknown>[] }>(
              `/api/ai/sessions/${encodeURIComponent(aid)}/messages`
            );
            if (reqId === sessionsReqIdRef.current && !runningBySessionRef.current[aid]) {
              setSessionMessages(aid, Array.isArray(mres.messages) ? mres.messages.map(normalizeMsg) : []);
            }
            void loadUsage(aid);
          }
        }
        return items;
      } catch {
        return [];
      }
    },
    [loadUsage, setActiveSessionId, setSessionMessages]
  );

  useEffect(() => {
    void apiGet<{ configured: boolean; model: string; supports_image?: boolean }>("/api/ai/config")
      .then((res) => {
        setAiConfigured(Boolean(res.configured));
        setAiModelName(res.model || "");
        setSupportsImage(Boolean(res.supports_image));
      })
      .catch(() => {});
    const hasRunning = Object.keys(runningBySessionRef.current).length > 0;
    if (!hasLoadedSessionsRef.current || !hasRunning) {
      hasLoadedSessionsRef.current = true;
      void loadSessions(true);
    }
    void loadUsage(activeSessionIdRef.current || undefined);
  }, [loadSessions, loadUsage, settingsChangedVer]);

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
      Object.values(abortMapRef.current).forEach((ctrl) => ctrl.abort());
      abortMapRef.current = {};
      reqIdMapRef.current = {};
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
    activeSessionIdRef,
    messagesBySession,
    setMessagesBySession,
    runningBySession,
    unreadDoneSessions,
    markUnreadDone,
    clearUnreadDone,
    setSessionRunning,
    setSessionMessages,
    updateSessionMessages,
    migrateSessionKey,
    executionMode,
    setExecutionMode,
    messages,
    setMessages,
    input,
    setInput,
    pastedImage,
    setPastedImage,
    running,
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
    runningBySessionRef,
    abortMapRef,
    reqIdMapRef,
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
