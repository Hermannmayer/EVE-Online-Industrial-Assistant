/**
 * AI 助手的后台并行流式问答：按会话维护 SSE 连接、中止句柄、工具步骤、跨窗 UI 遥控与结构化错误。
 */
import { useCallback, useEffect } from "react";
import { useTranslation } from "react-i18next";
import { apiFetch, apiSend } from "../../../lib/api";
import { publishAiBridge } from "../../../lib/aiBridge";
import type { useShellStore } from "../../../stores/useShellStore";
import type { NavKey } from "../../../theme/tokens";
import { normalizeNav, routeForTool } from "./helpers";
import type { AiChatState } from "./useAiChatState";
import type {
  AiContextPill,
  AiProposal,
  ChatErrorInfo,
  EvidenceChip,
  ExecutedAction,
  ToolStep,
  UsageResp,
} from "./types";

type ShellState = ReturnType<typeof useShellStore.getState>;

interface UseAiChatStreamParams {
  state: AiChatState;
  activeNav: NavKey;
  contextPills: AiContextPill[];
  clearContextPills?: () => void;
  pendingPrompt: string | null;
  consumePendingAiPrompt: () => string | null;
  setNav: ShellState["setNav"];
  pushToast: ShellState["pushToast"];
}

function formatDoneMeta(raw: unknown): string | Record<string, unknown> {
  if (typeof raw === "string") return raw;
  if (raw && typeof raw === "object") {
    const obj = raw as Record<string, unknown>;
    const parts: string[] = [];
    if (obj.mode) parts.push(String(obj.mode));
    if (typeof obj.tool_steps_count === "number" && obj.tool_steps_count > 0) {
      parts.push(`${obj.tool_steps_count} tools`);
    }
    const promptTokens = Number(obj.prompt_tokens ?? 0);
    const completionTokens = Number(obj.completion_tokens ?? 0);
    if (promptTokens > 0 || completionTokens > 0) {
      parts.push(`${promptTokens + completionTokens} tok`);
    }
    if (parts.length > 0) return parts.join(" · ");
    return obj;
  }
  return String(raw ?? "");
}

