/**
 * 数据同步策略配置弹窗：管理全局自动同步总开关及 7 个数据域的生命周期（TTL）、启用状态与专属参数。
 */

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import i18n from "../../../i18n";
import { apiGet, apiSend } from "../../../lib/api";
import { TRADE_HUBS } from "../../../theme/tokens";
import { useShellStore, type SyncDomain } from "../../../stores/useShellStore";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineBadge, RhineButton, RhineSelect, type RhineSelectOption } from "../../ui/RhineControls";
import { RhineIcon } from "../../ui/RhineIcon";
import { MarketSourcesManagerPanel } from "./MarketSourcesManagerPanel";

export interface SyncDomainConfig {
  enabled: boolean;
  ttl_seconds: number;
  options: Record<string, unknown>;
}

export interface SyncConfig {
  auto_sync_enabled: boolean;
  domains: Record<string, SyncDomainConfig>;
}

interface SyncConfigResponse {
  config: SyncConfig;
  defaults: SyncConfig;
}

interface SyncConfigSaveResponse {
  ok: boolean;
  config: SyncConfig;
  statuses?: SyncDomain[];
}

interface DomainMeta {
  key: string;
  label: string;
  source: string;
  description: string;
}

const DOMAIN_LIST: DomainMeta[] = [
  {
    key: "prices",
    get label() { return i18n.t("dialogs.settings.syncConfig.domains.prices.label"); },
    get source() { return i18n.t("dialogs.settings.syncConfig.domains.prices.source"); },
    get description() { return i18n.t("dialogs.settings.syncConfig.domains.prices.description"); },
  },
  {
    key: "contracts",
    get label() { return i18n.t("dialogs.settings.syncConfig.domains.contracts.label"); },
    get source() { return i18n.t("dialogs.settings.syncConfig.domains.contracts.source"); },
    get description() { return i18n.t("dialogs.settings.syncConfig.domains.contracts.description"); },
  },
  {
    key: "system_kills",
    get label() { return i18n.t("dialogs.settings.syncConfig.domains.system_kills.label"); },
    get source() { return i18n.t("dialogs.settings.syncConfig.domains.system_kills.source"); },
    get description() { return i18n.t("dialogs.settings.syncConfig.domains.system_kills.description"); },
  },
  {
    key: "character_esi",
    get label() { return i18n.t("dialogs.settings.syncConfig.domains.character_esi.label"); },
    get source() { return i18n.t("dialogs.settings.syncConfig.domains.character_esi.source"); },
    get description() { return i18n.t("dialogs.settings.syncConfig.domains.character_esi.description"); },
  },
  {
    key: "industry",
    get label() { return i18n.t("dialogs.settings.syncConfig.domains.industry.label"); },
    get source() { return i18n.t("dialogs.settings.syncConfig.domains.industry.source"); },
    get description() { return i18n.t("dialogs.settings.syncConfig.domains.industry.description"); },
  },
  {
    key: "history",
    get label() { return i18n.t("dialogs.settings.syncConfig.domains.history.label"); },
    get source() { return i18n.t("dialogs.settings.syncConfig.domains.history.source"); },
    get description() { return i18n.t("dialogs.settings.syncConfig.domains.history.description"); },
  },
  {
    key: "lp_store",
    get label() { return i18n.t("dialogs.settings.syncConfig.domains.lp_store.label"); },
    get source() { return i18n.t("dialogs.settings.syncConfig.domains.lp_store.source"); },
    get description() { return i18n.t("dialogs.settings.syncConfig.domains.lp_store.description"); },
  },
];

