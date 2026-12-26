/**
 * AI 助手的流式问答：发送、SSE 事件处理、中止与待处理提示消费。
 */
import { useCallback, useEffect } from "react";
import { useTranslation } from "react-i18next";
import { apiFetch, apiSend } from "../../../lib/api";
import type { NavKey } from "../../../theme/tokens";
import { normalizeNav, routeForTool } from "./helpers";
import type { AiChatState } from "./useAiChatState";
import type { AiContextPill, AiProposal, EvidenceChip, ToolStep, UsageResp } from "./types";

interface UseAiChatStreamParams {
  state: AiChatState;
  activeNav: NavKey;
  contextPills: AiContextPill[];
  clearContextPills?: () => void;
  pendingPrompt: string | null;
  consumePendingAiPrompt: () => string | null;
}

export function useAiChatStream({
  state,
  activeNav,
  contextPills,
  clearContextPills,
  pendingPrompt,
  consumePendingAiPrompt,
}: UseAiChatStreamParams) {
  const { t } = useTranslation();
  const {
    activeSessionId,
    setActiveSessionId,
    running,
    setRunning,
    setInput,
    setPastedImage,
    setStatusText,
    setMessages,
    setUsage,
    abortRef,
    activeReqIdRef,
    autoFollowRef,
    loadSessions,
    loadUsage,
    upsertProposal,
  } = state;

  const stopStream = () => {
    const reqId = activeReqIdRef.current;
    abortRef.current?.abort();
    abortRef.current = null;
    activeReqIdRef.current = "";
    setRunning(false);
    setStatusText(t("common.ai.stream.stopped"));
    if (reqId) {
      void apiSend("POST", "/api/ai/chat/cancel", { request_id: reqId }).catch(() => {});
    }
  };

  const sendPrompt = useCallback(
    async (rawText: string, imgDataUrl: string | null = null, options?: { regenerate?: boolean }) => {
      const text = rawText.trim();
      const regenerate = Boolean(options?.regenerate);
      if ((!text && !regenerate) || running) return;

      const reqId = `req_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
      activeReqIdRef.current = reqId;
      if (!regenerate) {
        setInput("");
        setPastedImage(null);
      }
      setRunning(true);
      setStatusText(
        regenerate ? t("common.ai.stream.regenerating") : t("common.ai.stream.thinking")
      );
      autoFollowRef.current = true;

      const controller = new AbortController();
      abortRef.current = controller;

      const pillsSnapshot = [...contextPills];
      if (!regenerate) {
        setMessages((prev) => [
          ...prev,
          { role: "user", content: text, image: imgDataUrl },
          { role: "assistant", content: "", toolSteps: [], evidence: [] },
        ]);
      } else {
        setMessages((prev) => {
          const next = [...prev];
          if (next.length > 0 && next[next.length - 1].role === "assistant") {
            next[next.length - 1] = { role: "assistant", content: "", toolSteps: [], evidence: [] };
          } else {
            next.push({ role: "assistant", content: "", toolSteps: [], evidence: [] });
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
            session_id: activeSessionId || undefined,
            message: text,
            regenerate,
            context: { page: activeNav },
            context_pills: pillsSnapshot.length > 0 ? pillsSnapshot : undefined,
            image_data_url: imgDataUrl || undefined,
          }),
        });
        if (!resp.ok || !resp.body) {
          throw new Error(`HTTP ${resp.status}`);
        }
        if (!regenerate && pillsSnapshot.length > 0) {
          clearContextPills?.();
        }

        const reader = resp.body.getReader();
        const decoder = new TextDecoder("utf-8");
        let buffer = "";
        let latestSid = activeSessionId;

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const parts = buffer.split("\n\n");
          buffer = parts.pop() || "";

          for (const block of parts) {
            const line = block.split("\n").find((l) => l.startsWith("data:"));
            if (!line) continue;
            const jsonText = line.slice(5).trim();
            if (!jsonText) continue;
            let ev: Record<string, unknown>;
            try {
              ev = JSON.parse(jsonText) as Record<string, unknown>;
            } catch {
              continue;
            }
            const evType = String(ev.type || "");
            if (evType === "session" && ev.session_id) {
              latestSid = String(ev.session_id);
              setActiveSessionId(latestSid);
            } else if (evType === "tool_step") {
              const stepName = String(ev.name || ev.tool || "");
              const rawStatus = String(ev.status || "running");
              const step: ToolStep = {
                name: stepName,
                status: rawStatus === "running" ? "running" : rawStatus === "error" ? "error" : "done",
                summary: ev.summary ? String(ev.summary) : undefined,
                duration_ms: Number(ev.duration_ms ?? 0) || 0,
              };
              setMessages((prev) => {
                const next = [...prev];
                const last = next[next.length - 1];
                if (!last || last.role !== "assistant") return prev;
                const steps = [...(last.toolSteps || [])];
                const idx = steps.findIndex((s) => s.name === step.name);
                if (idx >= 0) steps[idx] = step;
                else steps.push(step);
                next[next.length - 1] = { ...last, toolSteps: steps };
                return next;
              });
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
              setMessages((prev) => {
                const next = [...prev];
                const last = next[next.length - 1];
                if (!last || last.role !== "assistant") return prev;
                next[next.length - 1] = { ...last, evidence: chips };
                return next;
              });
            } else if (evType === "delta") {
              const chunk = String(ev.content || "");
              const reasonChunk = String(ev.reasoning || "");
              setMessages((prev) => {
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
              setUsage((prev) => ({ ...(prev || {}), ...(ev as UsageResp) }));
            } else if (evType === "error") {
              const errMsg = String(ev.message || ev.error || t("common.ai.stream.requestError"));
              setMessages((prev) => {
                const next = [...prev];
                const last = next[next.length - 1];
                if (!last || last.role !== "assistant") return prev;
                next[next.length - 1] = {
                  ...last,
                  failed: true,
                  content: last.content || t("common.ai.stream.callFailed", { error: errMsg }),
                };
                return next;
              });
            } else if (evType === "done") {
              if (ev.meta) {
                setMessages((prev) => {
                  const next = [...prev];
                  const last = next[next.length - 1];
                  if (!last || last.role !== "assistant") return prev;
                  next[next.length - 1] = { ...last, meta: String(ev.meta) };
                  return next;
                });
              }
            }
          }
        }
        setStatusText("");
        void loadSessions(false);
        void loadUsage(latestSid || undefined);
      } catch (err) {
        if ((err as Error)?.name === "AbortError") {
          setMessages((prev) => {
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
          setStatusText(t("common.ai.stream.requestFailed"));
          setMessages((prev) => {
            const next = [...prev];
            const last = next[next.length - 1];
            if (last && last.role === "assistant") {
              next[next.length - 1] = {
                ...last,
                failed: true,
                content: last.content || t("common.ai.stream.streamFailed", { error: String(err) }),
              };
            }
            return next;
          });
        }
      } finally {
        abortRef.current = null;
        activeReqIdRef.current = "";
        setRunning(false);
      }
    },
    [
      activeNav,
      activeSessionId,
      clearContextPills,
      contextPills,
      loadSessions,
      loadUsage,
      running,
      upsertProposal,
      t,
    ]
  );

  useEffect(() => {
    if (!pendingPrompt) return;
    const p = consumePendingAiPrompt();
    if (p) void sendPrompt(p);
  }, [pendingPrompt, consumePendingAiPrompt, sendPrompt]);

  return { stopStream, sendPrompt };
}
