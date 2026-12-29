/**
 * 个人 / 小军团 ESI 仓库与蓝图同步导入弹窗：拉取分组预览、多选空间站/分部并按全量或增量模式导入当前机库。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { getHangarDisplayLabel, type HangarOption } from "../../../components/dialogs/StorageDialogs";
import { RhineBadge, RhineButton, RhineSelect } from "../../../components/ui/RhineControls";
import { RhineDialog } from "../../../components/ui/RhineDialog";
import { RhineIcon } from "../../../components/ui/RhineIcon";
import { apiFetch, apiGet, apiSend } from "../../../lib/api";
import { fetchCached, STALE_TIME } from "../../../lib/queryClient";
import { useShellStore } from "../../../stores/useShellStore";
import type { ImportMode } from "../types";

export type EsiImportScope = "personal" | "corp";
export type EsiImportKind = "items" | "blueprints";

export interface EsiPreviewGroup {
  key: string;
  label: string;
  location_id?: number | null;
  location_name?: string;
  division?: string;
  count: number;
  items?: unknown[];
}

interface EsiPreviewResponse {
  ok: boolean;
  scope: EsiImportScope;
  kind: EsiImportKind;
  char_id?: number | null;
  corp_id?: number | null;
  groups?: EsiPreviewGroup[];
  error?: string;
  message?: string;
}

interface EsiApplyResponse {
  ok: boolean;
  applied?: number;
  skipped?: number;
  message?: string;
  error?: string;
}

interface EsiCharacterOption {
  character_id: number;
  character_name: string;
}

interface EsiStatusBrief {
  accounts?: EsiCharacterOption[];
}

export interface EsiImportDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  kind: EsiImportKind;
  hangars: HangarOption[];
  defaultHangarId: number | null;
  onApplied: () => void;
}

/** 根据后端返回的状态码与错误文案生成清晰的中文诊断说明。 */
function classifyEsiError(rawError: string, httpStatus?: number): {
  title: string;
  detail: string;
  isScopeMissing: boolean;
  isRoleMissing: boolean;
} {
  const lower = rawError.toLowerCase();
  const isRoleMissing =
    lower.includes("director") ||
    lower.includes("factory manager") ||
    lower.includes("factory_manager") ||
    lower.includes("role") ||
    lower.includes("角色") ||
    lower.includes("总监") ||
    lower.includes("工厂经理");
  const isScopeMissing =
    lower.includes("scope") ||
    lower.includes("invalid_scope") ||
    lower.includes("read_assets") ||
    lower.includes("read_blueprints") ||
    lower.includes("未授权") ||
    lower.includes("权限范围");

  if (isRoleMissing) {
    return {
      title: "缺少游戏内军团角色权限",
      detail: rawError || "当前角色缺少 Director 或 Factory Manager 角色，无法读取军团资产或蓝图。",
      isScopeMissing: false,
      isRoleMissing: true,
    };
  }
  if (isScopeMissing || httpStatus === 403) {
    return {
      title: httpStatus === 403 ? "ESI 权限不足（HTTP 403）" : "缺少对应 ESI Scope 授权",
      detail:
        rawError ||
        "当前角色未勾选个人/军团仓库与蓝图对应的 ESI Scope，或游戏内角色权限不足。请前往 ESI 授权管理重新授权。",
      isScopeMissing: true,
      isRoleMissing: false,
    };
  }
  return {
    title: "拉取 ESI 预览失败",
    detail: rawError || "请检查网络连接、ESI 令牌有效性以及当前角色是否已完成授权。",
    isScopeMissing: false,
    isRoleMissing: false,
  };
}