export function useAiChatStream({
  state,
  activeNav,
  contextPills,
  clearContextPills,
  pendingPrompt,
  consumePendingAiPrompt,
  setNav,
  pushToast,
}: UseAiChatStreamParams) {
  const { t } = useTranslation();
  const {
    activeSessionId,
    activeSessionIdRef,
    setActiveSessionId,
    runningBySession,
    runningBySessionRef,
    setSessionRunning,
    updateSessionMessages,
    migrateSessionKey,
    markUnreadDone,
    clearUnreadDone,
    executionMode,
    setInput,
    setPastedImage,
    setStatusText,
    setUsage,
    abortMapRef,
    reqIdMapRef,
    autoFollowRef,
    loadSessions,
    loadUsage,
    upsertProposal,
  } = state;

  const stopStream = useCallback(
    (targetSid?: string) => {
      const sid = targetSid ?? activeSessionIdRef.current;
      const reqId = reqIdMapRef.current[sid];
      const ctrl = abortMapRef.current[sid];
      if (ctrl) {
        ctrl.abort();
        delete abortMapRef.current[sid];
      }
      delete reqIdMapRef.current[sid];
      setSessionRunning(sid, false);
      if (sid === activeSessionIdRef.current) {
        setStatusText(t("common.ai.stream.stopped"));
      }
      if (reqId) {
        void apiSend("POST", "/api/ai/chat/cancel", { request_id: reqId }).catch(() => {});
      }
    },
    [abortMapRef, activeSessionIdRef, reqIdMapRef, setSessionRunning, setStatusText, t]
  );

  const sendPrompt = useCallback(
    async (rawText: string, imgDataUrl: string | null = null, options?: { regenerate?: boolean }) => {
      const text = rawText.trim();
      const regenerate = Boolean(options?.regenerate);
      const startSid = activeSessionIdRef.current || "";
      if ((!text && !imgDataUrl && !regenerate) || Boolean(runningBySessionRef.current[startSid])) return;

      let streamKey = startSid;
      const reqId = `req_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
      reqIdMapRef.current[streamKey] = reqId;
      if (!regenerate) {
        setInput("");
        setPastedImage(null);
      }
      clearUnreadDone(streamKey);
      setSessionRunning(streamKey, true);
      setStatusText(
        regenerate ? t("common.ai.stream.regenerating") : t("common.ai.stream.thinking")
      );
      autoFollowRef.current = true;

      const controller = new AbortController();
      abortMapRef.current[streamKey] = controller;

      const pillsSnapshot = [...contextPills];
      if (!regenerate) {
        updateSessionMessages(streamKey, (prev) => [
          ...prev,
          { role: "user", content: text, image: imgDataUrl },
          { role: "assistant", content: "", toolSteps: [], evidence: [], executedActions: [] },
        ]);
      } else {
        updateSessionMessages(streamKey, (prev) => {
          const next = [...prev];
          if (next.length > 0 && next[next.length - 1].role === "assistant") {
            next[next.length - 1] = {
              role: "assistant",
              content: "",
              toolSteps: [],
              evidence: [],
              executedActions: [],
            };
          } else {
            next.push({ role: "assistant", content: "", toolSteps: [], evidence: [], executedActions: [] });
          }
          return next;
        });
      }

      try {
        const resp = await apiFetch("/api/ai/chat/stream", {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
          signal: controller.signal,
          body: JSON.stringify({
            request_id: reqId,
            session_id: startSid || undefined,
            message: text,
            regenerate,
            execution_mode: executionMode,
            context: { page: activeNav },
            context_pills: pillsSnapshot.length > 0 ? pillsSnapshot : undefined,
            image_data_url: imgDataUrl || undefined,
          }),
        });
        if (!resp.ok || !resp.body) {
          throw new Error(`HTTP ${resp.status}`);
        }
        if (!regenerate && pillsSnapshot.length > 0 && activeSessionIdRef.current === startSid) {
          clearContextPills?.();
        }

        const reader = resp.body.getReader();
        const decoder = new TextDecoder("utf-8");
        let buffer = "";

        const processBlock = (block: string) => {
          const dataLines = block
            .split(/\r?\n/)
            .filter((l) => !l.startsWith(":") && l.startsWith("data:"))
            .map((l) => l.slice(5).trim());
          if (dataLines.length === 0) return;
          const jsonText = dataLines.join("\n").trim();
          if (!jsonText) return;

          let ev: Record<string, unknown>;
          try {
            ev = JSON.parse(jsonText) as Record<string, unknown>;
          } catch {
            return;
          }
          const evType = String(ev.type || "");
          if (evType === "session" && ev.session_id) {
            const newSid = String(ev.session_id);
            if (newSid !== streamKey) {
              const wasViewing = activeSessionIdRef.current === streamKey;
              migrateSessionKey(streamKey, newSid);
              streamKey = newSid;
              if (wasViewing) {
                setActiveSessionId(newSid);
              }
            }
          } else if (evType === "tool_step") {
            const stepCallId = ev.call_id ? String(ev.call_id) : undefined;
            const stepName = String(ev.name || ev.tool || "");
            const rawStatus = String(ev.status || "running");
            const step: ToolStep = {
              call_id: stepCallId,
              name: stepName,
              status: rawStatus === "running" ? "running" : rawStatus === "error" ? "error" : "done",
              summary: ev.summary ? String(ev.summary) : undefined,
              duration_ms: Number(ev.duration_ms ?? 0) || 0,
            };
            updateSessionMessages(streamKey, (prev) => {
              const next = [...prev];
              const last = next[next.length - 1];
              if (!last || last.role !== "assistant") return prev;
              const steps = [...(last.toolSteps || [])];
              const idx = step.call_id
                ? steps.findIndex((s) => s.call_id === step.call_id)
                : steps.findIndex((s) => !s.call_id && s.name === step.name);
              if (idx >= 0) steps[idx] = { ...steps[idx], ...step };
              else steps.push(step);
              next[next.length - 1] = { ...last, toolSteps: steps };
              return next;
            });
          } else if (evType === "ui_action") {
            const action = ev.action === "select_entity" ? "select_entity" : "navigate";
            const navStr = ev.nav ? String(ev.nav) : undefined;
            if (action === "navigate" && navStr) {
              setNav(normalizeNav(navStr));
            }
            publishAiBridge({
              type: "ai_ui_action",
              action,
              nav: navStr,
              filters:
                ev.filters && typeof ev.filters === "object"
                  ? (ev.filters as Record<string, unknown>)
                  : undefined,
              entity:
                ev.entity && typeof ev.entity === "object"
                  ? (ev.entity as Record<string, unknown>)
                  : undefined,
              ts: Date.now(),
            });
          } else if (evType === "action_executed") {
            const act: ExecutedAction = {
              kind: String(ev.kind || ""),
              note: ev.note ? String(ev.note) : undefined,
              ids: Array.isArray(ev.ids) ? (ev.ids as Array<number | string>) : undefined,
              undo_token: ev.undo_token ? String(ev.undo_token) : undefined,
              target_nav: ev.target_nav ? String(ev.target_nav) : undefined,
            };
            updateSessionMessages(streamKey, (prev) => {
              const next = [...prev];
              const last = next[next.length - 1];
              if (!last || last.role !== "assistant") return prev;
              next[next.length - 1] = {
                ...last,
                executedActions: [...(last.executedActions || []), act],
              };
              return next;
            });
          } else if (evType === "context_compacted") {
            const before = Number(ev.before_tokens ?? 0);
            const after = Number(ev.after_tokens ?? 0);
            const summary = ev.summary ? String(ev.summary) : undefined;
            const toastMsg =
              summary ||
              (before > 0
                ? `${Math.round(before / 1000)}K → ${Math.round(after / 1000)}K`
                : t("common.ai.compaction.doneMessage"));
            pushToast(t("common.ai.compaction.title"), toastMsg, "info");
            setUsage((prev) => ({
              ...(prev || {}),
              context_tokens: after > 0 ? after : prev?.context_tokens,
              context_compacted: true,
            }));
          } else if (evType === "proposal" && ev.proposal && typeof ev.proposal === "object") {
            upsertProposal(ev.proposal as AiProposal);
          } else if (
            evType === "proposal" &&
            (Array.isArray(ev.items) || Array.isArray(ev.sub_proposals) || Array.isArray(ev.steps))
          ) {
            upsertProposal(ev as unknown as AiProposal);
          } else if (evType === "evidence" && Array.isArray(ev.items)) {
            const chips: EvidenceChip[] = (ev.items as unknown[])
              .map((c) => {
                if (typeof c === "string") {
                  return { label: c, nav: routeForTool(c) || "watchlist", tool: c };
                }
                const obj = c as Record<string, unknown>;
                const tool = obj.tool ? String(obj.tool) : undefined;
                return {
                  label: String(obj.label || tool || ""),
                  nav: obj.nav ? normalizeNav(obj.nav) : routeForTool(tool || "") || "watchlist",
                  tool,
                };
              })
              .filter((x) => x.label);
            updateSessionMessages(streamKey, (prev) => {
              const next = [...prev];
              const last = next[next.length - 1];
              if (!last || last.role !== "assistant") return prev;
              next[next.length - 1] = { ...last, evidence: chips };
              return next;
            });
          } else if (evType === "delta") {
            const chunk = String(ev.content || "");
            const reasonChunk = String(ev.reasoning || "");
            updateSessionMessages(streamKey, (prev) => {
              const next = [...prev];
              const last = next[next.length - 1];
              if (!last || last.role !== "assistant") return prev;
              next[next.length - 1] = {
                ...last,
                content: last.content + chunk,
                reasoning: reasonChunk ? `${last.reasoning || ""}${reasonChunk}` : last.reasoning,
              };
              return next;
            });
          } else if (evType === "usage") {
            if (activeSessionIdRef.current === streamKey) {
              setUsage((prev) => ({ ...(prev || {}), ...(ev as UsageResp) }));
            }
          } else if (evType === "error") {
            const errMsg = String(ev.message || ev.error || t("common.ai.stream.requestError"));
            const errorInfo: ChatErrorInfo = {
              code: ev.code ? String(ev.code) : undefined,
              message: errMsg,
              retryable: typeof ev.retryable === "boolean" ? ev.retryable : undefined,
              hint: ev.hint ? String(ev.hint) : undefined,
            };
            updateSessionMessages(streamKey, (prev) => {
              const next = [...prev];
              const last = next[next.length - 1];
              if (!last || last.role !== "assistant") return prev;
              next[next.length - 1] = {
                ...last,
                failed: true,
                errorInfo,
                content: last.content || t("common.ai.stream.callFailed", { error: errMsg }),
              };
              return next;
            });
          } else if (evType === "done") {
            if (ev.meta !== undefined && ev.meta !== null) {
              const formatted = formatDoneMeta(ev.meta);
              updateSessionMessages(streamKey, (prev) => {
                const next = [...prev];
                const last = next[next.length - 1];
                if (!last || last.role !== "assistant") return prev;
                next[next.length - 1] = { ...last, meta: formatted };
                return next;
              });
            }
          }
        };

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const parts = buffer.split(/\r?\n\r?\n/);
          buffer = parts.pop() || "";

          for (const block of parts) {
            processBlock(block);
          }
        }
        buffer += decoder.decode();
        if (buffer.trim()) {
          for (const block of buffer.split(/\r?\n\r?\n/)) {
            if (block.trim()) processBlock(block);
          }
        }

        if (activeSessionIdRef.current === streamKey) {
          setStatusText("");
          void loadUsage(streamKey || undefined);
        } else {
          markUnreadDone(streamKey);
        }
        void loadSessions(false);
      } catch (err) {
        if ((err as Error)?.name === "AbortError") {
          updateSessionMessages(streamKey, (prev) => {
            const next = [...prev];
            const last = next[next.length - 1];
            if (last && last.role === "assistant") {
              next[next.length - 1] = {
                ...last,
                content: (last.content || "") + "\n\n" + t("common.ai.stream.abortedMarkdown"),
              };
            }
            return next;
          });
        } else {
          const errStr = String(err);
          if (activeSessionIdRef.current === streamKey) {
            setStatusText(t("common.ai.stream.requestFailed"));
          }
          updateSessionMessages(streamKey, (prev) => {
            const next = [...prev];
            const last = next[next.length - 1];
            if (last && last.role === "assistant") {
              next[next.length - 1] = {
                ...last,
                failed: true,
                errorInfo: { message: errStr, retryable: true },
                content: last.content || t("common.ai.stream.streamFailed", { error: errStr }),
              };
            }
            return next;
          });
        }
      } finally {
        if (reqIdMapRef.current[streamKey] === reqId) {
          delete abortMapRef.current[streamKey];
          delete reqIdMapRef.current[streamKey];
          setSessionRunning(streamKey, false);
        }
      }
    },
    [
      abortMapRef,
      activeNav,
      activeSessionIdRef,
      autoFollowRef,
      clearContextPills,
      clearUnreadDone,
      contextPills,
      executionMode,
      loadSessions,
      loadUsage,
      markUnreadDone,
      migrateSessionKey,
      pushToast,
      reqIdMapRef,
      runningBySession,
      setActiveSessionId,
      setInput,
      setNav,
      setPastedImage,
      setSessionRunning,
      setStatusText,
      setUsage,
      t,
      updateSessionMessages,
      upsertProposal,
    ]
  );

  useEffect(() => {
    if (!pendingPrompt) return;
    const curSid = activeSessionIdRef.current || "";
    if (runningBySessionRef.current[curSid]) return;
    const p = consumePendingAiPrompt();
    if (p) void sendPrompt(p);
  }, [pendingPrompt, consumePendingAiPrompt, sendPrompt, activeSessionId, runningBySession, activeSessionIdRef, runningBySessionRef]);

  return { stopStream, sendPrompt };
}
