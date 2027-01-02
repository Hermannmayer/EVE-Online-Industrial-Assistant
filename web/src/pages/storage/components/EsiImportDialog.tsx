/**
 * 个人 / 军团 ESI 仓库与蓝图同步导入弹窗：按「星系 → 空间站/建筑 → 分部」三级树预览、搜索筛选、代表物品展开与同步即绑定。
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
import { buildEsiLocationTree, type EsiPreviewGroup } from "./esiImportTree";

export type { EsiPreviewGroup };
export type EsiImportScope = "personal" | "corp";
export type EsiImportKind = "items" | "blueprints";

interface EsiPreviewResponse {
  ok: boolean;
  scope: EsiImportScope;
  kind: EsiImportKind;
  char_id?: number | null;
  corp_id?: number | null;
  corp_name?: string;
  groups?: EsiPreviewGroup[];
  error?: string;
  message?: string;
}

interface EsiApplyResponse {
  ok: boolean;
  applied?: number;
  skipped?: number;
  bound?: boolean;
  binding_warning?: string;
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
      detail: rawError || i18n.t("storage.esiImport.errScopeDetail"),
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

/** 渲染个人/军团 ESI 资产与蓝图同步导入弹窗（三级星系→建筑→分部树）。 */
export const EsiImportDialog: React.FC<EsiImportDialogProps> = ({
  open,
  onOpenChange,
  kind: initialKind,
  hangars,
  defaultHangarId,
  onApplied,
}) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const openDialog = useShellStore((s) => s.openDialog);

  const [scope, setScope] = useState<EsiImportScope>("personal");
  const [kind, setKind] = useState<EsiImportKind>(initialKind);
  const [mode, setMode] = useState<ImportMode>("full");
  const [targetHangarId, setTargetHangarId] = useState<number | null>(defaultHangarId);
  const [charId, setCharId] = useState<string>("");
  const [accounts, setAccounts] = useState<EsiCharacterOption[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [onlySameSystem, setOnlySameSystem] = useState(false);
  const [saveBinding, setSaveBinding] = useState(true);

  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState(false);
  const [preview, setPreview] = useState<EsiPreviewResponse | null>(null);
  const [errorInfo, setErrorInfo] = useState<ReturnType<typeof classifyEsiError> | null>(null);
  const [selectedKeys, setSelectedKeys] = useState<string[]>([]);
  const [collapsedSystems, setCollapsedSystems] = useState<Set<string>>(() => new Set());
  const [collapsedLocations, setCollapsedLocations] = useState<Set<string>>(() => new Set());
  const [expandedItemKeys, setExpandedItemKeys] = useState<Set<string>>(() => new Set());
  const previewReqRef = useRef(0);
  const defaultHangarIdRef = useRef(defaultHangarId);
  defaultHangarIdRef.current = defaultHangarId;
  const hangarsRef = useRef(hangars);
  hangarsRef.current = hangars;

  useEffect(() => {
    setKind(initialKind);
  }, [initialKind, open]);

  useEffect(() => {
    if (!open) {
      previewReqRef.current += 1;
      return;
    }
    setTargetHangarId(defaultHangarIdRef.current ?? hangarsRef.current[0]?.id ?? null);
    setErrorInfo(null);
    setPreview(null);
    setSelectedKeys([]);
    setSearchQuery("");
    setOnlySameSystem(false);
    setExpandedItemKeys(new Set());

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
    async (nextScope: EsiImportScope, nextKind: EsiImportKind, nextCharId: string) => {
      const reqId = ++previewReqRef.current;
      setLoading(true);
      setErrorInfo(null);
      setPreview(null);
      setSelectedKeys([]);
      setExpandedItemKeys(new Set());
      try {
        const params = new URLSearchParams({
          scope: nextScope,
          kind: nextKind,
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
        setCollapsedSystems(new Set());
        setCollapsedLocations(new Set());
      } catch (err) {
        if (reqId !== previewReqRef.current) return;
        setErrorInfo(classifyEsiError(String(err)));
      } finally {
        if (reqId === previewReqRef.current) setLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    if (!open) return;
    void loadPreview(scope, kind, charId);
  }, [open, scope, kind, charId, loadPreview]);

  const targetHangar = useMemo(
    () => hangars.find((h) => h.id === targetHangarId) ?? null,
    [hangars, targetHangarId]
  );
  const targetSystemId = targetHangar?.solar_system_id ?? null;

  const groups = useMemo(() => preview?.groups ?? [], [preview]);

  const tree = useMemo(
    () =>
      buildEsiLocationTree(groups, {
        targetSystemId,
        searchQuery,
        onlySameSystem,
        unknownSystemLabel: t("storage.esiImport.unknownSystem"),
        unknownLocationLabel: t("storage.esiImport.unknownLocation"),
      }),
    [groups, targetSystemId, searchQuery, onlySameSystem, t]
  );

  const visibleKeys = useMemo(() => tree.flatMap((s) => s.groupKeys), [tree]);

  const visibleSelectedKeys = useMemo(() => {
    const visibleSet = new Set(visibleKeys);
    return selectedKeys.filter((k) => visibleSet.has(k));
  }, [selectedKeys, visibleKeys]);

  const selectedCount = useMemo(() => {
    const keySet = new Set(visibleSelectedKeys);
    return groups.reduce((acc, g) => (keySet.has(g.key) ? acc + Number(g.count || 0) : acc), 0);
  }, [groups, visibleSelectedKeys]);

  const allVisibleSelected =
    visibleKeys.length > 0 && visibleKeys.every((k) => selectedKeys.includes(k));

  const toggleKeysBatch = (keys: string[], checked: boolean) => {
    setSelectedKeys((prev) => {
      const next = new Set(prev);
      for (const k of keys) {
        if (checked) next.add(k);
        else next.delete(k);
      }
      return Array.from(next);
    });
  };

  const toggleAllVisible = () => {
    toggleKeysBatch(visibleKeys, !allVisibleSelected);
  };

  const toggleGroup = (key: string) => {
    setSelectedKeys((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]
    );
  };

  const toggleSetMember = (setter: React.Dispatch<React.SetStateAction<Set<string>>>, key: string) => {
    setter((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  const expandAll = () => {
    setCollapsedSystems(new Set());
    setCollapsedLocations(new Set());
  };

  const collapseAll = () => {
    setCollapsedSystems(new Set(tree.map((s) => s.systemKey)));
    setCollapsedLocations(new Set(tree.flatMap((s) => s.locations.map((l) => l.locationKey))));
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
    if (visibleSelectedKeys.length === 0) {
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
        group_keys: visibleSelectedKeys,
        save_binding: visibleSelectedKeys.length === 1 ? saveBinding : false,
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
      const extraWarn = res.binding_warning ? ` (${res.binding_warning})` : "";
      pushToast(
        kind === "items" ? t("storage.esiImport.doneItems") : t("storage.esiImport.doneBlueprints"),
        (res.message ||
          t("storage.esiImport.doneMsg", {
            applied: res.applied ?? selectedCount,
            skipped: res.skipped ? t("storage.esiImport.skippedSuffix", { count: res.skipped }) : "",
          })) + extraWarn,
        res.binding_warning ? "warning" : "success"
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
    () => hangars.map((h) => ({ value: String(h.id), label: getHangarDisplayLabel(h) })),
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
  const hasSameSystemMatch = useMemo(
    () => Boolean(targetSystemId && groups.some((g) => Number(g.solar_system_id || 0) === targetSystemId)),
    [groups, targetSystemId]
  );

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      subtitle={t("storage.esiImport.subtitle")}
      width={780}
      height={600}
      footer={
        <div className="flex items-center justify-between gap-2 w-full flex-wrap">
          <div className="flex items-center gap-3 flex-wrap">
            <span className="text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
              {t("storage.esiImport.selectedSummary", { groups: visibleSelectedKeys.length, count: selectedCount })}
            </span>
            {visibleSelectedKeys.length === 1 && (
              <label className="inline-flex items-center gap-1.5 text-[11px] text-[var(--text-primary)] cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={saveBinding}
                  onChange={(e) => setSaveBinding(e.target.checked)}
                  className="accent-[var(--primary)] cursor-pointer"
                />
                <span>{t("storage.esiImport.saveBindingLabel")}</span>
              </label>
            )}
          </div>
          <div className="flex items-center gap-2">
            <RhineButton onClick={() => onOpenChange(false)} disabled={applying}>
              {t("storage.esiImport.cancel")}
            </RhineButton>
            <RhineButton
              variant="primary"
              disabled={applying || loading || !targetHangarId || visibleSelectedKeys.length === 0 || Boolean(errorInfo)}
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
      <div className="flex flex-col h-full gap-2 min-h-0" style={{ fontSize: "var(--fs-base)" }}>
        <div className="shrink-0 grid grid-cols-1 sm:grid-cols-2 gap-2 p-2 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)]">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-[var(--text-secondary)] whitespace-nowrap w-12 shrink-0">{t("storage.esiImport.source")}</span>
            <div className="inline-flex rounded-[2px] border border-[var(--border)] overflow-hidden">
              <button
                type="button"
                onClick={() => setScope("personal")}
                className={`px-2.5 h-[26px] text-[11px] transition-colors cursor-pointer ${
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
                className={`px-2.5 h-[26px] text-[11px] border-l border-[var(--border)] transition-colors cursor-pointer ${
                  scope === "corp"
                    ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                    : "bg-[var(--bg-surface-light)] text-[var(--text-primary)] hover:bg-[var(--bg-hover)]"
                }`}
              >
                {t("storage.esiImport.scopeCorp")}
              </button>
            </div>
            <div className="inline-flex rounded-[2px] border border-[var(--border)] overflow-hidden">
              <button
                type="button"
                onClick={() => setKind("items")}
                className={`px-2.5 h-[26px] text-[11px] transition-colors cursor-pointer ${
                  kind === "items"
                    ? "bg-[var(--bg-surface-light)] text-[var(--text-bright)] font-semibold"
                    : "bg-transparent text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]"
                }`}
              >
                {t("storage.esiImport.kindItems")}
              </button>
              <button
                type="button"
                onClick={() => setKind("blueprints")}
                className={`px-2.5 h-[26px] text-[11px] border-l border-[var(--border)] transition-colors cursor-pointer ${
                  kind === "blueprints"
                    ? "bg-[var(--bg-surface-light)] text-[var(--text-bright)] font-semibold"
                    : "bg-transparent text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]"
                }`}
              >
                {t("storage.esiImport.kindBlueprints")}
              </button>
            </div>
            <RhineButton
              size="compact"
              icon="arrows-clockwise"
              disabled={loading || applying}
              onClick={() => void loadPreview(scope, kind, charId)}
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
            <span className="text-[var(--text-secondary)] whitespace-nowrap w-12 shrink-0">{t("storage.esiImport.targetHangar")}</span>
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
              <RhineButton size="compact" variant="primary" onClick={handleGoToEsiAuth}>
                {t("storage.esiImport.goToEsiAuth")}
              </RhineButton>
            </div>
          </div>
        )}

        <div className="flex-1 min-h-0 flex flex-col border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-hidden">
          <div className="shrink-0 flex items-center justify-between gap-2 flex-wrap px-2.5 py-1.5 border-b border-[var(--border)] bg-[var(--bg-surface-light)]">
            <div className="flex items-center gap-2.5 flex-wrap">
              <label className="inline-flex items-center gap-1.5 cursor-pointer select-none text-[11px]">
                <input
                  type="checkbox"
                  checked={allVisibleSelected}
                  onChange={toggleAllVisible}
                  disabled={visibleKeys.length === 0 || loading}
                  className="accent-[var(--primary)] cursor-pointer"
                />
                <span className="font-medium text-[var(--text-primary)]">
                  {t("storage.esiImport.selectAllGroups", { count: visibleKeys.length })}
                </span>
              </label>
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder={t("storage.esiImport.searchPlaceholder")}
                className="h-[24px] w-[200px] px-2 text-[11px] rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
              />
              {hasSameSystemMatch && (
                <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)] cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={onlySameSystem}
                    onChange={(e) => setOnlySameSystem(e.target.checked)}
                    className="accent-[var(--primary)] cursor-pointer"
                  />
                  <span>{t("storage.esiImport.onlySameSystem")}</span>
                </label>
              )}
            </div>
            <div className="flex items-center gap-1.5">
              {tree.length > 0 && (
                <>
                  <RhineButton size="compact" variant="ghost" onClick={expandAll}>
                    {t("storage.esiImport.expandAll")}
                  </RhineButton>
                  <RhineButton size="compact" variant="ghost" onClick={collapseAll}>
                    {t("storage.esiImport.collapseAll")}
                  </RhineButton>
                </>
              )}
              {preview?.corp_id && scope === "corp" && (
                <RhineBadge tone="cyan" className="!text-[10px] tabular-nums">
                  {preview.corp_name
                    ? t("storage.esiImport.corpNameBadge", { name: preview.corp_name, id: preview.corp_id })
                    : t("storage.esiImport.corpIdBadge", { id: preview.corp_id })}
                </RhineBadge>
              )}
            </div>
          </div>

          <div className="flex-1 min-h-0 overflow-auto p-1.5 space-y-1.5">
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
            ) : tree.length === 0 ? (
              <div className="h-full flex items-center justify-center text-[var(--text-secondary)] py-10">
                {t("storage.esiImport.noMatchedGroups")}
              </div>
            ) : (
              tree.map((sys) => {
                const sysCollapsed = collapsedSystems.has(sys.systemKey);
                const sysAllChecked = sys.groupKeys.every((k) => selectedKeys.includes(k));
                return (
                  <div
                    key={sys.systemKey}
                    className={`rounded-[2px] border overflow-hidden ${
                      sys.isTargetSystem ? "border-[var(--accent-green)]/50" : "border-[var(--border)]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 px-2 py-1.5 bg-[var(--bg-surface-light)]">
                      <div className="flex items-center gap-1.5 min-w-0">
                        <button
                          type="button"
                          onClick={() => toggleSetMember(setCollapsedSystems, sys.systemKey)}
                          className="w-4 h-4 flex items-center justify-center text-[10px] text-[var(--text-secondary)] cursor-pointer hover:text-[var(--text-primary)]"
                        >
                          {sysCollapsed ? "▶" : "▼"}
                        </button>
                        <input
                          type="checkbox"
                          checked={sysAllChecked}
                          onChange={() => toggleKeysBatch(sys.groupKeys, !sysAllChecked)}
                          className="accent-[var(--primary)] cursor-pointer shrink-0"
                        />
                        <span className="font-semibold text-[var(--text-bright)] truncate">{sys.systemName}</span>
                        {sys.isTargetSystem && (
                          <RhineBadge tone="green" className="!text-[10px]">
                            {t("storage.esiImport.sameSystemBadge")}
                          </RhineBadge>
                        )}
                      </div>
                      <span className="text-[10px] text-[var(--text-secondary)] tabular-nums shrink-0">
                        {t("storage.esiImport.locationMeta", { locs: sys.locationCount, count: sys.totalCount })}
                      </span>
                    </div>

                    {!sysCollapsed && (
                      <div className="p-1 space-y-1 bg-[var(--bg-surface)]">
                        {sys.locations.map((loc) => {
                          const locCollapsed = collapsedLocations.has(loc.locationKey);
                          const locKeys = loc.groups.map((g) => g.key);
                          const locAllChecked = locKeys.every((k) => selectedKeys.includes(k));
                          return (
                            <div
                              key={loc.locationKey}
                              className="ml-3 rounded-[2px] border border-[var(--border)]/60 overflow-hidden"
                            >
                              <div className="flex items-center justify-between gap-2 px-2 py-1 bg-[var(--bg-muted)]/30">
                                <div className="flex items-center gap-1.5 min-w-0">
                                  <button
                                    type="button"
                                    onClick={() => toggleSetMember(setCollapsedLocations, loc.locationKey)}
                                    className="w-4 h-4 flex items-center justify-center text-[10px] text-[var(--text-secondary)] cursor-pointer hover:text-[var(--text-primary)]"
                                  >
                                    {locCollapsed ? "▶" : "▼"}
                                  </button>
                                  <input
                                    type="checkbox"
                                    checked={locAllChecked}
                                    onChange={() => toggleKeysBatch(locKeys, !locAllChecked)}
                                    className="accent-[var(--primary)] cursor-pointer shrink-0"
                                  />
                                  <span className="font-medium text-[var(--text-primary)] text-[12px] truncate">
                                    {loc.locationName}
                                  </span>
                                  {loc.locationKind !== "other" && (
                                    <RhineBadge
                                      tone={loc.locationKind === "structure" ? "purple" : "neutral"}
                                      className="!text-[10px] shrink-0"
                                    >
                                      {loc.locationKind === "structure"
                                        ? t("storage.esiImport.kindStructure")
                                        : t("storage.esiImport.kindStation")}
                                    </RhineBadge>
                                  )}
                                </div>
                                <span className="text-[10px] text-[var(--text-secondary)] tabular-nums shrink-0">
                                  {t("storage.esiImport.rowCount", { count: loc.totalCount })}
                                </span>
                              </div>

                              {!locCollapsed && (
                                <div className="divide-y divide-[var(--border)]/40">
                                  {loc.groups.map((g) => {
                                    const checked = selectedKeys.includes(g.key);
                                    const expanded = expandedItemKeys.has(g.key);
                                    const topItems = g.top_items ?? [];
                                    return (
                                      <div key={g.key} className={checked ? "bg-[var(--primary)]/5" : ""}>
                                        <div className="flex items-center justify-between gap-2 pl-7 pr-2 py-1 hover:bg-[var(--bg-hover)]/60">
                                          <label className="flex items-center gap-2 min-w-0 flex-1 cursor-pointer">
                                            <input
                                              type="checkbox"
                                              checked={checked}
                                              onChange={() => toggleGroup(g.key)}
                                              className="accent-[var(--primary)] cursor-pointer shrink-0"
                                            />
                                            <span className="text-[11px] text-[var(--text-bright)] truncate">
                                              {g.division || g.location_flag || g.label}
                                            </span>
                                          </label>
                                          <div className="flex items-center gap-1.5 shrink-0">
                                            {topItems.length > 0 && (
                                              <button
                                                type="button"
                                                onClick={() => toggleSetMember(setExpandedItemKeys, g.key)}
                                                className="text-[10px] text-[var(--primary)] hover:underline cursor-pointer"
                                              >
                                                {expanded
                                                  ? t("storage.esiImport.hideItems")
                                                  : t("storage.esiImport.previewItems")}
                                              </button>
                                            )}
                                            <RhineBadge tone={checked ? "primary" : "neutral"} className="!text-[10px] tabular-nums">
                                              {t("storage.esiImport.rowCount", { count: g.count })}
                                            </RhineBadge>
                                          </div>
                                        </div>
                                        {expanded && topItems.length > 0 && (
                                          <div className="pl-12 pr-3 pb-1.5 flex flex-wrap gap-1">
                                            {topItems.map((it) => (
                                              <span
                                                key={it.type_id}
                                                className="px-1.5 py-0.5 rounded-[2px] text-[10px] bg-[var(--bg-surface-light)] border border-[var(--border)]/60 text-[var(--text-secondary)] tabular-nums"
                                              >
                                                {it.name} ×{it.quantity}
                                              </span>
                                            ))}
                                          </div>
                                        )}
                                      </div>
                                    );
                                  })}
                                </div>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </div>
      </div>
    </RhineDialog>
  );
};