const TTL_OPTIONS: RhineSelectOption[] = [
  { value: "300", get label() { return i18n.t("dialogs.settings.syncConfig.ttl.300"); } },
  { value: "900", get label() { return i18n.t("dialogs.settings.syncConfig.ttl.900"); } },
  { value: "1800", get label() { return i18n.t("dialogs.settings.syncConfig.ttl.1800"); } },
  { value: "3600", get label() { return i18n.t("dialogs.settings.syncConfig.ttl.3600"); } },
  { value: "7200", get label() { return i18n.t("dialogs.settings.syncConfig.ttl.7200"); } },
  { value: "21600", get label() { return i18n.t("dialogs.settings.syncConfig.ttl.21600"); } },
  { value: "43200", get label() { return i18n.t("dialogs.settings.syncConfig.ttl.43200"); } },
  { value: "86400", get label() { return i18n.t("dialogs.settings.syncConfig.ttl.86400"); } },
  { value: "259200", get label() { return i18n.t("dialogs.settings.syncConfig.ttl.259200"); } },
  { value: "604800", get label() { return i18n.t("dialogs.settings.syncConfig.ttl.604800"); } },
];

const CONTRACT_SOURCE_OPTIONS: RhineSelectOption[] = [
  { value: "everef", get label() { return i18n.t("dialogs.settings.syncConfig.contractSource.everef"); } },
  { value: "esi", get label() { return i18n.t("dialogs.settings.syncConfig.contractSource.esi"); } },
];

const HISTORY_DAYS_OPTIONS: RhineSelectOption[] = [
  { value: "14", get label() { return i18n.t("dialogs.settings.syncConfig.historyDays.14"); } },
  { value: "30", get label() { return i18n.t("dialogs.settings.syncConfig.historyDays.30"); } },
  { value: "60", get label() { return i18n.t("dialogs.settings.syncConfig.historyDays.60"); } },
  { value: "90", get label() { return i18n.t("dialogs.settings.syncConfig.historyDays.90"); } },
];

function buildTtlOptions(currentTtl: number): RhineSelectOption[] {
  const str = String(currentTtl);
  if (TTL_OPTIONS.some((o) => o.value === str)) return TTL_OPTIONS;
  const mins = Math.round(currentTtl / 60);
  const customLabel =
    mins >= 60
      ? i18n.t("dialogs.settings.syncConfig.ttlCustomHours", { hours: (currentTtl / 3600).toFixed(1) })
      : i18n.t("dialogs.settings.syncConfig.ttlCustomMins", { mins });
  return [...TTL_OPTIONS, { value: str, label: customLabel }];
}

function normalizeConfig(raw: SyncConfig | undefined | null): SyncConfig {
  const domains: Record<string, SyncDomainConfig> = {};
  for (const meta of DOMAIN_LIST) {
    const entry = raw?.domains?.[meta.key];
    domains[meta.key] = {
      enabled: typeof entry?.enabled === "boolean" ? entry.enabled : true,
      ttl_seconds: typeof entry?.ttl_seconds === "number" && entry.ttl_seconds > 0 ? entry.ttl_seconds : 3600,
      options: entry?.options && typeof entry.options === "object" ? { ...entry.options } : {},
    };
  }
  return {
    auto_sync_enabled: typeof raw?.auto_sync_enabled === "boolean" ? raw.auto_sync_enabled : true,
    domains,
  };
}

function getPriceRegions(options: Record<string, unknown>): string[] {
  const raw = options.regions;
  if (Array.isArray(raw)) {
    const valid = raw.map((r) => String(r)).filter((r) => TRADE_HUBS.some((h) => h.name === r));
    if (valid.length > 0) return valid;
  }
  return ["Jita"];
}

interface SyncConfigDialogProps {
  onSaved?: () => void;
}

/**
 * 渲染「同步策略配置」模态框。
 * @param props.onSaved 配置保存或恢复默认成功后的回调（用于刷新顶栏状态）。
 */
