/**
 * ESI 全生命周期管理标签页：本地加密声明、已授权角色列表、验活/续期/撤销与权限范围定制。
 */

import React, { useCallback, useEffect, useMemo, useState } from "react";
import i18n from "../../../i18n";
import {
  type EsiAccountStatus,
  type EsiAuthTabProps,
  type EsiStatusResponse,
  type ScopeItem,
} from "./esiAuthTypes";
import { resolveScopeGroup, useEsiAuthPolling } from "./useEsiAuthPolling";

/** 格式化剩余秒数为可读分钟文本。 */
function formatRemaining(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const mins = Math.floor(s / 60);
  if (mins >= 60) {
    const hours = Math.floor(mins / 60);
    const remMins = mins % 60;
    return remMins > 0
      ? i18n.t("dialogs.config.esiAuth.hoursMins", { hours, mins: remMins })
      : i18n.t("dialogs.config.esiAuth.hoursOnly", { hours });
  }
  return i18n.t("dialogs.config.esiAuth.minsOnly", { mins });
}

/** 格式化 ISO 时间字符串为本机短时间文本。 */
function formatUpdatedAt(iso: string): string {
  if (!iso) return i18n.t("dialogs.config.esiAuth.unknownTime");
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(i18n.language || "zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { openExternalUrl } from "../../../lib/desktop";
import { useShellStore } from "../../../stores/useShellStore";
import { RhineBadge, RhineButton } from "../../ui/RhineControls";
import { RhineIcon } from "../../ui/RhineIcon";

/** 根据当前选中角色与已授权账号列表，推导权限勾选框的真实回显范围。 */
export function resolveAccountScopes(
  accounts: EsiAccountStatus[],
  catalog: ScopeItem[],
  selectedCharacterId?: number,
  selectedCharacterName?: string
): string[] {
  const catalogSet = new Set(catalog.map((item) => item.scope));
  const coreDefaults = catalog.filter((item) => item.tier === "core").map((item) => item.scope);
  const nameLower = (selectedCharacterName || "").trim().toLowerCase();

  let matched: EsiAccountStatus | undefined;
  if (selectedCharacterId && selectedCharacterId > 0) {
    matched = accounts.find((acc) => acc.character_id === selectedCharacterId);
  }
  if (!matched && nameLower) {
    matched = accounts.find((acc) => (acc.character_name || "").trim().toLowerCase() === nameLower);
  }
  if (!matched && accounts.length > 0 && !selectedCharacterId && !nameLower) {
    matched = [...accounts].sort((a, b) => (b.granted_scopes?.length ?? 0) - (a.granted_scopes?.length ?? 0))[0];
  }
  if (matched && Array.isArray(matched.granted_scopes) && matched.granted_scopes.length > 0) {
    const valid = matched.granted_scopes.filter((s) => catalogSet.has(s));
    if (valid.length > 0) {
      return Array.from(new Set(valid));
    }
  }
  return coreDefaults;
}

export const EsiAuthTab: React.FC<EsiAuthTabProps> = ({
  selectedCharacterId,
  selectedCharacterName,
  onAuthChanged,
}) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);

  const [status, setStatus] = useState<EsiStatusResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [selectedScopes, setSelectedScopes] = useState<string[]>([]);
  const [scopesInitialized, setScopesInitialized] = useState(false);
  const [refreshingId, setRefreshingId] = useState<number | null>(null);
  const [revokingId, setRevokingId] = useState<number | null>(null);
  const [confirmRevokeId, setConfirmRevokeId] = useState<number | null>(null);
  const [clientIdInput, setClientIdInput] = useState("");
  const [savingClientId, setSavingClientId] = useState(false);
  const [privacyOpen, setPrivacyOpen] = useState(false);
  const [clientIdOpen, setClientIdOpen] = useState(false);

  /** 拉取 ESI 授权状态与权限目录；首次加载或授权完成后同步回显当前角色真实已授权权限。 */
  const loadStatus = useCallback(
    async (syncSelection = false) => {
      setLoading(true);
      setError("");
      try {
        const res = await apiGet<EsiStatusResponse>("/api/system/esi/status");
        setStatus(res);
        setClientIdInput(res.is_custom_client_id ? res.client_id : "");
        if ((syncSelection || !scopesInitialized) && Array.isArray(res.scope_catalog)) {
          const nextScopes = resolveAccountScopes(
            Array.isArray(res.accounts) ? res.accounts : [],
            res.scope_catalog,
            selectedCharacterId,
            selectedCharacterName
          );
          setSelectedScopes(nextScopes);
          setScopesInitialized(true);
        }
      } catch (err) {
        setError(t("dialogs.config.esiAuth.loadStatusFailed", { error: String(err) }));
      } finally {
        setLoading(false);
      }
    },
    [scopesInitialized, selectedCharacterId, selectedCharacterName, t]
  );

  // 切换顶部角色时，同步回显该角色真实的已授权权限集合
  useEffect(() => {
    if (!status || !Array.isArray(status.scope_catalog)) return;
    setSelectedScopes(
      resolveAccountScopes(
        Array.isArray(status.accounts) ? status.accounts : [],
        status.scope_catalog,
        selectedCharacterId,
        selectedCharacterName
      )
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedCharacterId, selectedCharacterName]);

  const handleSaveClientId = async () => {
    setSavingClientId(true);
    try {
      const res = await apiSend<{ ok?: boolean; client_id?: string; is_custom_client_id?: boolean }>(
        "PATCH",
        "/api/system/esi/client-id",
        { client_id: clientIdInput.trim() }
      );
      pushToast(
        t("dialogs.config.esiAuth.clientIdSavedTitle"),
        res.is_custom_client_id
          ? t("dialogs.config.esiAuth.clientIdCustomSaved")
          : t("dialogs.config.esiAuth.clientIdDefaultRestored"),
        "success"
      );
      await loadStatus();
    } catch (err) {
      pushToast(t("dialogs.config.esiAuth.clientIdSaveFailed"), String(err), "error");
    } finally {
      setSavingClientId(false);
    }
  };

  useEffect(() => {
    void loadStatus();
  }, [loadStatus]);

  const scopeMap = useMemo(() => {
    const map = new Map<string, ScopeItem>();
    for (const item of status?.scope_catalog ?? []) {
      map.set(item.scope, item);
    }
    return map;
  }, [status]);

  const scopeGroups = useMemo(() => {
    const core: ScopeItem[] = [];
    const personal: ScopeItem[] = [];
    const corp: ScopeItem[] = [];
    const other: ScopeItem[] = [];
    for (const item of status?.scope_catalog ?? []) {
      const g = resolveScopeGroup(item);
      if (g === "core") core.push(item);
      else if (g === "corp_industry") corp.push(item);
      else if (g === "other_extensions") other.push(item);
      else personal.push(item);
    }
    return { core, personal, corp, other };
  }, [status]);

  const toggleScope = (scope: string) => {
    setSelectedScopes((prev) =>
      prev.includes(scope) ? prev.filter((s) => s !== scope) : [...prev, scope]
    );
  };

  const {
    authorizingKey,
    authStage,
    partialWarning,
    handleAuthorize,
    handleCancelAuthorize,
  } = useEsiAuthPolling({
    selectedScopes,
    emptyScopesError: t("dialogs.config.esiAuth.emptyScopesError"),
    t,
    pushToast,
    setError,
    loadStatus,
    onAuthChanged,
  });

  /** 刷新指定角色令牌并原地更新账号状态。 */
  const handleRefresh = async (characterId: number, characterName: string) => {
    if (refreshingId !== null) return;
    setRefreshingId(characterId);
    setError("");
    try {
      const res = await apiSend<{ ok?: boolean; account?: EsiAccountStatus }>("POST", "/api/system/esi/refresh", {
        character_id: characterId,
      });
      const updated = res.account;
      if (updated) {
        setStatus((prev) => {
          if (!prev) return prev;
          return {
            ...prev,
            accounts: prev.accounts.map((acc) =>
              acc.character_id === characterId ? updated : acc
            ),
          };
        });
      }
      pushToast(
        t("dialogs.config.esiAuth.refreshOkTitle"),
        t("dialogs.config.esiAuth.refreshOkMsg", { name: characterName }),
        "success"
      );
    } catch (err) {
      setError(t("dialogs.config.esiAuth.refreshFailed", { name: characterName, error: String(err) }));
    } finally {
      setRefreshingId(null);
    }
  };

  /** 撤销指定角色授权并移除记录，随后通知父组件同步角色列表。 */
  const handleRevoke = async (characterId: number, characterName: string) => {
    if (revokingId !== null) return;
    setRevokingId(characterId);
    setError("");
    try {
      const res = await apiSend<{
        ok: boolean;
        remote_revoked: boolean;
        character_id: number;
        character_name?: string;
        message?: string;
      }>("POST", "/api/system/esi/revoke", {
        character_id: characterId,
      });
      setConfirmRevokeId(null);
      setStatus((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          accounts: prev.accounts.filter((acc) => acc.character_id !== characterId),
        };
      });
      pushToast(
        t("dialogs.config.esiAuth.revokeOkTitle"),
        res.message ||
          (res.remote_revoked
            ? t("dialogs.config.esiAuth.revokeRemoteMsg", { name: characterName })
            : t("dialogs.config.esiAuth.revokeLocalMsg", { name: characterName })),
        res.remote_revoked ? "success" : "info"
      );
      onAuthChanged?.();
    } catch (err) {
      setError(t("dialogs.config.esiAuth.revokeFailed", { name: characterName, error: String(err) }));
    } finally {
      setRevokingId(null);
    }
  };

  const rawCcpUrl = status?.ccp_manage_url || "";
  const ccpManageUrl = /^https:\/\//i.test(rawCcpUrl)
    ? rawCcpUrl
    : "https://community.eveonline.com/support/third-party-applications/";
  const accounts = status?.accounts ?? [];
  const anyBusy = authorizingKey !== null || refreshingId !== null || revokingId !== null;

  return (
    <div className="h-full overflow-auto space-y-3 pr-1">
      {/* 顶部精简操作栏（隐私说明默认折叠） */}
      <div className="p-2 rounded-[2px] bg-[var(--accent-cyan)]/8 border border-[var(--accent-cyan)]/40 space-y-1.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => setPrivacyOpen((v) => !v)}
            className="flex items-center gap-1.5 font-semibold text-[var(--accent-cyan)] cursor-pointer hover:underline"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            <RhineIcon name="shield" size={14} />
            <span>{privacyOpen ? t("dialogs.config.esiAuth.privacyToggleOpen") : t("dialogs.config.esiAuth.privacyToggleClosed")}</span>
          </button>
          <div className="flex flex-wrap items-center gap-1.5 shrink-0">
            <RhineButton
              size="compact"
              onClick={() => void loadStatus()}
              disabled={loading || anyBusy}
            >
              {loading ? t("dialogs.config.esiAuth.refreshing") : t("dialogs.config.esiAuth.refreshStatus")}
            </RhineButton>
            <RhineButton
              size="compact"
              onClick={() => void openExternalUrl("https://developers.eveonline.com")}
              title="https://developers.eveonline.com"
            >
              {t("dialogs.config.esiAuth.ccpDeveloperPortal")}
            </RhineButton>
            <RhineButton
              size="compact"
              onClick={() => void openExternalUrl(ccpManageUrl)}
              title={ccpManageUrl}
            >
              {t("dialogs.config.esiAuth.ccpAuthManage")}
            </RhineButton>
          </div>
        </div>
        {privacyOpen && (
          <p className="text-[var(--text-primary)] leading-snug pt-1 border-t border-[var(--accent-cyan)]/25" style={{ fontSize: "var(--fs-xs)" }}>
            {status?.privacy_notice || t("dialogs.config.esiAuth.privacyNoticeFallback")}
          </p>
        )}
      </div>

      {authorizingKey && (
        <div className="p-2.5 rounded-[2px] bg-[var(--primary)]/10 border border-[var(--primary)]/50 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-3 text-[var(--text-primary)]" style={{ fontSize: "var(--fs-xs)" }}>
            <span className={authStage === "waiting_browser" ? "text-[var(--primary)] font-semibold" : "text-[var(--accent-green)]"}>
              {t("dialogs.config.esiAuth.step1")}
            </span>
            <span className="text-[var(--text-secondary)]">→</span>
            <span className={authStage === "exchanging_token" ? "text-[var(--primary)] font-semibold" : authStage === "syncing_skills" ? "text-[var(--accent-green)]" : "text-[var(--text-secondary)]"}>
              {t("dialogs.config.esiAuth.step2")}
            </span>
            <span className="text-[var(--text-secondary)]">→</span>
            <span className={authStage === "syncing_skills" ? "text-[var(--primary)] font-semibold" : "text-[var(--text-secondary)]"}>
              {t("dialogs.config.esiAuth.step3")}
            </span>
          </div>
          <RhineButton size="compact" variant="danger" onClick={() => void handleCancelAuthorize()}>
            {t("dialogs.config.esiAuth.cancelAuth")}
          </RhineButton>
        </div>
      )}

      {partialWarning && (
        <div
          className="px-2.5 py-1.5 rounded-[2px] bg-[var(--accent-yellow)]/10 border border-[var(--accent-yellow)]/50 text-[var(--accent-yellow)]"
          style={{ fontSize: "var(--fs-xs)" }}
        >
          {partialWarning}
        </div>
      )}

      {error && (
        <div
          className="px-2.5 py-1.5 rounded-[2px] bg-[var(--accent-red)]/10 border border-[var(--accent-red)]/50 text-[var(--accent-red)]"
          style={{ fontSize: "var(--fs-xs)" }}
        >
          {error}
        </div>
      )}

      {/* 已授权角色列表 */}
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <div className="font-bold text-[var(--primary)]" style={{ fontSize: "var(--fs-md)" }}>
            {t("dialogs.config.esiAuth.authorizedAccountsTitle", { count: accounts.length })}
          </div>
          {status?.callback_url && (
            <span className="text-[var(--text-secondary)] truncate max-w-[360px]" style={{ fontSize: "var(--fs-xs)" }} title={status.callback_url}>
              {t("dialogs.config.esiAuth.callbackLabel", { url: status.callback_url })}
            </span>
          )}
        </div>

        {loading && !status ? (
          <div className="p-4 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] text-center text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            {t("dialogs.config.esiAuth.loadingAccounts")}
          </div>
        ) : accounts.length === 0 ? (
          <div className="p-4 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] text-center space-y-1">
            <div className="text-[var(--text-primary)] font-medium" style={{ fontSize: "var(--fs-sm)" }}>
              {t("dialogs.config.esiAuth.noAccountsTitle")}
            </div>
            <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
              {t("dialogs.config.esiAuth.noAccountsHint")}
            </div>
          </div>
        ) : (
          <div className="space-y-2">
            {accounts.map((acc) => {
              const isConfirming = confirmRevokeId === acc.character_id;
              const isRefreshing = refreshingId === acc.character_id;
              const isRevoking = revokingId === acc.character_id;
              const isReauthing = authorizingKey === `reauth:${acc.character_name}`;

              return (
                <div
                  key={acc.character_id}
                  className="p-2.5 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] space-y-2"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                      <span className="font-semibold text-[var(--text-bright)] truncate">
                        {acc.character_name}
                      </span>
                      <span className="text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
                        ID: {acc.character_id}
                      </span>
                      <RhineBadge tone="cyan" className="!text-[10px]">
                        {acc.storage_encryption || "Windows DPAPI"}
                      </RhineBadge>
                      {acc.access_valid ? (
                        <RhineBadge tone="green" className="!text-[10px] tabular-nums">
                          {t("dialogs.config.esiAuth.validRemaining", { time: formatRemaining(acc.access_remaining_seconds) })}
                        </RhineBadge>
                      ) : (
                        <RhineBadge tone="yellow" className="!text-[10px]">
                          {acc.has_refresh_token
                            ? t("dialogs.config.esiAuth.expiredRefreshable")
                            : t("dialogs.config.esiAuth.expiredReauth")}
                        </RhineBadge>
                      )}
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      <RhineButton
                        size="compact"
                        disabled={anyBusy}
                        onClick={() => void handleRefresh(acc.character_id, acc.character_name)}
                      >
                        {isRefreshing ? t("dialogs.config.esiAuth.verifying") : t("dialogs.config.esiAuth.verifyToken")}
                      </RhineButton>
                      <RhineButton
                        size="compact"
                        disabled={anyBusy}
                        onClick={() => void handleAuthorize(acc.character_name)}
                        title={t("dialogs.config.esiAuth.reauthTitle")}
                      >
                        {isReauthing ? t("dialogs.config.esiAuth.reauthorizing") : t("dialogs.config.esiAuth.reauth")}
                      </RhineButton>
                      {isConfirming ? (
                        <>
                          <RhineButton
                            size="compact"
                            variant="danger"
                            disabled={anyBusy}
                            onClick={() => void handleRevoke(acc.character_id, acc.character_name)}
                          >
                            {isRevoking ? t("dialogs.config.esiAuth.revoking") : t("dialogs.config.esiAuth.confirmRevoke")}
                          </RhineButton>
                          <RhineButton
                            size="compact"
                            disabled={isRevoking}
                            onClick={() => setConfirmRevokeId(null)}
                          >
                            {t("dialogs.config.esiAuth.cancel")}
                          </RhineButton>
                        </>
                      ) : (
                        <RhineButton
                          size="compact"
                          variant="danger"
                          disabled={anyBusy}
                          onClick={() => setConfirmRevokeId(acc.character_id)}
                        >
                          {t("dialogs.config.esiAuth.revokeAuth")}
                        </RhineButton>
                      )}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                    <div className="flex flex-wrap items-center gap-1">
                      <span className="shrink-0 mr-0.5">{t("dialogs.config.esiAuth.grantedScopesLabel")}</span>
                      {acc.granted_scopes.length === 0 ? (
                        <span>{t("dialogs.config.esiAuth.noScopes")}</span>
                      ) : (
                        acc.granted_scopes.map((scope) => {
                          const meta = scopeMap.get(scope);
                          const isUi = meta?.access_type === "ui_action";
                          return (
                            <span
                              key={scope}
                              title={meta ? `${scope}\n${meta.description}` : scope}
                              className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-primary)]"
                              style={{ fontSize: "10px" }}
                            >
                              <span>{meta?.label || scope}</span>
                              <span className={isUi ? "text-[var(--accent-yellow)]" : "text-[var(--accent-green)]"}>
                                {isUi ? t("dialogs.config.esiAuth.scopeUiAction") : t("dialogs.config.esiAuth.scopeReadOnly")}
                              </span>
                            </span>
                          );
                        })
                      )}
                    </div>
                    <span className="shrink-0 tabular-nums">
                      {t("dialogs.config.esiAuth.lastRefreshed", { time: formatUpdatedAt(acc.updated_at) })}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* 授权权限范围定制区 */}
      <div className="p-2.5 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] space-y-2.5">
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <div className="font-bold text-[var(--primary)]" style={{ fontSize: "var(--fs-md)" }}>
            {t("dialogs.config.esiAuth.scopeCustomTitle")}
          </div>
          <div className="flex items-center gap-2">
            <RhineButton
              size="compact"
              onClick={() =>
                setSelectedScopes(scopeGroups.core.map((i) => i.scope))
              }
            >
              {t("dialogs.config.esiAuth.selectCoreOnly")}
            </RhineButton>
            <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
              {t("dialogs.config.esiAuth.selectedScopesCount", { count: selectedScopes.length })}
            </span>
          </div>
        </div>

        {/* 自定义 CCP Client ID（默认折叠） */}
        <div className="p-2 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)]/35 space-y-2">
          <div className="flex items-center justify-between gap-2">
            <button
              type="button"
              onClick={() => setClientIdOpen((v) => !v)}
              className="text-[11px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer flex items-center gap-1.5"
            >
              <span>{clientIdOpen ? "▼" : "▶"} {t("dialogs.config.esiAuth.clientIdToggle")}</span>
              {status?.is_custom_client_id && <RhineBadge tone="green">{t("dialogs.config.esiAuth.customBadge")}</RhineBadge>}
            </button>
          </div>
          {clientIdOpen && (
            <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-[var(--border)]/50">
              <input
                type="text"
                value={clientIdInput}
                onChange={(e) => setClientIdInput(e.target.value)}
                placeholder={
                  status?.default_client_id
                    ? t("dialogs.config.esiAuth.clientIdPlaceholderWithDefault", {
                        prefix: status.default_client_id.slice(0, 8),
                      })
                    : t("dialogs.config.esiAuth.clientIdPlaceholder")
                }
                className="flex-1 min-w-[220px] h-[24px] px-2 text-[11px] rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] text-[var(--text-primary)] outline-none focus:border-[var(--primary)] font-mono"
              />
              <RhineButton
                size="compact"
                disabled={savingClientId}
                onClick={() => void handleSaveClientId()}
              >
                {savingClientId ? t("dialogs.config.esiAuth.savingClientId") : t("dialogs.config.esiAuth.saveClientId")}
              </RhineButton>
              <div className="w-full text-[10px] text-[var(--text-secondary)] leading-relaxed">
                {t("dialogs.config.esiAuth.clientIdHint")}{" "}
                <code className="font-mono text-[var(--text-primary)]">
                  {status?.callback_url || "http://localhost:8721/callback"}
                </code>
              </div>
            </div>
          )}
        </div>

        {/* 3 张分组卡片：核心基础 / 个人仓库与工业 / 小军团仓库与工业 */}
        {[
          {
            key: "core" as const,
            title: t("dialogs.config.esiAuth.coreGroupTitle"),
            subtitle: t("dialogs.config.esiAuth.coreGroupSubtitle"),
            items: scopeGroups.core,
            borderActive: "border-[var(--primary)]/50 bg-[var(--primary)]/5",
            cardClass: "border-[var(--border)] bg-[var(--bg-surface-light)]/25",
          },
          {
            key: "personal_industry" as const,
            title: t("dialogs.config.esiAuth.personalGroupTitle"),
            subtitle: t("dialogs.config.esiAuth.personalGroupSubtitle"),
            items: scopeGroups.personal,
            borderActive: "border-[var(--accent-cyan)]/50 bg-[var(--accent-cyan)]/5",
            cardClass: "border-[var(--accent-cyan)]/35 bg-[var(--accent-cyan)]/5",
          },
          {
            key: "corp_industry" as const,
            title: t("dialogs.config.esiAuth.corpGroupTitle"),
            subtitle: t("dialogs.config.esiAuth.corpGroupSubtitle"),
            items: scopeGroups.corp,
            borderActive: "border-[var(--accent-yellow)]/50 bg-[var(--accent-yellow)]/5",
            cardClass: "border-[var(--accent-yellow)]/35 bg-[var(--accent-yellow)]/5",
          },
          {
            key: "other_extensions" as const,
            title: t("dialogs.config.esiAuth.otherGroupTitle"),
            subtitle: t("dialogs.config.esiAuth.otherGroupSubtitle"),
            items: scopeGroups.other,
            borderActive: "border-[var(--text-secondary)]/50 bg-[var(--bg-surface-light)]/50",
            cardClass: "border-[var(--border)] bg-[var(--bg-surface-light)]/20",
          },
        ]
          .filter((group) => group.items.length > 0)
          .map((group) => (
            <div
              key={group.key}
              className={`p-2.5 rounded-[2px] border space-y-2 ${group.cardClass}`}
            >
              <div className="space-y-0.5">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <span className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-sm)" }}>
                    {group.title}
                  </span>
                  <span className="text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "10px" }}>
                    {t("dialogs.config.esiAuth.groupSelectedRatio", {
                      selected: group.items.filter((i) => selectedScopes.includes(i.scope)).length,
                      total: group.items.length,
                    })}
                  </span>
                </div>
                <div className="text-[var(--text-secondary)] leading-snug" style={{ fontSize: "var(--fs-xs)" }}>
                  {group.subtitle}
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-1.5">
                {group.items.map((item) => {
                  const checked = selectedScopes.includes(item.scope);
                  return (
                    <label
                      key={item.scope}
                      className={`flex items-start gap-2 p-2 rounded-[2px] border cursor-pointer transition-colors ${
                        checked
                          ? group.borderActive
                          : "border-[var(--border)] bg-[var(--bg-surface)]/70 hover:bg-[var(--bg-hover)]"
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleScope(item.scope)}
                        className="mt-0.5 accent-[var(--primary)] cursor-pointer shrink-0"
                      />
                      <div className="min-w-0 space-y-0.5">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-medium text-[var(--text-bright)]" style={{ fontSize: "var(--fs-sm)" }}>
                            {item.label}
                          </span>
                          <RhineBadge
                            tone={item.access_type === "ui_action" ? "yellow" : "green"}
                            className="!text-[10px]"
                          >
                            {item.access_type === "ui_action"
                              ? t("dialogs.config.esiAuth.scopeUiAction")
                              : t("dialogs.config.esiAuth.scopeReadOnly")}
                          </RhineBadge>
                          {item.required_role && (
                            <RhineBadge tone="cyan" className="!text-[10px]">
                              {item.required_role}
                            </RhineBadge>
                          )}
                        </div>
                        <div className="text-[var(--text-secondary)] leading-snug" style={{ fontSize: "var(--fs-xs)" }}>
                          {item.description}
                        </div>
                        {item.privacy_note && (
                          <div className="text-[var(--text-secondary)]/85 leading-snug" style={{ fontSize: "10px" }}>
                            {item.privacy_note}
                          </div>
                        )}
                      </div>
                    </label>
                  );
                })}
              </div>
            </div>
          ))}

        <div className="flex items-center justify-end gap-2 pt-1">
          {authorizingKey && (
            <RhineButton variant="danger" onClick={() => void handleCancelAuthorize()}>
              {t("dialogs.config.esiAuth.cancelAuth")}
            </RhineButton>
          )}
          <RhineButton
            variant="primary"
            disabled={anyBusy || selectedScopes.length === 0}
            onClick={() => void handleAuthorize()}
          >
            {authorizingKey === "new" ? t("dialogs.config.esiAuth.authorizingBtn") : t("dialogs.config.esiAuth.authorizeNewBtn")}
          </RhineButton>
        </div>
      </div>
    </div>
  );
};
