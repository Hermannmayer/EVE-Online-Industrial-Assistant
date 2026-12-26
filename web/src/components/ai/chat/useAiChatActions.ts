/**
 * AI 助手停靠栏的会话操作、Markdown 导出、上下文压缩、图片校验与提案应用/撤销/复制动作。
 */
import { useCallback, type ChangeEvent, type ClipboardEvent } from "react";
import { copyToClipboard } from "../../../lib/desktop";
import { apiFetch, apiGet, apiSend } from "../../../lib/api";
import type { useShellStore } from "../../../stores/useShellStore";
import { MAX_IMAGE_BYTES } from "./constants";
import { downloadTextFile, normalizeMsg, proposalDefaultNav } from "./helpers";
import type { AiChatState } from "./useAiChatState";
import type { ProposalDraftState, SessionSummary } from "./types";

type ShellState = ReturnType<typeof useShellStore.getState>;

interface UseAiChatActionsParams {
  state: AiChatState;
  stopStream: () => void;
  pushToast: ShellState["pushToast"];
}

export function useAiChatActions({ state, stopStream, pushToast }: UseAiChatActionsParams) {
  const {
    running,
    activeSessionId,
    setActiveSessionId,
    setSessions,
    messages,
    setMessages,
    compacting,
    setCompacting,
    setBannerDismissed,
    setStatusText,
    setPastedImage,
    supportsImage,
    proposals,
    proposalDrafts,
    appliedUndoMap,
    setAppliedUndoMap,
    setProposalDrafts,
    clearAllProposals,
    loadSessions,
    loadUsage,
  } = state;

  const handleNewSession = async () => {
    if (running) stopStream();
    try {
      const res = await apiSend<{ session: SessionSummary; items: SessionSummary[] }>("POST", "/api/ai/sessions", {
        title: "新对话",
      });
      setSessions(res.items || []);
      setActiveSessionId(res.session.id);
      setMessages([]);
      clearAllProposals();
      setBannerDismissed(false);
      setStatusText("已创建新会话");
      void loadUsage(res.session.id);
    } catch {
      // ignore
    }
  };

  const handleClearSession = async () => {
    if (running) stopStream();
    if (!activeSessionId) {
      setMessages([]);
      clearAllProposals();
      return;
    }
    try {
      await apiSend("POST", `/api/ai/sessions/${encodeURIComponent(activeSessionId)}/clear`);
      setMessages([]);
      clearAllProposals();
      setBannerDismissed(false);
      void loadSessions(false);
      void loadUsage(activeSessionId);
      pushToast("AI 助手", "已清空当前会话", "info");
    } catch {
      // ignore
    }
  };

  const handleSwitchSession = async (sid: string) => {
    if (!sid || sid === activeSessionId) return;
    if (running) stopStream();
    setActiveSessionId(sid);
    clearAllProposals();
    setBannerDismissed(false);
    try {
      const res = await apiGet<{ messages: Record<string, unknown>[] }>(
        `/api/ai/sessions/${encodeURIComponent(sid)}/messages`
      );
      setMessages(Array.isArray(res.messages) ? res.messages.map(normalizeMsg) : []);
      void loadSessions(false);
      void loadUsage(sid);
    } catch {
      // ignore
    }
  };

  const handleDeleteSessionById = async (sid: string) => {
    if (!sid) return;
    if (running && sid === activeSessionId) stopStream();
    try {
      const res = await apiSend<{
        active_session_id: string;
        items: SessionSummary[];
        messages: Record<string, unknown>[];
      }>("DELETE", `/api/ai/sessions/${encodeURIComponent(sid)}`);
      setSessions(res.items || []);
      setActiveSessionId(res.active_session_id || "");
      setMessages(Array.isArray(res.messages) ? res.messages.map(normalizeMsg) : []);
      clearAllProposals();
      void loadUsage(res.active_session_id || undefined);
    } catch {
      // ignore
    }
  };

  const handleExportMarkdown = async () => {
    let md = "";
    if (activeSessionId) {
      try {
        const resp = await apiFetch(`/api/ai/sessions/${encodeURIComponent(activeSessionId)}/export`);
        if (resp.ok) {
          const ct = resp.headers.get("content-type") || "";
          if (ct.includes("application/json")) {
            const j = (await resp.json()) as { markdown?: string; content?: string };
            md = j.markdown || j.content || "";
          } else {
            md = await resp.text();
          }
        }
      } catch {
        // fallback below
      }
    }
    if (!md) {
      md = messages
        .map((m) => `### ${m.role === "user" ? "用户" : "AI 助手"}\n\n${m.content}\n`)
        .join("\n");
    }
    if (!md.trim()) {
      pushToast("导出对话", "当前会话暂无内容可导出", "info");
      return;
    }
    downloadTextFile(`ai-chat-${activeSessionId || "session"}.md`, md);
    await copyToClipboard(md).catch(() => {});
    pushToast("导出对话", "已下载 Markdown 文件并复制到剪贴板", "success");
  };

  const handleCompactSession = async () => {
    if (!activeSessionId || compacting || running) return;
    setCompacting(true);
    setStatusText("正在压缩上下文…");
    try {
      const res = await apiSend<{ ok?: boolean; summary?: string; messages?: Record<string, unknown>[] }>(
        "POST",
        `/api/ai/sessions/${encodeURIComponent(activeSessionId)}/compact`
      );
      if (Array.isArray(res.messages)) {
        setMessages(res.messages.map(normalizeMsg));
      }
      setBannerDismissed(false);
      setStatusText(res.summary || "上下文已压缩");
      pushToast("上下文压缩", res.summary || "已完成会话上下文摘要压缩", "success");
      void loadUsage(activeSessionId);
    } catch (err) {
      setStatusText(`压缩失败: ${String(err)}`);
      pushToast("上下文压缩失败", String(err), "error");
    } finally {
      setCompacting(false);
    }
  };

  const validateAndReadImage = (file: File) => {
    if (!supportsImage) {
      pushToast("暂不支持图片", "当前模型未开启多模态图片输入，请在设置 → AI 中勾选或更换模型", "warning");
      return;
    }
    if (file.size > MAX_IMAGE_BYTES) {
      pushToast("图片过大", "图片大小不能超过 10 MB", "warning");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") setPastedImage(reader.result);
    };
    reader.readAsDataURL(file);
  };

  const handlePaste = (e: ClipboardEvent<HTMLTextAreaElement>) => {
    const items = e.clipboardData?.items;
    if (!items) return;
    for (const item of Array.from(items)) {
      if (item.type.startsWith("image/")) {
        const file = item.getAsFile();
        if (!file) continue;
        e.preventDefault();
        validateAndReadImage(file);
        break;
      }
    }
  };

  const handlePickImage = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) validateAndReadImage(file);
    e.target.value = "";
  };

  const updateProposalDraft = useCallback(
    (pid: string, updater: (cur: ProposalDraftState) => ProposalDraftState) => {
      setProposalDrafts((prev) => {
        const cur: ProposalDraftState = prev[pid] || {
          checked: {},
          runOverrides: {},
          buyThresholds: {},
          sellThresholds: {},
          busy: false,
        };
        return { ...prev, [pid]: updater(cur) };
      });
    },
    []
  );

  const handleApplyProposal = async (pid: string) => {
    const proposal = proposals[pid];
    const draft = proposalDrafts[pid];
    if (!proposal || draft?.busy) return;
    const items = Array.isArray(proposal.items) ? proposal.items : [];
    const indices: number[] = [];
    const overrides: Record<string, { runs?: number; buy_threshold?: number; sell_threshold?: number }> = {};

    if (items.length > 0) {
      items.forEach((_, idx) => {
        if (draft?.checked[idx] ?? true) {
          indices.push(idx);
          const ov: { runs?: number; buy_threshold?: number; sell_threshold?: number } = {};
          if (draft?.runOverrides[idx] !== undefined) {
            ov.runs = draft.runOverrides[idx];
          }
          const rawBuy = draft?.buyThresholds[idx];
          if (rawBuy !== undefined && rawBuy.trim() !== "") {
            const num = Number(rawBuy);
            if (!Number.isNaN(num)) ov.buy_threshold = num;
          }
          const rawSell = draft?.sellThresholds[idx];
          if (rawSell !== undefined && rawSell.trim() !== "") {
            const num = Number(rawSell);
            if (!Number.isNaN(num)) ov.sell_threshold = num;
          }
          if (Object.keys(ov).length > 0) {
            overrides[String(idx)] = ov;
          }
        }
      });
      if (indices.length === 0) {
        pushToast("提案应用", "请至少勾选一条项目", "warning");
        return;
      }
    } else if (proposal.kind !== "composite") {
      pushToast("提案应用", "该提案暂无可执行项目", "warning");
      return;
    }

    updateProposalDraft(pid, (cur) => ({ ...cur, busy: true }));
    try {
      const res = await apiSend<{
        ok?: boolean;
        kind?: string;
        ids?: Array<number | string>;
        pid?: string;
        note?: string;
        message?: string;
        can_undo?: boolean;
        undo_token?: string;
        target_nav?: string;
      }>("POST", "/api/ai/proposals/apply", {
        pid,
        proposal_id: proposal.proposal_id || pid,
        proposal,
        indices,
        overrides: Object.keys(overrides).length > 0 ? overrides : undefined,
      });
      if (res.ok === false) {
        pushToast("应用提案失败", res.note || res.message || "后端拒绝执行", "error");
        return;
      }
      const note = res.note || res.message || (items.length > 0 ? `已应用 ${indices.length} 条提案` : "已应用复合提案");
      const targetNav = res.target_nav || proposal.target_nav || proposalDefaultNav(res.kind || proposal.kind);
      const undoToken = res.undo_token || (res.can_undo ? res.pid || pid : undefined);
      setAppliedUndoMap((prev) => ({
        ...prev,
        [pid]: { undoToken, targetNav, note },
      }));
      pushToast("提案已应用", note, "success");
    } catch (err) {
      pushToast("应用提案失败", String(err), "error");
    } finally {
      updateProposalDraft(pid, (cur) => ({ ...cur, busy: false }));
    }
  };

  const handleUndoProposal = async (pid: string) => {
    const draft = proposalDrafts[pid];
    const undoState = appliedUndoMap[pid];
    if (draft?.busy) return;
    updateProposalDraft(pid, (cur) => ({ ...cur, busy: true }));
    try {
      const res = await apiSend<{ ok?: boolean; note?: string; message?: string }>("POST", "/api/ai/proposals/undo", {
        undo_token: undoState?.undoToken || undefined,
      });
      const msg = res.message || res.note || (res.ok === false ? "撤销失败" : "已撤销");
      if (res.ok === false) {
        pushToast("撤销失败", msg, "error");
        return;
      }
      setAppliedUndoMap((prev) => ({
        ...prev,
        [pid]: { ...prev[pid], undoToken: undefined, note: msg },
      }));
      pushToast("已撤销", msg, "info");
    } catch (err) {
      pushToast("撤销失败", String(err), "error");
    } finally {
      updateProposalDraft(pid, (cur) => ({ ...cur, busy: false }));
    }
  };

  const handleCopyMultibuy = async (pid: string) => {
    const proposal = proposals[pid];
    const draft = proposalDrafts[pid];
    if (!proposal) return;
    const items = Array.isArray(proposal.items) ? proposal.items : [];
    const indices = items.map((_, i) => i).filter((i) => draft?.checked[i] ?? true);
    let text = "";
    try {
      const res = await apiSend<{ text?: string; multibuy?: string }>("POST", "/api/ai/proposals/multibuy", {
        pid,
        proposal_id: proposal.proposal_id || pid,
        proposal,
        indices,
      });
      text = res.text || res.multibuy || "";
    } catch {
      text = indices
        .map((i) => items[i])
        .filter(Boolean)
        .map((it) => `${it.name} ${it.runs || it.quantity || 1}`)
        .join("\n");
    }
    if (!text) return;
    await copyToClipboard(text);
    pushToast("复制 Multibuy", `已复制 ${indices.length} 条采购清单`, "success");
  };

  return {
    handleNewSession,
    handleClearSession,
    handleSwitchSession,
    handleDeleteSessionById,
    handleExportMarkdown,
    handleCompactSession,
    handlePaste,
    handlePickImage,
    updateProposalDraft,
    handleApplyProposal,
    handleUndoProposal,
    handleCopyMultibuy,
  };
}
