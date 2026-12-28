/**
 * ESI 全生命周期管理标签页：本地加密声明、已授权角色列表、验活/续期/撤销与权限范围定制。
 */

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { apiGet, apiSend } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";
import { RhineBadge, RhineButton } from "../../ui/RhineControls";
import { RhineIcon } from "../../ui/RhineIcon";

interface ScopeItem {
  scope: string;
  label: string;
  description: string;
  access_type: "read_only" | "ui_action";
  privacy_note: string;
  tier: "core" | "optional";
  group?: "core" | "personal_industry" | "corp_industry";
  required_role?: string;
  default_enabled: boolean;
}

interface EsiAccountStatus {
  character_id: number;
  character_name: string;
  access_valid: boolean;
  access_expires_at: string;
  access_remaining_seconds: number;
  has_refresh_token: boolean;
  granted_scopes: string[];
  updated_at: string;
  storage_encryption: string;
}

interface EsiStatusResponse {
  client_id: string;
  default_client_id?: string;
  is_custom_client_id?: boolean;
  callback_url: string;
  ccp_manage_url: string;
  privacy_notice: string;
  scope_catalog: ScopeItem[];
  accounts: EsiAccountStatus[];
}

interface EsiAuthTabProps {
  /** 授权或撤销成功后通知父对话框刷新角色列表。 */
  onAuthChanged?: () => void;
}

/** 格式化剩余秒数为可读分钟文本。 */
function formatRemaining(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const mins = Math.floor(s / 60);
  if (mins >= 60) {
    const hours = Math.floor(mins / 60);
    const remMins = mins % 60;
    return remMins > 0 ? `${hours} 时 ${remMins} 分` : `${hours} 时`;
  }
  return `${mins} 分`;
}

