/**
 * AI 助手停靠栏的会话操作、重命名、置顶、搜索、导出、压缩、图片校验与提案动作。
 */
import { useCallback, useRef, type ChangeEvent, type ClipboardEvent } from "react";
import { useTranslation } from "react-i18next";
import i18n from "../../../i18n";
import { copyToClipboard } from "../../../lib/desktop";
import { apiFetch, apiGet, apiSend } from "../../../lib/api";
import { publishAiBridge } from "../../../lib/aiBridge";
import { useShellStore } from "../../../stores/useShellStore";
import { MAX_IMAGE_BYTES } from "./constants";
import { downloadTextFile, normalizeMsg, proposalDefaultNav } from "./helpers";
import type { AiChatState } from "./useAiChatState";
import type { ProposalDraftState, SessionSummary } from "./types";

type ShellState = ReturnType<typeof useShellStore.getState>;

interface UseAiChatActionsParams {
  state: AiChatState;
  stopStream: (targetSid?: string) => void;
  pushToast: ShellState["pushToast"];
}

export function useAiChatActions({ state, stopStream, pushToast }: UseAiChatActionsParams) {
  const { t } = useTranslation();
  const {
    running,
    runningBySession,
    runningBySessionRef,
    messagesBySession,
    activeSessionId,
    setActiveSessionId,
    setSessions,
    setSessionMessages,
    messages,
    setMessages,
    clearUnreadDone,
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

  const switchReqIdRef = useRef(0);

  const handleNewSession = async () => {
    try {
      const res = await apiSend<{ session: SessionSummary; items: SessionSummary[] }>(
        "POST",
        "/api/ai/sessions"
      );
      setSessions(res.items || []);
      setActiveSessionId(res.session.id);
      setSessionMessages(res.session.id, []);
      clearUnreadDone(res.session.id);
      clearAllProposals();
      setBannerDismissed(false);
      setStatusText(t("common.ai.session.createdStatus"));
      publishAiBridge({ type: "ai_session_sync", sessionId: res.session.id, ts: Date.now() });
      void loadUsage(res.session.id);
    } catch (err) {
      pushToast(t("shell.ai"), String(err), "error");
    }
  };

  const handleClearSession = async () => {
    if (running) stopStream(activeSessionId);
    if (!activeSessionId) {
      setMessages([]);
      clearAllProposals();
      return;
    }
    try {
      await apiSend("POST", `/api/ai/sessions/${encodeURIComponent(activeSessionId)}/clear`);
      setSessionMessages(activeSessionId, []);
      clearAllProposals();
      setBannerDismissed(false);
      void loadSessions(false);
      void loadUsage(activeSessionId);
      pushToast(t("shell.ai"), t("common.ai.session.clearedMessage"), "info");
    } catch (err) {
      pushToast(t("shell.ai"), String(err), "error");
    }
  };

  const handleSwitchSession = async (sid: string) => {
    if (!sid) return;
    clearUnreadDone(sid);
    if (sid === activeSessionId) return;
    const reqId = ++switchReqIdRef.current;
    setActiveSessionId(sid);
    clearAllProposals();
    setBannerDismissed(false);
    setStatusText("");
    publishAiBridge({ type: "ai_session_sync", sessionId: sid, ts: Date.now() });

    const isTargetRunning = Boolean(runningBySessionRef.current[sid]);
    if (isTargetRunning && messagesBySession[sid]) {
      void loadUsage(sid);
      return;
    }
    try {
      const res = await apiGet<{ messages: Record<string, unknown>[] }>(
        `/api/ai/sessions/${encodeURIComponent(sid)}/messages`
      );
      if (reqId !== switchReqIdRef.current) return;
      if (!runningBySessionRef.current[sid]) {
        setSessionMessages(sid, Array.isArray(res.messages) ? res.messages.map(normalizeMsg) : []);
      }
      void loadUsage(sid);
    } catch (err) {
      if (reqId === switchReqIdRef.current) {
        pushToast(t("shell.ai"), String(err), "error");
      }
    }
  };

  const handleRenameSession = async (sid: string, title: string) => {
    const trimmed = title.trim();
    if (!sid || !trimmed) return;
    try {
      await apiSend("PATCH", `/api/ai/sessions/${encodeURIComponent(sid)}`, { title: trimmed });
      setSessions((prev) => prev.map((s) => (s.id === sid ? { ...s, title: trimmed } : s)));
    } catch (err) {
      pushToast(t("shell.ai"), String(err), "error");
    }
  };

  const handleTogglePinSession = async (sid: string, pinned: boolean) => {
    if (!sid) return;
    try {
      await apiSend("PATCH", `/api/ai/sessions/${encodeURIComponent(sid)}`, { pinned });
      setSessions((prev) => prev.map((s) => (s.id === sid ? { ...s, pinned } : s)));
      void loadSessions(false);
    } catch (err) {
      pushToast(t("shell.ai"), String(err), "error");
    }
  };

  const handleSearchSessions = useCallback(
    async (query: string) => {
      return loadSessions(false, query);
    },
    [loadSessions]
  );

  const handleDeleteSessionById = async (sid: string) => {
    if (!sid) return;
    const ok = await useShellStore.getState().openConfirm({
      title: i18n.t("common.ai.actions.deleteSessionTitle"),
      message: i18n.t("common.ai.actions.deleteSessionMessage"),
      confirmText: i18n.t("common.ai.actions.delete"),
      cancelText: i18n.t("common.ai.actions.cancel"),
      danger: true,
    });
    if (!ok) return;

    if (runningBySession[sid]) stopStream(sid);
    try {
      const res = await apiSend<{
        active_session_id: string;
        items: SessionSummary[];
        messages: Record<string, unknown>[];
      }>("DELETE", `/api/ai/sessions/${encodeURIComponent(sid)}`);
      setSessions(res.items || []);
      const nextActive = res.active_session_id || "";
      setActiveSessionId(nextActive);
      if (nextActive) {
        setSessionMessages(nextActive, Array.isArray(res.messages) ? res.messages.map(normalizeMsg) : []);
      }
      clearUnreadDone(sid);
      clearAllProposals();
      void loadUsage(nextActive || undefined);
    } catch (err) {
      pushToast(t("shell.ai"), String(err), "error");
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
        .map(
          (m) =>
            `### ${m.role === "user" ? t("common.ai.session.exportUserRole") : t("shell.ai")}\n\n${m.content}\n`
        )
        .join("\n");
    }
    if (!md.trim()) {
      pushToast(t("common.ai.session.exportTitle"), t("common.ai.session.exportEmpty"), "info");
      return;
    }
    downloadTextFile(`ai-chat-${activeSessionId || "session"}.md`, md);
    await copyToClipboard(md).catch(() => {});
    pushToast(t("common.ai.session.exportTitle"), t("common.ai.session.exportDone"), "success");
  };

  const handleCompactSession = async (mode?: "extractive" | "fast_model") => {
    if (!activeSessionId || compacting || running) return false;
    setCompacting(true);
    setStatusText(t("common.ai.compaction.running"));
    try {
      const body = mode ? { mode } : undefined;
      const res = await apiSend<{ ok?: boolean; summary?: string; messages?: Record<string, unknown>[] }>(
        "POST",
        `/api/ai/sessions/${encodeURIComponent(activeSessionId)}/compact`,
        body
      );
      if (Array.isArray(res.messages)) {
        setSessionMessages(activeSessionId, res.messages.map(normalizeMsg));
      }
      setBannerDismissed(false);
      setStatusText(res.summary || t("common.ai.compaction.done"));
      pushToast(
        t("common.ai.compaction.title"),
        res.summary || t("common.ai.compaction.doneMessage"),
        "success"
      );
      void loadUsage(activeSessionId);
      return true;
    } catch (err) {
      setStatusText(t("common.ai.compaction.failedStatus", { error: String(err) }));
      pushToast(t("common.ai.compaction.failedTitle"), String(err), "error");
      return false;
    } finally {
      setCompacting(false);
    }
  };

  const handleUndoAction = async (undoToken?: string) => {
    if (!undoToken) return;
    try {
      const res = await apiSend<{ ok?: boolean; note?: string; message?: string }>(
        "POST",
        "/api/ai/proposals/undo",
        { undo_token: undoToken }
      );
      const msg =
        res.message ||
        res.note ||
        (res.ok === false ? t("common.ai.undo.failed") : t("common.ai.undo.done"));
      pushToast(
        res.ok === false ? t("common.ai.undo.failed") : t("common.ai.undo.done"),
        msg,
        res.ok === false ? "error" : "info"
      );
    } catch (err) {
      pushToast(t("common.ai.undo.failed"), String(err), "error");
    }
  };

  const validateAndReadImage = (file: File) => {
    if (!supportsImage) {
      pushToast(
        t("common.ai.image.unsupportedTitle"),
        t("common.ai.image.unsupportedMessage"),
        "warning"
      );
      return;
    }
    if (file.size > MAX_IMAGE_BYTES) {
      pushToast(t("common.ai.image.tooLargeTitle"), t("common.ai.image.tooLargeMessage"), "warning");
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
    [setProposalDrafts]
  );

  const handleApplyProposal = async (pid: string) => {
    const proposal = proposals[pid];
    const draft = proposalDrafts[pid];
    if (!proposal || draft?.busy) return;
    const items = Array.isArray(proposal.items) ? proposal.items : [];
    const indices: number[] = [];
    const overrides: Record<string, { runs?: number; buy_threshold?: number; sell_threshold?: number }> = {};

    if (items.length > 0) {
      let invalidThreshold = false;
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
            if (!Number.isFinite(num) || num <= 0) invalidThreshold = true;
            else ov.buy_threshold = num;
          }
          const rawSell = draft?.sellThresholds[idx];
          if (rawSell !== undefined && rawSell.trim() !== "") {
            const num = Number(rawSell);
            if (!Number.isFinite(num) || num <= 0) invalidThreshold = true;
            else ov.sell_threshold = num;
          }
          if (Object.keys(ov).length > 0) {
            overrides[String(idx)] = ov;
          }
        }
      });
      if (invalidThreshold) {
        pushToast(t("common.ai.apply.title"), t("common.ai.apply.invalidThreshold"), "warning");
        return;
      }
      if (indices.length === 0) {
        pushToast(t("common.ai.apply.title"), t("common.ai.apply.selectOne"), "warning");
        return;
      }
    } else if (proposal.kind !== "composite" && proposal.kind !== "app_control") {
      pushToast(t("common.ai.apply.title"), t("common.ai.apply.noItems"), "warning");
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
        pushToast(
          t("common.ai.apply.failedTitle"),
          res.note || res.message || t("common.ai.apply.rejected"),
          "error"
        );
        return;
      }
      const note =
        res.note ||
        res.message ||
        (items.length > 0
          ? t("common.ai.apply.appliedItems", { count: indices.length })
          : t("common.ai.apply.appliedComposite"));
      const targetNav = res.target_nav || proposal.target_nav || proposalDefaultNav(res.kind || proposal.kind);
      const undoToken = res.can_undo === false ? undefined : res.undo_token || (res.can_undo ? res.pid || pid : undefined);
      setAppliedUndoMap((prev) => ({
        ...prev,
        [pid]: { undoToken, targetNav, note },
      }));
      pushToast(t("common.ai.apply.appliedTitle"), note, "success");
    } catch (err) {
      pushToast(t("common.ai.apply.failedTitle"), String(err), "error");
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
      const res = await apiSend<{ ok?: boolean; note?: string; message?: string }>(
        "POST",
        "/api/ai/proposals/undo",
        { undo_token: undoState?.undoToken || undefined }
      );
      const msg =
        res.message ||
        res.note ||
        (res.ok === false ? t("common.ai.undo.failed") : t("common.ai.undo.done"));
      if (res.ok === false) {
        pushToast(t("common.ai.undo.failed"), msg, "error");
        return;
      }
      setAppliedUndoMap((prev) => ({
        ...prev,
        [pid]: { ...prev[pid], undoToken: undefined, note: msg },
      }));
      pushToast(t("common.ai.undo.done"), msg, "info");
    } catch (err) {
      pushToast(t("common.ai.undo.failed"), String(err), "error");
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
    pushToast(
      t("common.ai.multibuy.copyTitle"),
      t("common.ai.multibuy.copiedMessage", { count: indices.length }),
      "success"
    );
  };

  return {
    handleNewSession,
    handleClearSession,
    handleSwitchSession,
    handleRenameSession,
    handleTogglePinSession,
    handleSearchSessions,
    handleDeleteSessionById,
    handleExportMarkdown,
    handleCompactSession,
    handleUndoAction,
    handlePaste,
    handlePickImage,
    updateProposalDraft,
    handleApplyProposal,
    handleUndoProposal,
    handleCopyMultibuy,
  };
}