export const SyncConfigDialog: React.FC<SyncConfigDialogProps> = ({ onSaved }) => {
  const { t } = useTranslation();
  const activeDialog = useShellStore((s) => s.activeDialog);
  const closeDialog = useShellStore((s) => s.closeDialog);
  const pushToast = useShellStore((s) => s.pushToast);
  const setSyncDomains = useShellStore((s) => s.setSyncDomains);
  const syncDomains = useShellStore((s) => s.syncDomains);

  const open = activeDialog === "sync-config";

  const [draft, setDraft] = useState<SyncConfig>(() => normalizeConfig(null));
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [activeTab, setActiveTab] = useState<"sync" | "sources">("sync");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setLoading(true);
    setError("");
    void apiGet<SyncConfigResponse>("/api/system/data-sync/config")
      .then((res) => {
        if (cancelled) return;
        setDraft(normalizeConfig(res?.config ?? res?.defaults));
      })
      .catch((err) => {
        if (cancelled) return;
        setError(t("dialogs.settings.syncConfig.loadFailed", { error: String(err) }));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open]);

  const updateDomain = (key: string, patch: Partial<SyncDomainConfig>) => {
    setDraft((prev) => ({
      ...prev,
      domains: {
        ...prev.domains,
        [key]: {
          ...prev.domains[key],
          ...patch,
        },
      },
    }));
  };

  const updateDomainOption = (key: string, optKey: string, value: unknown) => {
    setDraft((prev) => ({
      ...prev,
      domains: {
        ...prev.domains,
        [key]: {
          ...prev.domains[key],
          options: {
            ...prev.domains[key]?.options,
            [optKey]: value,
          },
        },
      },
    }));
  };

  const togglePriceRegion = (region: string) => {
    const cur = getPriceRegions(draft.domains.prices?.options ?? {});
    if (cur.includes(region)) {
      if (cur.length <= 1) {
        pushToast(
          t("dialogs.settings.syncConfig.toastTitle"),
          t("dialogs.settings.syncConfig.minOneRegion"),
          "warning"
        );
        return;
      }
      updateDomainOption("prices", "regions", cur.filter((r) => r !== region));
    } else {
      updateDomainOption("prices", "regions", [...cur, region]);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    setError("");
    try {
      const res = await apiSend<SyncConfigSaveResponse>("PUT", "/api/system/data-sync/config", draft);
      if (res?.config) {
        setDraft(normalizeConfig(res.config));
      }
      if (Array.isArray(res?.statuses)) {
        setSyncDomains(res.statuses);
      }
      useShellStore.setState({ autoUpdateEnabled: draft.auto_sync_enabled });
      pushToast(
        t("dialogs.settings.syncConfig.toastTitle"),
        t("dialogs.settings.syncConfig.savedMsg"),
        "success"
      );
      onSaved?.();
      closeDialog();
    } catch (err) {
      setError(t("dialogs.settings.syncConfig.saveFailed", { error: String(err) }));
    } finally {
      setSaving(false);
    }
  };

  const handleReset = async () => {
    setResetting(true);
    setError("");
    try {
      const res = await apiSend<SyncConfigSaveResponse>("POST", "/api/system/data-sync/config/reset");
      const nextCfg = normalizeConfig(res?.config);
      setDraft(nextCfg);
      if (Array.isArray(res?.statuses)) {
        setSyncDomains(res.statuses);
      }
      useShellStore.setState({ autoUpdateEnabled: nextCfg.auto_sync_enabled });
      pushToast(
        t("dialogs.settings.syncConfig.toastTitle"),
        t("dialogs.settings.syncConfig.resetMsg"),
        "info"
      );
      onSaved?.();
    } catch (err) {
      setError(t("dialogs.settings.syncConfig.resetFailed", { error: String(err) }));
    } finally {
      setResetting(false);
    }
  };

  const statusMap = new Map<string, SyncDomain>();
  for (const d of syncDomains) {
    statusMap.set(String(d.key ?? d.domain), d);
  }

  return (
    <RhineDialog
      open={open}
      onOpenChange={(nextOpen) => {
        if (!nextOpen) closeDialog();
      }}
      title={t("dialogs.settings.syncConfig.title")}
      subtitle={t("dialogs.settings.syncConfig.subtitle")}
      sizeKey="sync-config-dialog"
      width={720}
      height="min(84vh, 720px)"
      minWidth={560}
      minHeight={420}
      error={error}
      footer={
        <div className="flex items-center justify-between w-full gap-2">
          <RhineButton
            variant="ghost"
            icon="recycle"
            disabled={loading || saving || resetting}
            onClick={() => void handleReset()}
          >
            {resetting ? t("dialogs.settings.syncConfig.resetting") : t("dialogs.settings.syncConfig.resetDefaults")}
          </RhineButton>
          <div className="flex items-center gap-2">
            <RhineButton disabled={saving || resetting} onClick={closeDialog}>
              {t("dialogs.settings.syncConfig.cancel")}
            </RhineButton>
            <RhineButton
              variant="primary"
              disabled={loading || saving || resetting}
              onClick={() => void handleSave()}
            >
              {saving ? t("dialogs.settings.syncConfig.saving") : t("dialogs.settings.syncConfig.save")}
            </RhineButton>
          </div>
        </div>
      }
    >
      <div className="space-y-3">
        <div className="flex items-center gap-1.5 border-b border-[var(--border)] pb-2">
          <RhineButton
            size="compact"
            variant={activeTab === "sync" ? "primary" : "ghost"}
            onClick={() => setActiveTab("sync")}
          >
            {t("dialogs.settings.syncConfig.tabSync")}
          </RhineButton>
          <RhineButton
            size="compact"
            variant={activeTab === "sources" ? "primary" : "ghost"}
            onClick={() => setActiveTab("sources")}
          >
            {t("dialogs.settings.syncConfig.tabSources")}
          </RhineButton>
        </div>

        {activeTab === "sources" ? (
          <MarketSourcesManagerPanel />
        ) : (
        <>
        {/* 顶部：全局自动同步总开关 */}
        <label className="flex items-start gap-3 p-3 rounded-[2px] border border-[var(--primary)]/35 bg-[var(--primary)]/8 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={draft.auto_sync_enabled}
            disabled={loading}
            onChange={(e) => setDraft((prev) => ({ ...prev, auto_sync_enabled: e.target.checked }))}
            className="mt-0.5 accent-[var(--primary)] cursor-pointer"
          />
          <div className="flex-1 min-w-0 space-y-0.5">
            <div className="flex items-center gap-2">
              <span className="font-semibold text-[var(--text-bright)]">{t("dialogs.settings.syncConfig.autoSyncTitle")}</span>
              <RhineBadge tone={draft.auto_sync_enabled ? "green" : "neutral"}>
                {draft.auto_sync_enabled
                  ? t("dialogs.settings.syncConfig.running")
                  : t("dialogs.settings.syncConfig.paused")}
              </RhineBadge>
            </div>
            <p className="text-[12px] text-[var(--text-secondary)] leading-relaxed">
              {t("dialogs.settings.syncConfig.autoSyncDesc")}
            </p>
          </div>
        </label>

        {/* 主体：7 个数据域的配置卡片 */}
        {loading ? (
          <div className="flex items-center justify-center py-12 text-[var(--text-secondary)] gap-2">
            <RhineIcon name="arrows-clockwise" size={14} className="animate-spin" />
            <span>{t("dialogs.settings.syncConfig.loading")}</span>
          </div>
        ) : (
          <div className="space-y-2">
            {DOMAIN_LIST.map((fallbackMeta) => {
              const status = statusMap.get(fallbackMeta.key);
              const label = status?.label || fallbackMeta.label;
              const source = status?.source || fallbackMeta.source;
              const description = status?.description || fallbackMeta.description;
              const cfg = draft.domains[fallbackMeta.key] ?? {
                enabled: true,
                ttl_seconds: 3600,
                options: {},
              };
              const isFresh =
                typeof status?.isFresh === "boolean"
                  ? status.isFresh
                  : typeof status?.stale === "boolean"
                  ? !status.stale
                  : null;
              const ageText = status?.ageText || status?.last_updated || "";

              return (
                <div
                  key={fallbackMeta.key}
                  className={`p-3 rounded-[2px] border transition-colors space-y-2.5 ${
                    cfg.enabled
                      ? "border-[var(--border)] bg-[var(--bg-surface)]/85"
                      : "border-[var(--border)]/60 bg-[var(--bg-surface)]/40 opacity-85"
                  }`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <label className="flex items-start gap-2.5 min-w-0 cursor-pointer select-none">
                      <input
                        type="checkbox"
                        checked={cfg.enabled}
                        onChange={(e) => updateDomain(fallbackMeta.key, { enabled: e.target.checked })}
                        className="mt-1 accent-[var(--primary)] cursor-pointer shrink-0"
                      />
                      <div className="min-w-0 space-y-0.5">
                        <div className="flex items-center flex-wrap gap-1.5">
                          <span className="font-medium text-[var(--text-bright)]">{label}</span>
                          <RhineBadge tone="cyan" className="text-[10px]">
                            {source}
                          </RhineBadge>
                          {isFresh !== null && (
                            <span
                              className={`text-[11px] tabular-nums ${
                                isFresh ? "text-[var(--accent-green)]" : "text-[var(--accent-yellow)]"
                              }`}
                            >
                              {ageText || (isFresh ? t("dialogs.settings.syncConfig.fresh") : t("dialogs.settings.syncConfig.stale"))}
                            </span>
                          )}
                        </div>
                        <p className="text-[11px] text-[var(--text-secondary)]">{description}</p>
                      </div>
                    </label>

                    <div className="flex items-center gap-2 shrink-0">
                      <span className="text-[11px] text-[var(--text-secondary)] whitespace-nowrap">{t("dialogs.settings.syncConfig.ttlLabel")}</span>
                      <RhineSelect
                        size="compact"
                        value={String(cfg.ttl_seconds)}
                        onChange={(val) => updateDomain(fallbackMeta.key, { ttl_seconds: Number(val) || 3600 })}
                        options={buildTtlOptions(cfg.ttl_seconds)}
                        ariaLabel={t("dialogs.settings.syncConfig.ttlAria", { label })}
                        className="w-[104px]"
                      />
                    </div>
                  </div>

                  {/* 专属自定义选项 */}
                  {fallbackMeta.key === "prices" && (
                    <div className="pl-6 pt-1 border-t border-[var(--border)]/50 flex items-center flex-wrap gap-1.5">
                      <span className="text-[11px] text-[var(--text-secondary)] mr-1">{t("dialogs.settings.syncConfig.regionsLabel")}</span>
                      {TRADE_HUBS.map((hub) => {
                        const selected = getPriceRegions(cfg.options).includes(hub.name);
                        return (
                          <button
                            key={hub.name}
                            type="button"
                            onClick={() => togglePriceRegion(hub.name)}
                            className={`px-2 py-0.5 rounded-[2px] text-[11px] border cursor-pointer inline-flex items-center gap-1 transition-colors ${
                              selected
                                ? "border-[var(--primary)] bg-[var(--primary)]/15 text-[var(--text-bright)]"
                                : "border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                            }`}
                          >
                            <span
                              className="w-1.5 h-1.5 rounded-full shrink-0"
                              style={{ backgroundColor: hub.color }}
                            />
                            <span>{hub.name}</span>
                          </button>
                        );
                      })}
                    </div>
                  )}

                  {fallbackMeta.key === "contracts" && (
                    <div className="pl-6 pt-1 border-t border-[var(--border)]/50 flex items-center gap-2">
                      <span className="text-[11px] text-[var(--text-secondary)] shrink-0">{t("dialogs.settings.syncConfig.sourceLabel")}</span>
                      <RhineSelect
                        size="compact"
                        value={String(cfg.options.source ?? "everef")}
                        onChange={(val) => updateDomainOption("contracts", "source", val)}
                        options={CONTRACT_SOURCE_OPTIONS}
                        ariaLabel={t("dialogs.settings.syncConfig.contractSourceAria")}
                        className="w-[230px]"
                      />
                    </div>
                  )}

                  {fallbackMeta.key === "history" && (
                    <div className="pl-6 pt-1 border-t border-[var(--border)]/50 flex items-center gap-2">
                      <span className="text-[11px] text-[var(--text-secondary)] shrink-0">{t("dialogs.settings.syncConfig.historyDaysLabel")}</span>
                      <RhineSelect
                        size="compact"
                        value={String(cfg.options.days ?? 30)}
                        onChange={(val) => updateDomainOption("history", "days", Number(val) || 30)}
                        options={HISTORY_DAYS_OPTIONS}
                        ariaLabel={t("dialogs.settings.syncConfig.historyDaysAria")}
                        className="w-[104px]"
                      />
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
        </>
        )}
      </div>
    </RhineDialog>
  );
};