/** 格式化 ISO 时间字符串为本机短时间文本。 */
function formatUpdatedAt(iso: string): string {
  if (!iso) return "未知";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export const EsiAuthTab: React.FC<EsiAuthTabProps> = ({ onAuthChanged }) => {
  const pushToast = useShellStore((s) => s.pushToast);

  const [status, setStatus] = useState<EsiStatusResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [selectedScopes, setSelectedScopes] = useState<string[]>([]);
  const [scopesInitialized, setScopesInitialized] = useState(false);

  const [authorizingKey, setAuthorizingKey] = useState<string | null>(null);
  const [refreshingId, setRefreshingId] = useState<number | null>(null);
  const [revokingId, setRevokingId] = useState<number | null>(null);
  const [confirmRevokeId, setConfirmRevokeId] = useState<number | null>(null);
  const [clientIdInput, setClientIdInput] = useState("");
  const [savingClientId, setSavingClientId] = useState(false);

  /** 拉取 ESI 授权状态与权限目录；默认仅勾选 core 核心基础权限（开箱即用不报 invalid_scope）。 */
  const loadStatus = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await apiGet<EsiStatusResponse>("/api/system/esi/status");
      setStatus(res);
      setClientIdInput(res.is_custom_client_id ? res.client_id : "");
      if (!scopesInitialized && Array.isArray(res.scope_catalog)) {
        const defaults = res.scope_catalog
          .filter((item) => item.tier === "core")
          .map((item) => item.scope);
        setSelectedScopes(defaults);
        setScopesInitialized(true);
      }
    } catch (err) {
      setError(`读取 ESI 授权状态失败：${String(err)}`);
    } finally {
      setLoading(false);
    }
  }, [scopesInitialized]);

  const handleSaveClientId = async () => {
    setSavingClientId(true);
    try {
      const res = await apiSend<{ ok?: boolean; client_id?: string; is_custom_client_id?: boolean }>(
        "PATCH",
        "/api/system/esi/client-id",
        { client_id: clientIdInput.trim() }
      );
      pushToast(
        "已保存 Client ID",
        res.is_custom_client_id ? "已切换为自定义 CCP 应用 Client ID" : "已恢复为内置默认 Client ID",
        "success"
      );
      await loadStatus();
    } catch (err) {
      pushToast("保存 Client ID 失败", String(err), "error");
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

  const resolveScopeGroup = (item: ScopeItem): "core" | "personal_industry" | "corp_industry" => {
    if (item.group === "core" || item.group === "personal_industry" || item.group === "corp_industry") {
      return item.group;
    }
    if (item.tier === "core") return "core";
    if (item.scope.includes(".corporations.") || item.scope.includes("corporation")) {
      return "corp_industry";
    }
    return "personal_industry";
  };

  const scopeGroups = useMemo(() => {
    const core: ScopeItem[] = [];
    const personal: ScopeItem[] = [];
    const corp: ScopeItem[] = [];
    for (const item of status?.scope_catalog ?? []) {
      const g = resolveScopeGroup(item);
      if (g === "core") core.push(item);
      else if (g === "corp_industry") corp.push(item);
      else personal.push(item);
    }
    return { core, personal, corp };
  }, [status]);

  const toggleScope = (scope: string) => {
    setSelectedScopes((prev) =>
      prev.includes(scope) ? prev.filter((s) => s !== scope) : [...prev, scope]
    );
  };

  /** 按当前勾选权限发起浏览器 OAuth 授权（新建或指定角色重新授权）。 */
  const handleAuthorize = async (characterName?: string) => {
    const key = characterName ? `reauth:${characterName}` : "new";
    if (authorizingKey) return;
    if (selectedScopes.length === 0) {
      setError("请至少勾选一项授权权限。");
      return;
    }
    setAuthorizingKey(key);
    setError("");
    try {
      const res = await apiSend<{ ok: boolean; character_name: string; note?: string }>(
        "POST",
        "/api/system/esi/authorize",
        {
          ...(characterName ? { character_name: characterName } : {}),
          scopes: selectedScopes,
          import_skills: true,
        }
      );
      pushToast(
        "ESI 授权成功",
        res.note || `已完成「${res.character_name}」授权`,
        "success"
      );
      await loadStatus();
      onAuthChanged?.();
    } catch (err) {
      setError(`授权失败：${String(err)}`);
    } finally {
      setAuthorizingKey(null);
    }
  };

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
      pushToast("验活成功", `已刷新「${characterName}」访问令牌`, "success");
    } catch (err) {
      setError(`刷新「${characterName}」令牌失败：${String(err)}`);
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
        "已撤销授权",
        res.message ||
          (res.remote_revoked
            ? `已注销并移除「${characterName}」的远端与本机令牌`
            : `已移除「${characterName}」的本机令牌`),
        res.remote_revoked ? "success" : "info"
      );
      onAuthChanged?.();
    } catch (err) {
      setError(`撤销「${characterName}」授权失败：${String(err)}`);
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
      {/* 顶部隐私与本地安全声明 */}
      <div className="p-2.5 rounded-[2px] bg-[var(--accent-cyan)]/8 border border-[var(--accent-cyan)]/40 flex flex-wrap items-start justify-between gap-2.5">
        <div className="flex-1 min-w-[260px] space-y-1">
          <div className="flex items-center gap-1.5 font-semibold text-[var(--accent-cyan)]" style={{ fontSize: "var(--fs-sm)" }}>
            <RhineIcon name="shield" size={14} />
            <span>本地安全与隐私声明</span>
          </div>
          <p className="text-[var(--text-primary)] leading-snug" style={{ fontSize: "var(--fs-xs)" }}>
            {status?.privacy_notice ||
              "所有 ESI 令牌均通过 Windows DPAPI / 系统钥匙串加密，仅保存在本机 user.db 中，绝不上传至任何第三方服务器。核心 5 项权限均为「纯只读」（无法转移 ISK、无法修改合同/挂单/制造任务）。"}
          </p>
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          <RhineButton
            size="compact"
            onClick={() => void loadStatus()}
            disabled={loading || anyBusy}
          >
            {loading ? "刷新中…" : "刷新状态"}
          </RhineButton>
          <RhineButton
            size="compact"
            onClick={() => window.open(ccpManageUrl, "_blank", "noopener,noreferrer")}
            title={ccpManageUrl}
          >
            打开 CCP 第三方应用管理页
          </RhineButton>
        </div>
      </div>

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
            已授权角色（{accounts.length}）
          </div>
          {status?.callback_url && (
            <span className="text-[var(--text-secondary)] truncate max-w-[360px]" style={{ fontSize: "var(--fs-xs)" }} title={status.callback_url}>
              回调：{status.callback_url}
            </span>
          )}
        </div>

        {loading && !status ? (
          <div className="p-4 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] text-center text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            正在读取已授权角色状态…
          </div>
        ) : accounts.length === 0 ? (
          <div className="p-4 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] text-center space-y-1">
            <div className="text-[var(--text-primary)] font-medium" style={{ fontSize: "var(--fs-sm)" }}>
              暂无已授权的 ESI 角色
            </div>
            <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
              请在下方确认需要的权限范围后，点击「按所选权限授权 / 添加新角色」完成 OAuth 登录。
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
                          有效 · 剩余 {formatRemaining(acc.access_remaining_seconds)}
                        </RhineBadge>
                      ) : (
                        <RhineBadge tone="yellow" className="!text-[10px]">
                          {acc.has_refresh_token ? "已过期 · 可静默续期" : "已过期 · 需重新授权"}
                        </RhineBadge>
                      )}
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      <RhineButton
                        size="compact"
                        disabled={anyBusy}
                        onClick={() => void handleRefresh(acc.character_id, acc.character_name)}
                      >
                        {isRefreshing ? "验活中…" : "刷新验活"}
                      </RhineButton>
                      <RhineButton
                        size="compact"
                        disabled={anyBusy}
                        onClick={() => void handleAuthorize(acc.character_name)}
                        title="按下方当前勾选的权限范围重新发起授权"
                      >
                        {isReauthing ? "授权中…" : "重新授权"}
                      </RhineButton>
                      {isConfirming ? (
                        <>
                          <RhineButton
                            size="compact"
                            variant="danger"
                            disabled={anyBusy}
                            onClick={() => void handleRevoke(acc.character_id, acc.character_name)}
                          >
                            {isRevoking ? "撤销中…" : "确认撤销"}
                          </RhineButton>
                          <RhineButton
                            size="compact"
                            disabled={isRevoking}
                            onClick={() => setConfirmRevokeId(null)}
                          >
                            取消
                          </RhineButton>
                        </>
                      ) : (
                        <RhineButton
                          size="compact"
                          variant="danger"
                          disabled={anyBusy}
                          onClick={() => setConfirmRevokeId(acc.character_id)}
                        >
                          撤销授权
                        </RhineButton>
                      )}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                    <div className="flex flex-wrap items-center gap-1">
                      <span className="shrink-0 mr-0.5">已获权限：</span>
                      {acc.granted_scopes.length === 0 ? (
                        <span>无</span>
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
                                {isUi ? "UI交互" : "只读"}
                              </span>
                            </span>
                          );
                        })
                      )}
                    </div>
                    <span className="shrink-0 tabular-nums">
                      最近刷新：{formatUpdatedAt(acc.updated_at)}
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
            授权权限范围定制
          </div>
          <div className="flex items-center gap-2">
            <RhineButton
              size="compact"
              onClick={() =>
                setSelectedScopes(scopeGroups.core.map((i) => i.scope))
              }
            >
              仅选核心 (5项)
            </RhineButton>
            <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
              已选 {selectedScopes.length} 项权限
            </span>
          </div>
        </div>

        {/* 自定义 CCP Client ID 配置条 */}
        <div className="p-2 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)]/35 flex flex-wrap items-center gap-2">
          <div className="text-[11px] text-[var(--text-secondary)] shrink-0">
            CCP 应用 Client ID：
          </div>
          <input
            type="text"
            value={clientIdInput}
            onChange={(e) => setClientIdInput(e.target.value)}
            placeholder={
              status?.default_client_id
                ? `留空使用内置默认（${status.default_client_id.slice(0, 8)}…，仅含 5 项核心权限）`
                : "留空使用内置默认（仅含 5 项核心权限）"
            }
            className="flex-1 min-w-[220px] h-[24px] px-2 text-[11px] rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] text-[var(--text-primary)] outline-none focus:border-[var(--primary)] font-mono"
          />
          <RhineButton
            size="compact"
            disabled={savingClientId}
            onClick={() => void handleSaveClientId()}
          >
            {savingClientId ? "保存中…" : "保存 Client ID"}
          </RhineButton>
          {status?.is_custom_client_id && (
            <RhineBadge tone="green">自定义</RhineBadge>
          )}
          <div className="w-full text-[10px] text-[var(--text-secondary)] leading-relaxed">
            内置 Client ID 仅在 CCP 开发者后台勾选了 5 项核心权限；如需使用「个人/军团仓库、蓝图、产线、合同、游戏内开窗」等扩展权限，请在 developers.eveonline.com 创建应用并勾选对应 Scope，回调地址填写{" "}
            <code className="font-mono text-[var(--text-primary)]">
              {status?.callback_url || "http://localhost:8721/callback"}
            </code>
          </div>
        </div>

        {/* 3 张分组卡片：核心基础 / 个人仓库与工业 / 小军团仓库与工业 */}
        {[
          {
            key: "core" as const,
            title: "核心基础（必选）",
            subtitle: "默认勾选，已验证可用，均为基础只读/常用能力",
            items: scopeGroups.core,
            borderActive: "border-[var(--primary)]/50 bg-[var(--primary)]/5",
            cardClass: "border-[var(--border)] bg-[var(--bg-surface-light)]/25",
          },
          {
            key: "personal_industry" as const,
            title: "个人仓库与工业（可选）",
            subtitle: "需在 CCP 开发者应用勾选对应 Scope，避免授权时报错 invalid_scope",
            items: scopeGroups.personal,
            borderActive: "border-[var(--accent-cyan)]/50 bg-[var(--accent-cyan)]/5",
            cardClass: "border-[var(--accent-cyan)]/35 bg-[var(--accent-cyan)]/5",
          },
          {
            key: "corp_industry" as const,
            title: "小军团仓库与工业（可选）",
            subtitle: "需在 CCP 开发者应用勾选对应 Scope（避免 invalid_scope），且角色在游戏内需具备标注的角色权限",
            items: scopeGroups.corp,
            borderActive: "border-[var(--accent-yellow)]/50 bg-[var(--accent-yellow)]/5",
            cardClass: "border-[var(--accent-yellow)]/35 bg-[var(--accent-yellow)]/5",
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
                    {group.items.filter((i) => selectedScopes.includes(i.scope)).length}/{group.items.length} 已选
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
                            {item.access_type === "ui_action" ? "UI交互" : "只读"}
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

        <div className="flex items-center justify-end pt-1">
          <RhineButton
            variant="primary"
            disabled={anyBusy || selectedScopes.length === 0}
            onClick={() => void handleAuthorize()}
          >
            {authorizingKey === "new" ? "等待浏览器完成授权…" : "按所选权限授权 / 添加新角色"}
          </RhineButton>
        </div>
      </div>
    </div>
  );
};
