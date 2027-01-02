/**
 * 从 ESI 一键发现并批量创建机库 / 将老手工机库无损迁移绑定到真实分部弹窗。
 */

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";
import { RhineBadge, RhineButton, RhineSelect } from "../../ui/RhineControls";
import { RhineDialog } from "../../ui/RhineDialog";
import {
  buildEsiLocationTree,
  type EsiPreviewGroup,
} from "../../../pages/storage/components/esiImportTree";
import type { HangarRow } from "./hangarSchema";
import type { EsiCharOption } from "./useHangarSettings";

interface EsiDiscoverHangarsDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  hangars: HangarRow[];
  esiChars: EsiCharOption[];
  onProvisioned: () => Promise<void> | void;
}

interface PreviewResp {
  ok: boolean;
  char_id?: number | null;
  corp_id?: number | null;
  corp_name?: string;
  groups?: EsiPreviewGroup[];
  error?: string;
}

export const EsiDiscoverHangarsDialog: React.FC<EsiDiscoverHangarsDialogProps> = ({
  open,
  onOpenChange,
  hangars,
  esiChars,
  onProvisioned,
}) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);

  const [scope, setScope] = useState<"personal" | "corp">("corp");
  const [charId, setCharId] = useState("");
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [preview, setPreview] = useState<PreviewResp | null>(null);
  const [selectedKeys, setSelectedKeys] = useState<string[]>([]);
  const [migrateMap, setMigrateMap] = useState<Record<string, string>>({});

  useEffect(() => {
    if (!open) return;
    setError("");
    setSelectedKeys([]);
    setMigrateMap({});
    if (!charId && esiChars.length > 0) {
      setCharId(String(esiChars[0].character_id));
    }
  }, [open, charId, esiChars]);

  const loadPreview = useCallback(
    async (nextScope: "personal" | "corp", nextCharId: string, signal?: { cancelled: boolean }) => {
      setLoading(true);
      setError("");
      setPreview(null);
      setSelectedKeys([]);
      try {
        const qs = new URLSearchParams({ scope: nextScope, kind: "items" });
        if (nextCharId) qs.set("char_id", nextCharId);
        const res = await apiGet<PreviewResp>(`/api/inventory/esi/preview?${qs.toString()}`);
        if (signal?.cancelled) return;
        if (!res.ok) {
          setError(res.error || t("dialogs.config.hangarSettings.discoverLoadFailed"));
          return;
        }
        setPreview(res);
      } catch (err) {
        if (!signal?.cancelled) setError(String(err));
      } finally {
        if (!signal?.cancelled) setLoading(false);
      }
    },
    [t]
  );

  useEffect(() => {
    if (!open) return;
    const signal = { cancelled: false };
    void loadPreview(scope, charId, signal);
    return () => {
      signal.cancelled = true;
    };
  }, [open, scope, charId, loadPreview]);

  const groups = useMemo(() => preview?.groups ?? [], [preview]);
  const tree = useMemo(
    () =>
      buildEsiLocationTree(groups, {
        unknownSystemLabel: t("storage.esiImport.unknownSystem"),
        unknownLocationLabel: t("storage.esiImport.unknownLocation"),
      }),
    [groups, t]
  );

  const manualHangars = useMemo(
    () =>
      hangars.filter((h) => {
        const b = h.esi_binding;
        if (!b) return true;
        if (typeof b === "string") {
          try {
            return (JSON.parse(b) as { mode?: string }).mode !== "personal" && (JSON.parse(b) as { mode?: string }).mode !== "corp";
          } catch {
            return true;
          }
        }
        return b.mode === "manual";
      }),
    [hangars]
  );

  const migrateOptions = useMemo(
    () => [
      { value: "", label: t("dialogs.config.hangarSettings.discoverCreateNew") },
      ...manualHangars.map((h) => ({
        value: String(h.id),
        label: t("dialogs.config.hangarSettings.discoverMigrateTo", { name: h.name }),
      })),
    ],
    [manualHangars, t]
  );

  const toggleKey = (key: string) => {
    setSelectedKeys((prev) => (prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]));
  };

  const handleSubmit = async () => {
    if (selectedKeys.length === 0) return;
    setSubmitting(true);
    setError("");
    try {
      const chosen = groups.filter((g) => selectedKeys.includes(g.key));
      const payload = {
        scope,
        char_id: charId ? Number(charId) : preview?.char_id ?? undefined,
        corp_id: scope === "corp" ? preview?.corp_id ?? undefined : undefined,
        items: chosen.map((g) => {
          const locShort = (g.location_name || "").split(" - ").slice(-1)[0] || g.location_name || "";
          const divShort = (g.division || g.location_flag || "").replace(/^CorpSAG\d+\s*·\s*/, "");
          const migrateId = migrateMap[g.key] ? Number(migrateMap[g.key]) : undefined;
          return {
            location_id: g.location_id,
            location_name: g.location_name,
            solar_system_id: g.solar_system_id || undefined,
            location_flag: g.location_flag,
            division_label: g.division,
            hangar_name: scope === "corp" ? `${locShort} · ${divShort}` : locShort || g.label,
            ...(migrateId ? { migrate_hangar_id: migrateId } : {}),
          };
        }),
      };
      const res = await apiSend<{
        ok: boolean;
        created?: unknown[];
        migrated?: unknown[];
        skipped?: unknown[];
        errors?: string[];
      }>("POST", "/api/system/hangars/provision-from-esi", payload);

      const resErrors = Array.isArray(res.errors) ? res.errors.filter(Boolean) : [];
      pushToast(
        t("dialogs.config.hangarSettings.discoverDoneTitle"),
        t("dialogs.config.hangarSettings.discoverDoneBody", {
          created: res.created?.length ?? 0,
          migrated: res.migrated?.length ?? 0,
          skipped: res.skipped?.length ?? 0,
        }),
        resErrors.length > 0 ? "warning" : "success"
      );
      await onProvisioned();
      if (resErrors.length > 0) {
        setError(resErrors.join("\n"));
        return;
      }
      onOpenChange(false);
    } catch (err) {
      setError(String(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("dialogs.config.hangarSettings.discoverTitle")}
      subtitle={t("dialogs.config.hangarSettings.discoverSubtitle")}
      width={720}
      height={540}
      error={error}
      footer={
        <div className="flex items-center justify-between w-full gap-2">
          <span className="text-[11px] text-[var(--text-secondary)] tabular-nums">
            {t("dialogs.config.hangarSettings.discoverSelectedCount", { count: selectedKeys.length })}
          </span>
          <div className="flex items-center gap-2">
            <RhineButton onClick={() => onOpenChange(false)} disabled={submitting}>
              {t("dialogs.config.hangarSettings.cancel")}
            </RhineButton>
            <RhineButton
              variant="primary"
              disabled={submitting || loading || selectedKeys.length === 0}
              onClick={() => void handleSubmit()}
            >
              {submitting
                ? t("dialogs.config.hangarSettings.saving")
                : t("dialogs.config.hangarSettings.discoverApplyBtn")}
            </RhineButton>
          </div>
        </div>
      }
    >
      <div className="flex flex-col h-full gap-2 min-h-0 text-[12px]">
        <div className="shrink-0 flex items-center gap-2 flex-wrap p-2 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)]">
          <div className="inline-flex rounded-[2px] border border-[var(--border)] overflow-hidden">
            <button
              type="button"
              onClick={() => setScope("personal")}
              className={`px-2.5 h-[26px] text-[11px] cursor-pointer ${
                scope === "personal"
                  ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                  : "bg-[var(--bg-surface-light)] text-[var(--text-primary)]"
              }`}
            >
              {t("storage.esiImport.scopePersonal")}
            </button>
            <button
              type="button"
              onClick={() => setScope("corp")}
              className={`px-2.5 h-[26px] text-[11px] border-l border-[var(--border)] cursor-pointer ${
                scope === "corp"
                  ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                  : "bg-[var(--bg-surface-light)] text-[var(--text-primary)]"
              }`}
            >
              {t("storage.esiImport.scopeCorp")}
            </button>
          </div>
          <RhineSelect
            size="compact"
            value={charId}
            onChange={setCharId}
            options={[
              { value: "", label: t("storage.esiImport.autoSelectChar") },
              ...esiChars.map((c) => ({ value: String(c.character_id), label: c.character_name })),
            ]}
            className="min-w-[200px]"
          />
          <RhineButton size="compact" disabled={loading} onClick={() => void loadPreview(scope, charId)}>
            {t("storage.esiImport.refreshPreview")}
          </RhineButton>
        </div>

        <div className="flex-1 min-h-0 overflow-auto p-1.5 space-y-1.5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)]">
          {loading ? (
            <div className="py-10 text-center text-[var(--text-secondary)]">{t("esiReconcile.loading")}</div>
          ) : tree.length === 0 ? (
            <div className="py-10 text-center text-[var(--text-secondary)]">
              {t("dialogs.config.hangarSettings.discoverEmpty")}
            </div>
          ) : (
            tree.map((sys) => (
              <div key={sys.systemKey} className="rounded-[2px] border border-[var(--border)] overflow-hidden">
                <div className="px-2 py-1 bg-[var(--bg-surface-light)] font-semibold text-[11px] text-[var(--text-bright)]">
                  {sys.systemName}
                </div>
                <div className="p-1 space-y-1">
                  {sys.locations.map((loc) => (
                    <div key={loc.locationKey} className="ml-2 rounded-[2px] border border-[var(--border)]/60">
                      <div className="px-2 py-1 bg-[var(--bg-muted)]/30 text-[11px] font-medium flex items-center justify-between gap-2">
                        <span className="truncate">{loc.locationName}</span>
                        <RhineBadge tone={loc.locationKind === "structure" ? "purple" : "neutral"} className="!text-[10px]">
                          {loc.locationKind === "structure"
                            ? t("storage.esiImport.kindStructure")
                            : t("storage.esiImport.kindStation")}
                        </RhineBadge>
                      </div>
                      <div className="divide-y divide-[var(--border)]/40">
                        {loc.groups.map((g) => {
                          const checked = selectedKeys.includes(g.key);
                          const usedByOthers = new Set(
                            selectedKeys
                              .filter((k) => k !== g.key)
                              .map((k) => migrateMap[k])
                              .filter((v): v is string => Boolean(v))
                          );
                          const rowMigrateOptions = migrateOptions.map((opt) => ({
                            ...opt,
                            disabled: opt.value !== "" && usedByOthers.has(opt.value),
                          }));
                          return (
                            <div key={g.key} className="flex items-center justify-between gap-2 px-2 py-1 text-[11px]">
                              <label className="flex items-center gap-2 min-w-0 flex-1 cursor-pointer">
                                <input
                                  type="checkbox"
                                  checked={checked}
                                  onChange={() => toggleKey(g.key)}
                                  className="accent-[var(--primary)] cursor-pointer shrink-0"
                                />
                                <span className="truncate">{g.division || g.location_flag || g.label}</span>
                                <RhineBadge tone="neutral" className="!text-[10px] tabular-nums shrink-0">
                                  {t("storage.esiImport.rowCount", { count: g.count })}
                                </RhineBadge>
                              </label>
                              {checked && (
                                <RhineSelect
                                  size="compact"
                                  value={migrateMap[g.key] ?? ""}
                                  onChange={(val) => setMigrateMap((prev) => ({ ...prev, [g.key]: val }))}
                                  options={rowMigrateOptions}
                                  className="w-[180px] shrink-0"
                                />
                              )}
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </RhineDialog>
  );
};
