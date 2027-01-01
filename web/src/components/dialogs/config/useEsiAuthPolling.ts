/**
 * ESI OAuth 异步授权轮询与权限分组 Hook。
 */

import { useCallback, useEffect, useRef, useState } from "react";
import type { TFunction } from "i18next";
import { apiGet, apiSend } from "../../../lib/api";
import type { ScopeItem } from "./esiAuthTypes";

export function resolveScopeGroup(
  item: ScopeItem
): "core" | "personal_industry" | "corp_industry" | "other_extensions" {
  if (
    item.group === "core" ||
    item.group === "personal_industry" ||
    item.group === "corp_industry" ||
    item.group === "other_extensions"
  ) {
    return item.group;
  }
  if (item.tier === "core") return "core";
  if (item.scope.includes(".corporations.") || item.scope.includes("corporation")) {
    return "corp_industry";
  }
  if (
    item.scope.startsWith("esi-ui.") ||
    item.scope.startsWith("esi-location.") ||
    item.scope.startsWith("esi-contracts.") ||
    item.scope.includes("standings")
  ) {
    return "other_extensions";
  }
  return "personal_industry";
}

interface UseEsiAuthPollingParams {
  selectedScopes: string[];
  emptyScopesError: string;
  t: TFunction;
  pushToast: (title: string, msg: string, type: "success" | "error" | "warning" | "info") => void;
  setError: (msg: string) => void;
  loadStatus: (syncSelection?: boolean) => Promise<void>;
  onAuthChanged?: () => void;
}

export function useEsiAuthPolling({
  selectedScopes,
  emptyScopesError,
  t,
  pushToast,
  setError,
  loadStatus,
  onAuthChanged,
}: UseEsiAuthPollingParams) {
  const [authorizingKey, setAuthorizingKey] = useState<string | null>(null);
  const [authJobId, setAuthJobId] = useState<string | null>(null);
  const [authStage, setAuthStage] = useState<string>("");
  const [partialWarning, setPartialWarning] = useState("");
  const pollTimerRef = useRef<number | null>(null);

  const stopPoll = useCallback(() => {
    if (pollTimerRef.current !== null) {
      window.clearTimeout(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  useEffect(() => () => stopPoll(), [stopPoll]);

  const handleCancelAuthorize = useCallback(async () => {
    stopPoll();
    const jid = authJobId;
    setAuthJobId(null);
    setAuthStage("");
    setAuthorizingKey(null);
    if (!jid) return;
    try {
      await apiSend("POST", `/api/system/esi/authorize/cancel/${jid}`);
      pushToast(t("dialogs.config.esiAuth.cancelledTitle"), t("dialogs.config.esiAuth.cancelledMsg"), "info");
    } catch {
      // 任务可能已结束，忽略取消错误
    }
  }, [authJobId, pushToast, stopPoll, t]);

  const handleAuthorize = useCallback(
    async (characterName?: string) => {
      const key = characterName ? `reauth:${characterName}` : "new";
      if (authorizingKey) return;
      if (selectedScopes.length === 0) {
        setError(emptyScopesError);
        return;
      }
      stopPoll();
      setAuthorizingKey(key);
      setAuthStage("waiting_browser");
      setError("");
      setPartialWarning("");
      try {
        const started = await apiSend<{ ok: boolean; job_id: string; stage: string }>(
          "POST",
          "/api/system/esi/authorize/start",
          {
            ...(characterName ? { character_name: characterName } : {}),
            scopes: selectedScopes,
            import_skills: true,
          }
        );
        const jid = started.job_id;
        setAuthJobId(jid);
        setAuthStage(started.stage || "waiting_browser");

        const poll = async () => {
          try {
            const st = await apiGet<{
              state: string;
              stage: string;
              character_name?: string;
              note?: string;
              error?: string;
            }>(`/api/system/esi/authorize/status/${jid}`);
            setAuthStage(st.stage || st.state);
            if (st.state === "running") {
              pollTimerRef.current = window.setTimeout(() => void poll(), 700);
              return;
            }
            stopPoll();
            setAuthJobId(null);
            setAuthorizingKey(null);
            setAuthStage("");
            if (st.state === "done") {
              pushToast(
                t("dialogs.config.esiAuth.authSuccessTitle"),
                st.note || t("dialogs.config.esiAuth.authSuccessFallback", { name: st.character_name || "" }),
                "success"
              );
              await loadStatus(true);
              onAuthChanged?.();
            } else if (st.state === "partial") {
              const msg = st.note || t("dialogs.config.esiAuth.partialFallback", { name: st.character_name || "" });
              setPartialWarning(msg);
              pushToast(t("dialogs.config.esiAuth.partialTitle"), msg, "warning");
              await loadStatus(true);
              onAuthChanged?.();
            } else if (st.state === "cancelled") {
              // 用户主动取消
            } else {
              setError(st.error || t("dialogs.config.esiAuth.authFailedFallback"));
            }
          } catch (err) {
            stopPoll();
            setAuthJobId(null);
            setAuthorizingKey(null);
            setAuthStage("");
            setError(t("dialogs.config.esiAuth.pollFailed", { err: String(err) }));
          }
        };

        pollTimerRef.current = window.setTimeout(() => void poll(), 500);
      } catch (err) {
        setAuthorizingKey(null);
        setAuthStage("");
        setAuthJobId(null);
        setError(t("dialogs.config.esiAuth.startFailed", { err: String(err) }));
      }
    },
    [authorizingKey, loadStatus, onAuthChanged, pushToast, selectedScopes, setError, stopPoll, t]
  );

  return {
    authorizingKey,
    authStage,
    partialWarning,
    handleAuthorize,
    handleCancelAuthorize,
  };
}