/** 渲染个人/小军团 ESI 资产与蓝图同步导入弹窗。 */
export const EsiImportDialog: React.FC<EsiImportDialogProps> = ({
  open,
  onOpenChange,
  kind,
  hangars,
  defaultHangarId,
  onApplied,
}) => {
  const pushToast = useShellStore((s) => s.pushToast);
  const openDialog = useShellStore((s) => s.openDialog);

  const [scope, setScope] = useState<EsiImportScope>("personal");
  const [mode, setMode] = useState<ImportMode>("incremental");
  const [targetHangarId, setTargetHangarId] = useState<number | null>(defaultHangarId);
  const [charId, setCharId] = useState<string>("");
  const [accounts, setAccounts] = useState<EsiCharacterOption[]>([]);

  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState(false);
  const [preview, setPreview] = useState<EsiPreviewResponse | null>(null);
  const [errorInfo, setErrorInfo] = useState<ReturnType<typeof classifyEsiError> | null>(null);
  const [selectedKeys, setSelectedKeys] = useState<string[]>([]);
  const previewReqRef = useRef(0);
  const defaultHangarIdRef = useRef(defaultHangarId);
  defaultHangarIdRef.current = defaultHangarId;
  const hangarsRef = useRef(hangars);
  hangarsRef.current = hangars;

  useEffect(() => {
    if (!open) {
      previewReqRef.current += 1;
      return;
    }
    setTargetHangarId(defaultHangarIdRef.current ?? hangarsRef.current[0]?.id ?? null);
    setErrorInfo(null);
    setPreview(null);
    setSelectedKeys([]);

    let cancelled = false;
    fetchCached(
      ["system", "esi-status"],
      () => apiGet<EsiStatusBrief>("/api/system/esi/status"),
      STALE_TIME.PLANS
    )
      .then((res) => {
        if (cancelled) return;
        const list = Array.isArray(res.accounts) ? res.accounts : [];
        setAccounts(list);
        if (list.length > 0) {
          setCharId((prev) => prev || String(list[0].character_id));
        }
      })
      .catch(() => {
        if (!cancelled) setAccounts([]);
      });

    return () => {
      cancelled = true;
    };
  }, [open]);

  const loadPreview = useCallback(
    async (nextScope: EsiImportScope, nextCharId: string) => {
      const reqId = ++previewReqRef.current;
      setLoading(true);
      setErrorInfo(null);
      setPreview(null);
      setSelectedKeys([]);
      try {
        const params = new URLSearchParams({
          scope: nextScope,
          kind,
        });
        if (nextCharId) params.set("char_id", nextCharId);
        const resp = await apiFetch(`/api/inventory/esi/preview?${params.toString()}`, {
          headers: { Accept: "application/json" },
        });
        const text = await resp.text().catch(() => "");
        if (reqId !== previewReqRef.current) return;
        let data: EsiPreviewResponse | null = null;
        try {
          data = text ? (JSON.parse(text) as EsiPreviewResponse) : null;
        } catch {
          data = null;
        }

        if (!resp.ok || !data || data.ok === false) {
          const rawMsg =
            data?.error || data?.message || (data as { detail?: string } | null)?.detail || text || `HTTP ${resp.status}`;
          setErrorInfo(classifyEsiError(rawMsg, resp.status));
          return;
        }

        const groups = Array.isArray(data.groups) ? data.groups : [];
        setPreview({ ...data, groups });
        setSelectedKeys(groups.map((g) => g.key));
      } catch (err) {
        if (reqId !== previewReqRef.current) return;
        setErrorInfo(classifyEsiError(String(err)));
      } finally {
        if (reqId === previewReqRef.current) setLoading(false);
      }
    },
    [kind]
  );

  useEffect(() => {
    if (!open) return;
    void loadPreview(scope, charId);
  }, [open, scope, charId, loadPreview]);

  const groups = useMemo(() => preview?.groups ?? [], [preview]);

  const selectedCount = useMemo(() => {
    const keySet = new Set(selectedKeys);
    return groups.reduce((acc, g) => (keySet.has(g.key) ? acc + Number(g.count || 0) : acc), 0);
  }, [groups, selectedKeys]);

  const allSelected = groups.length > 0 && selectedKeys.length === groups.length;

  const toggleAll = () => {
    if (allSelected) setSelectedKeys([]);
    else setSelectedKeys(groups.map((g) => g.key));
  };

  const toggleGroup = (key: string) => {
    setSelectedKeys((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]
    );
  };

  const handleGoToEsiAuth = () => {
    onOpenChange(false);
    openDialog("char-settings");
  };

  const handleApply = async () => {
    if (!targetHangarId) {
      pushToast("请选择目标机库", "当前没有可用的目标机库。", "warning");
      return;
    }
    if (selectedKeys.length === 0) {
      pushToast("请至少选择一个分组", "勾选至少一个空间站或分部后再执行导入。", "warning");
      return;
    }
    setApplying(true);
    setErrorInfo(null);
    try {
      const payload: Record<string, unknown> = {
        scope,
        kind,
        hangar_id: targetHangarId,
        mode,
        group_keys: selectedKeys,
      };
      const resolvedCharId = charId ? Number(charId) : preview?.char_id;
      if (resolvedCharId && Number.isFinite(resolvedCharId)) {
        payload.char_id = resolvedCharId;
      }
      const res = await apiSend<EsiApplyResponse>("POST", "/api/inventory/esi/apply", payload);
      if (res.ok === false) {
        setErrorInfo(classifyEsiError(res.error || res.message || "导入失败"));
        return;
      }
      pushToast(
        kind === "items" ? "ESI 物品同步完成" : "ESI 蓝图同步完成",
        res.message ||
          `已导入 ${res.applied ?? selectedCount} 条${res.skipped ? `，跳过 ${res.skipped} 条` : ""}`,
        "success"
      );
      onApplied();
      onOpenChange(false);
    } catch (err) {
      setErrorInfo(classifyEsiError(String(err)));
    } finally {
      setApplying(false);
    }
  };

  const hangarOptions = useMemo(
    () =>
      hangars.map((h) => ({
        value: String(h.id),
        label: getHangarDisplayLabel(h),
      })),
    [hangars]
  );

  const charOptions = useMemo(
    () => [
      { value: "", label: "自动选择默认授权角色" },
      ...accounts.map((a) => ({
        value: String(a.character_id),
        label: `${a.character_name} (${a.character_id})`,
      })),
    ],
    [accounts]
  );

  const title = kind === "items" ? "从 ESI 同步仓库物品" : "从 ESI 同步蓝图库";

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      subtitle="按空间站/建筑与军团机库分部（CorpSAG1~CorpSAG7）选择要同步的数据"
      width={720}
      height={540}
      footer={
        <div className="flex items-center justify-between gap-2 w-full">
          <span className="text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
            已选 {selectedKeys.length} 个分组 · 共 {selectedCount} 条记录
          </span>
          <div className="flex items-center gap-2">
            <RhineButton onClick={() => onOpenChange(false)} disabled={applying}>
              取消
            </RhineButton>
            <RhineButton
              variant="primary"
              disabled={applying || loading || !targetHangarId || selectedKeys.length === 0 || Boolean(errorInfo)}
              onClick={() => void handleApply()}
            >
              {applying
                ? "导入中…"
                : mode === "full"
                ? "全量覆盖导入"
                : "增量累加导入"}
            </RhineButton>
          </div>
        </div>
      }
    >
      <div className="flex flex-col h-full gap-2.5 min-h-0" style={{ fontSize: "var(--fs-base)" }}>
        {/* 顶层控制条：个人/军团 + 角色 + 目标机库 + 模式 */}
        <div className="shrink-0 grid grid-cols-1 sm:grid-cols-2 gap-2 p-2 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)]">
          <div className="flex items-center gap-2">
            <span className="text-[var(--text-secondary)] whitespace-nowrap w-14 shrink-0">来源</span>
            <div className="inline-flex rounded-[2px] border border-[var(--border)] overflow-hidden">
              <button
                type="button"
                onClick={() => setScope("personal")}
                className={`px-3 h-[28px] transition-colors cursor-pointer ${
                  scope === "personal"
                    ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                    : "bg-[var(--bg-surface-light)] text-[var(--text-primary)] hover:bg-[var(--bg-hover)]"
                }`}
              >
                个人
              </button>
              <button
                type="button"
                onClick={() => setScope("corp")}
                className={`px-3 h-[28px] border-l border-[var(--border)] transition-colors cursor-pointer ${
                  scope === "corp"
                    ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                    : "bg-[var(--bg-surface-light)] text-[var(--text-primary)] hover:bg-[var(--bg-hover)]"
                }`}
              >
                小军团
              </button>
            </div>
            <RhineButton
              size="compact"
              icon="arrows-clockwise"
              disabled={loading || applying}
              onClick={() => void loadPreview(scope, charId)}
            >
              刷新预览
            </RhineButton>
          </div>

          <div className="flex items-center gap-2">
            <span className="text-[var(--text-secondary)] whitespace-nowrap w-14 shrink-0">授权角色</span>
            <RhineSelect
              value={charId}
              onChange={setCharId}
              options={charOptions}
              ariaLabel="选择 ESI 授权角色"
              className="flex-1 min-w-0"
              disabled={loading || applying}
            />
          </div>

          <div className="flex items-center gap-2">
            <span className="text-[var(--text-secondary)] whitespace-nowrap w-14 shrink-0">目标机库</span>
            <RhineSelect
              value={targetHangarId !== null ? String(targetHangarId) : ""}
              onChange={(v) => setTargetHangarId(v ? Number(v) : null)}
              options={hangarOptions}
              placeholder="请先创建机库"
              ariaLabel="选择目标机库"
              className="flex-1 min-w-0"
              disabled={applying}
            />
          </div>

          <div className="flex items-center gap-2">
            <span className="text-[var(--text-secondary)] whitespace-nowrap w-14 shrink-0">导入模式</span>
            <RhineSelect
              value={mode}
              onChange={(v) => setMode(v === "full" ? "full" : "incremental")}
              options={[
                { value: "incremental", label: "增量累加（保留现有记录）" },
                { value: "full", label: "全量覆盖（替换当前机库）" },
              ]}
              ariaLabel="选择导入模式"
              className="flex-1 min-w-0"
              disabled={applying}
            />
          </div>
        </div>

        {/* 错误提示与引导 */}
        {errorInfo && (
          <div className="shrink-0 p-3 rounded-[2px] bg-[var(--accent-red)]/10 border border-[var(--accent-red)]/50 space-y-2">
            <div className="flex items-start justify-between gap-2 flex-wrap">
              <div className="space-y-1 min-w-0 flex-1">
                <div className="flex items-center gap-1.5 font-semibold text-[var(--accent-red)]">
                  <RhineIcon name="warning" size={14} />
                  <span>{errorInfo.title}</span>
                </div>
                <div className="text-[var(--text-primary)] leading-snug break-all" style={{ fontSize: "var(--fs-xs)" }}>
                  {errorInfo.detail}
                </div>
                {scope === "corp" && (
                  <div className="text-[var(--text-secondary)] leading-snug" style={{ fontSize: "var(--fs-xs)" }}>
                    提示：小军团资产/蓝图需同时满足两项条件：① 在 ESI 授权管理中勾选军团 Scope；② 该角色在游戏内拥有 Director 或 Factory Manager 角色。
                  </div>
                )}
              </div>
              <RhineButton
                size="compact"
                variant="primary"
                onClick={handleGoToEsiAuth}
              >
                前往 ESI 授权管理
              </RhineButton>
            </div>
          </div>
        )}

        {/* 分组列表区 */}
        <div className="flex-1 min-h-0 flex flex-col border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-hidden">
          <div className="shrink-0 flex items-center justify-between px-2.5 py-1.5 border-b border-[var(--border)] bg-[var(--bg-surface-light)]">
            <label className="inline-flex items-center gap-2 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={allSelected}
                onChange={toggleAll}
                disabled={groups.length === 0 || loading}
                className="accent-[var(--primary)] cursor-pointer"
              />
              <span className="font-medium text-[var(--text-primary)]">
                全选分组（{groups.length}）
              </span>
            </label>
            {preview?.corp_id && scope === "corp" && (
              <RhineBadge tone="cyan" className="!text-[10px] tabular-nums">
                军团 ID: {preview.corp_id}
              </RhineBadge>
            )}
          </div>

          <div className="flex-1 min-h-0 overflow-auto p-1.5 space-y-1">
            {loading ? (
              <div className="h-full flex items-center justify-center text-[var(--text-secondary)] py-10">
                正在从 ESI 拉取{scope === "corp" ? "小军团" : "个人"}{kind === "items" ? "资产" : "蓝图"}分组…
              </div>
            ) : errorInfo ? (
              <div className="h-full flex flex-col items-center justify-center gap-2 text-[var(--text-secondary)] py-10">
                <span>无法显示分组列表，请先解决上方权限或授权问题。</span>
                <RhineButton size="compact" onClick={handleGoToEsiAuth}>
                  前往 ESI 授权管理
                </RhineButton>
              </div>
            ) : groups.length === 0 ? (
              <div className="h-full flex items-center justify-center text-[var(--text-secondary)] py-10">
                当前{scope === "corp" ? "小军团" : "个人"}暂无可同步的{kind === "items" ? "物品" : "蓝图"}分组。
              </div>
            ) : (
              groups.map((g) => {
                const checked = selectedKeys.includes(g.key);
                return (
                  <label
                    key={g.key}
                    className={`flex items-center justify-between gap-3 px-2.5 py-2 rounded-[2px] border cursor-pointer transition-colors ${
                      checked
                        ? "border-[var(--primary)]/50 bg-[var(--primary)]/8"
                        : "border-[var(--border)]/60 bg-[var(--bg-surface-light)]/40 hover:bg-[var(--bg-hover)]"
                    }`}
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleGroup(g.key)}
                        className="accent-[var(--primary)] cursor-pointer shrink-0"
                      />
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="font-medium text-[var(--text-bright)] truncate">
                            {g.label || g.location_name || g.key}
                          </span>
                          {g.division && (
                            <RhineBadge tone="cyan" className="!text-[10px]">
                              {g.division}
                            </RhineBadge>
                          )}
                        </div>
                        {g.location_name && g.location_name !== g.label && (
                          <div className="text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-xs)" }}>
                            {g.location_name}
                          </div>
                        )}
                      </div>
                    </div>
                    <RhineBadge tone={checked ? "primary" : "neutral"} className="tabular-nums shrink-0">
                      {g.count} 条
                    </RhineBadge>
                  </label>
                );
              })
            )}
          </div>
        </div>
      </div>
    </RhineDialog>
  );
};
