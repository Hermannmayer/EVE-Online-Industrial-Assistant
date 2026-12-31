/**
 * 个人 / 小军团 ESI 仓库与蓝图同步导入弹窗：拉取分组预览、多选空间站/分部并按全量或增量模式导入当前机库。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import i18n from "../../../i18n";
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
      title: i18n.t("storage.esiImport.errRoleTitle"),
      detail: rawError || i18n.t("storage.esiImport.errRoleDetail"),
      isScopeMissing: false,
      isRoleMissing: true,
    };
  }
  if (isScopeMissing || httpStatus === 403) {
    return {
      title: httpStatus === 403 ? i18n.t("storage.esiImport.err403Title") : i18n.t("storage.esiImport.errScopeTitle"),
      detail:
        rawError ||
        i18n.t("storage.esiImport.errScopeDetail"),
      isScopeMissing: true,
      isRoleMissing: false,
    };
  }
  return {
    title: i18n.t("storage.esiImport.errPreviewTitle"),
    detail: rawError || i18n.t("storage.esiImport.errPreviewDetail"),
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
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const openDialog = useShellStore((s) => s.openDialog);

  const [scope, setScope] = useState<EsiImportScope>("personal");
  const [mode, setMode] = useState<ImportMode>("full");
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
      pushToast(t("storage.esiImport.noTargetTitle"), t("storage.esiImport.noTargetMsg"), "warning");
      return;
    }
    if (selectedKeys.length === 0) {
      pushToast(t("storage.esiImport.noGroupTitle"), t("storage.esiImport.noGroupMsg"), "warning");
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
        setErrorInfo(classifyEsiError(res.error || res.message || t("storage.esiImport.importFailed")));
        return;
      }
      pushToast(
        kind === "items" ? t("storage.esiImport.doneItems") : t("storage.esiImport.doneBlueprints"),
        res.message ||
          t("storage.esiImport.doneMsg", {
            applied: res.applied ?? selectedCount,
            skipped: res.skipped ? t("storage.esiImport.skippedSuffix", { count: res.skipped }) : "",
          }),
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
      { value: "", label: t("storage.esiImport.autoSelectChar") },
      ...accounts.map((a) => ({
        value: String(a.character_id),
        label: `${a.character_name} (${a.character_id})`,
      })),
    ],
    [accounts, t]
  );

  const title = kind === "items" ? t("storage.esiImport.titleItems") : t("storage.esiImport.titleBlueprints");
  const scopeWord = scope === "corp" ? t("storage.esiImport.scopeCorp") : t("storage.esiImport.scopePersonal");
  const kindWord = kind === "items" ? t("storage.esiImport.kindItems") : t("storage.esiImport.kindBlueprints");
  const kindAssetWord = kind === "items" ? t("storage.esiImport.kindAssets") : t("storage.esiImport.kindBlueprints");

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      subtitle={t("storage.esiImport.subtitle")}
      width={720}
      height={540}
      footer={
        <div className="flex items-center justify-between gap-2 w-full">
          <span className="text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
            {t("storage.esiImport.selectedSummary", { groups: selectedKeys.length, count: selectedCount })}
          </span>
          <div className="flex items-center gap-2">
            <RhineButton onClick={() => onOpenChange(false)} disabled={applying}>
              {t("storage.esiImport.cancel")}
            </RhineButton>
            <RhineButton
              variant="primary"
              disabled={applying || loading || !targetHangarId || selectedKeys.length === 0 || Boolean(errorInfo)}
              onClick={() => void handleApply()}
            >
              {applying
                ? t("storage.esiImport.importing")
                : mode === "full"
                ? t("storage.esiImport.modeFullBtn")
                : t("storage.esiImport.modeIncBtn")}
            </RhineButton>
          </div>
        </div>
      }
    >
      <div className="flex flex-col h-full gap-2.5 min-h-0" style={{ fontSize: "var(--fs-base)" }}>
        {/* 顶层控制条：个人/军团 + 角色 + 目标机库 + 模式 */}
        <div className="shrink-0 grid grid-cols-1 sm:grid-cols-2 gap-2 p-2 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)]">
          <div className="flex items-center gap-2">
            <span className="text-[var(--text-secondary)] whitespace-nowrap w-14 shrink-0">{t("storage.esiImport.source")}</span>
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
                {t("storage.esiImport.scopePersonal")}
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
                {t("storage.esiImport.scopeCorp")}
              </button>
            </div>
            <RhineButton
              size="compact"
              icon="arrows-clockwise"
              disabled={loading || applying}
              onClick={() => void loadPreview(scope, charId)}
            >
              {t("storage.esiImport.refreshPreview")}
            </RhineButton>
          </div>

          <div className="flex items-center gap-2">
            <span className="text-[var(--text-secondary)] whitespace-nowrap w-14 shrink-0">{t("storage.esiImport.authChar")}</span>
            <RhineSelect
              value={charId}
              onChange={setCharId}
              options={charOptions}
              ariaLabel={t("storage.esiImport.authCharAria")}
              className="flex-1 min-w-0"
              disabled={loading || applying}
            />
          </div>

          <div className="flex items-center gap-2">
            <span className="text-[var(--text-secondary)] whitespace-nowrap w-14 shrink-0">{t("storage.esiImport.targetHangar")}</span>
            <RhineSelect
              value={targetHangarId !== null ? String(targetHangarId) : ""}
              onChange={(v) => setTargetHangarId(v ? Number(v) : null)}
              options={hangarOptions}
              placeholder={t("storage.esiImport.createHangarFirst")}
              ariaLabel={t("storage.esiImport.targetHangarAria")}
              className="flex-1 min-w-0"
              disabled={applying}
            />
          </div>

          <div className="flex items-center gap-2">
            <span className="text-[var(--text-secondary)] whitespace-nowrap w-14 shrink-0">{t("storage.esiImport.importMode")}</span>
            <RhineSelect
              value={mode}
              onChange={(v) => setMode(v === "full" ? "full" : "incremental")}
              options={[
                { value: "incremental", label: t("storage.esiImport.modeIncOpt") },
                { value: "full", label: t("storage.esiImport.modeFullOpt") },
              ]}
              ariaLabel={t("storage.esiImport.importModeAria")}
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
                    {t("storage.esiImport.corpHint")}
                  </div>
                )}
              </div>
              <RhineButton
                size="compact"
                variant="primary"
                onClick={handleGoToEsiAuth}
              >
                {t("storage.esiImport.goToEsiAuth")}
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
                {t("storage.esiImport.selectAllGroups", { count: groups.length })}
              </span>
            </label>
            {preview?.corp_id && scope === "corp" && (
              <RhineBadge tone="cyan" className="!text-[10px] tabular-nums">
                {t("storage.esiImport.corpIdBadge", { id: preview.corp_id })}
              </RhineBadge>
            )}
          </div>

          <div className="flex-1 min-h-0 overflow-auto p-1.5 space-y-1">
            {loading ? (
              <div className="h-full flex items-center justify-center text-[var(--text-secondary)] py-10">
                {t("storage.esiImport.loadingGroups", { scope: scopeWord, kind: kindAssetWord })}
              </div>
            ) : errorInfo ? (
              <div className="h-full flex flex-col items-center justify-center gap-2 text-[var(--text-secondary)] py-10">
                <span>{t("storage.esiImport.errorEmptyGroups")}</span>
                <RhineButton size="compact" onClick={handleGoToEsiAuth}>
                  {t("storage.esiImport.goToEsiAuth")}
                </RhineButton>
              </div>
            ) : groups.length === 0 ? (
              <div className="h-full flex items-center justify-center text-[var(--text-secondary)] py-10">
                {t("storage.esiImport.noGroups", { scope: scopeWord, kind: kindWord })}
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
                      {t("storage.esiImport.rowCount", { count: g.count })}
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
