/**
 * 市场源零门槛管理面板：支持 SDE 搜索星域/低安 NPC 站、角色挂单一键发现堡垒、手动添加 13 位堡垒 ID 与自定义中介费。
 */

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";
import { RhineBadge, RhineButton } from "../../ui/RhineControls";
import { formatSourceSyncAge, securityToDot, useMarketSources } from "../../../hooks/useMarketSources";

interface SdeLocationHit {
  source_id: string;
  kind: "region" | "npc_station";
  region_id: number;
  location_id: number;
  solar_system_id: number;
  security_status: number | null;
  short_label: string;
  full_name: string;
}

interface DiscoveredStructure {
  source_id: string;
  location_id: number;
  character_id: number | null;
  full_name: string;
}

const DOT_CLS = {
  highsec: "bg-emerald-500",
  lowsec: "bg-amber-400",
  nullsec: "bg-rose-500",
  warn: "bg-amber-400",
  error: "bg-red-500",
};

export const MarketSourcesManagerPanel: React.FC = () => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const { sources, createSource, updateSource, deleteSource, syncSource } = useMarketSources();

  const [addMode, setAddMode] = useState<"sde" | "discover" | "manual">("sde");
  const [sdeQuery, setSdeQuery] = useState("");
  const [sdeResults, setSdeResults] = useState<SdeLocationHit[]>([]);
  const [searching, setSearching] = useState(false);

  const [discovered, setDiscovered] = useState<DiscoveredStructure[]>([]);
  const [discovering, setDiscovering] = useState(false);

  const [manualId, setManualId] = useState("");
  const [manualAlias, setManualAlias] = useState("");
  const [manualFee, setManualFee] = useState("");
  const [manualCharId, setManualCharId] = useState("");
  const [charOptions, setCharOptions] = useState<Array<{ id: number; name: string }>>([]);
  const [busyId, setBusyId] = useState<string>("");

  useEffect(() => {
    void apiGet<{ esi_meta?: Record<string, { esi_character_id?: number; esi_name?: string }> }>("/api/system/characters")
      .then((res) => {
        const meta = res.esi_meta || {};
        const opts: Array<{ id: number; name: string }> = [];
        for (const [label, info] of Object.entries(meta)) {
          if (info?.esi_character_id) opts.push({ id: Number(info.esi_character_id), name: info.esi_name || label });
        }
        setCharOptions(opts);
      })
      .catch(() => setCharOptions([]));
  }, []);

  useEffect(() => {
    const kw = sdeQuery.trim();
    if (!kw) {
      setSdeResults([]);
      return;
    }
    const timer = window.setTimeout(() => {
      setSearching(true);
      void apiGet<{ items?: SdeLocationHit[] }>(`/api/market-sources/search-sde?q=${encodeURIComponent(kw)}&limit=12`)
        .then((res) => setSdeResults(Array.isArray(res.items) ? res.items : []))
        .catch(() => setSdeResults([]))
        .finally(() => setSearching(false));
    }, 250);
    return () => window.clearTimeout(timer);
  }, [sdeQuery]);

  const handleDiscover = async () => {
    setDiscovering(true);
    try {
      const res = await apiGet<{ items?: DiscoveredStructure[] }>("/api/market-sources/discover-structures");
      setDiscovered(Array.isArray(res.items) ? res.items : []);
    } catch (err) {
      pushToast(t("dialogs.marketSources.discoverFail"), String(err), "error");
    } finally {
      setDiscovering(false);
    }
  };

  const handleAddSde = async (hit: SdeLocationHit) => {
    setBusyId(hit.source_id);
    try {
      await createSource({
        kind: hit.kind,
        region_id: hit.region_id,
        location_id: hit.location_id,
        solar_system_id: hit.solar_system_id,
        security_status: hit.security_status,
        short_label: hit.short_label,
        full_name: hit.full_name,
      });
      pushToast(t("dialogs.marketSources.addedOk"), hit.short_label, "success");
    } catch (err) {
      pushToast(t("dialogs.marketSources.addFail"), String(err), "error");
    } finally {
      setBusyId("");
    }
  };

  const handleAddManual = async () => {
    const idNum = Number(manualId.trim());
    if (!Number.isFinite(idNum) || idNum < 1_000_000_000_000) {
      pushToast(t("dialogs.marketSources.invalidStructureId"), "", "warning");
      return;
    }
    setBusyId("manual");
    try {
      const feeNum = manualFee.trim() === "" ? null : Number(manualFee);
      await createSource({
        kind: "structure",
        location_id: idNum,
        short_label: manualAlias.trim() || `Str ${String(idNum).slice(-4)}`,
        full_name: manualAlias.trim() || `Structure ${idNum}`,
        character_id: manualCharId ? Number(manualCharId) : null,
        custom_broker_fee_pct: feeNum !== null && Number.isFinite(feeNum) ? feeNum : null,
      });
      setManualId("");
      setManualAlias("");
      setManualFee("");
      pushToast(t("dialogs.marketSources.addedOk"), String(idNum), "success");
    } catch (err) {
      pushToast(t("dialogs.marketSources.addFail"), String(err), "error");
    } finally {
      setBusyId("");
    }
  };

  const handleSync = async (sourceId: string) => {
    setBusyId(sourceId);
    try {
      const res = await syncSource(sourceId);
      if (res.ok) pushToast(t("common.marketSource.syncOkTitle"), sourceId, "success");
      else pushToast(t("common.marketSource.syncFailTitle"), res.error || sourceId, "error");
    } catch (err) {
      pushToast(t("common.marketSource.syncFailTitle"), String(err), "error");
    } finally {
      setBusyId("");
    }
  };

  const handleDelete = async (sourceId: string) => {
    setBusyId(sourceId);
    try {
      await deleteSource(sourceId);
      pushToast(t("dialogs.marketSources.deletedOk"), sourceId, "info");
    } catch (err) {
      pushToast(t("dialogs.marketSources.deleteFail"), String(err), "error");
    } finally {
      setBusyId("");
    }
  };

  return (
    <div className="space-y-4 text-[12px]">
      <div className="space-y-1.5">
        <div className="font-semibold text-[var(--text-bright)]">{t("dialogs.marketSources.registeredTitle")}</div>
        <div className="border border-[var(--border)] rounded-[2px] divide-y divide-[var(--border)] max-h-[210px] overflow-y-auto">
          {sources.map((s) => {
            const dotCls = s.status === "auth_error" || s.status === "not_found" ? DOT_CLS.error : DOT_CLS[securityToDot(s.security_status)];
            const age = formatSourceSyncAge(s.last_sync_at);
            return (
              <div key={s.source_id} className="flex items-center justify-between gap-2 px-2.5 py-1.5">
                <div className="flex items-center gap-2 min-w-0">
                  <span className={`w-2 h-2 rounded-full shrink-0 ${dotCls}`} />
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <span className="font-medium text-[var(--text-bright)] truncate">{s.short_label}</span>
                      {s.is_benchmark && <RhineBadge tone="cyan">{t("dialogs.marketSources.benchmark")}</RhineBadge>}
                      {s.custom_broker_fee_pct !== null && (
                        <RhineBadge tone="yellow">{t("dialogs.marketSources.feeTag", { fee: s.custom_broker_fee_pct })}</RhineBadge>
                      )}
                      {s.status !== "ok" && (
                        <RhineBadge tone={s.status === "auth_error" || s.status === "not_found" ? "red" : "neutral"}>
                          {t(`common.marketSource.status.${s.status}`)}
                        </RhineBadge>
                      )}
                    </div>
                    <div className="text-[10px] text-[var(--text-secondary)] truncate">
                      {s.full_name} · {s.source_id}{age ? ` · ${age}` : ""}
                    </div>
                  </div>
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  <label className="inline-flex items-center gap-1 text-[11px] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={s.enabled}
                      disabled={s.is_benchmark}
                      onChange={(e) => void updateSource(s.source_id, { enabled: e.target.checked })}
                    />
                    <span>{t("dialogs.marketSources.enabled")}</span>
                  </label>
                  {!s.is_builtin && (
                    <>
                      <RhineButton size="compact" disabled={busyId === s.source_id} onClick={() => void handleSync(s.source_id)}>
                        {busyId === s.source_id ? t("common.marketSource.syncing") : t("common.marketSource.syncNow")}
                      </RhineButton>
                      <RhineButton size="compact" variant="ghost" disabled={busyId === s.source_id} onClick={() => void handleDelete(s.source_id)}>
                        {t("dialogs.marketSources.remove")}
                      </RhineButton>
                    </>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      <div className="space-y-2 border border-[var(--border)] rounded-[2px] p-2.5 bg-[var(--bg-surface)]">
        <div className="flex items-center gap-2">
          {(["sde", "discover", "manual"] as const).map((m) => (
            <RhineButton key={m} size="compact" variant={addMode === m ? "primary" : "ghost"} onClick={() => setAddMode(m)}>
              {t(`dialogs.marketSources.modes.${m}`)}
            </RhineButton>
          ))}
        </div>

        {addMode === "sde" && (
          <div className="space-y-1.5">
            <input
              type="text"
              value={sdeQuery}
              onChange={(e) => setSdeQuery(e.target.value)}
              placeholder={t("dialogs.marketSources.sdePlaceholder")}
              className="w-full h-[28px] px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
            />
            {searching && <div className="text-[11px] text-[var(--text-secondary)]">{t("dialogs.marketSources.searching")}</div>}
            <div className="max-h-[140px] overflow-y-auto space-y-1">
              {sdeResults.map((hit) => (
                <div key={hit.source_id} className="flex items-center justify-between gap-2 px-2 py-1 border border-[var(--border)] rounded-[2px]">
                  <span className="truncate flex items-center gap-1.5">
                    <span className={`w-1.5 h-1.5 rounded-full ${DOT_CLS[securityToDot(hit.security_status)]}`} />
                    <span>{hit.full_name}</span>
                    <span className="text-[10px] text-[var(--text-secondary)]">{hit.source_id}</span>
                  </span>
                  <RhineButton size="compact" disabled={busyId === hit.source_id} onClick={() => void handleAddSde(hit)}>
                    {t("dialogs.marketSources.add")}
                  </RhineButton>
                </div>
              ))}
            </div>
          </div>
        )}

        {addMode === "discover" && (
          <div className="space-y-1.5">
            <RhineButton size="compact" disabled={discovering} onClick={() => void handleDiscover()}>
              {discovering ? t("dialogs.marketSources.searching") : t("dialogs.marketSources.scanOrders")}
            </RhineButton>
            {discovered.length === 0 ? (
              <div className="text-[11px] text-[var(--text-secondary)]">{t("dialogs.marketSources.discoverEmpty")}</div>
            ) : (
              <div className="space-y-1 max-h-[130px] overflow-y-auto">
                {discovered.map((d) => (
                  <div key={d.source_id} className="flex items-center justify-between px-2 py-1 border border-[var(--border)] rounded-[2px]">
                    <span>{d.full_name} ({d.location_id})</span>
                    <RhineButton
                      size="compact"
                      onClick={() => void createSource({ kind: "structure", location_id: d.location_id, character_id: d.character_id, full_name: d.full_name })}
                    >
                      {t("dialogs.marketSources.add")}
                    </RhineButton>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {addMode === "manual" && (
          <div className="grid grid-cols-2 gap-2">
            <input
              type="text"
              value={manualId}
              onChange={(e) => setManualId(e.target.value)}
              placeholder={t("dialogs.marketSources.manualIdPlaceholder")}
              className="h-[28px] px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
            />
            <input
              type="text"
              value={manualAlias}
              onChange={(e) => setManualAlias(e.target.value)}
              placeholder={t("dialogs.marketSources.manualAliasPlaceholder")}
              className="h-[28px] px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
            />
            <select
              value={manualCharId}
              onChange={(e) => setManualCharId(e.target.value)}
              className="h-[28px] px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
            >
              <option value="">{t("dialogs.marketSources.manualNoChar")}</option>
              {charOptions.map((c) => (
                <option key={c.id} value={String(c.id)}>{c.name}</option>
              ))}
            </select>
            <input
              type="number"
              step="0.01"
              value={manualFee}
              onChange={(e) => setManualFee(e.target.value)}
              placeholder={t("dialogs.marketSources.manualFeePlaceholder")}
              className="h-[28px] px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
            />
            <div className="col-span-2 flex justify-end">
              <RhineButton size="compact" variant="primary" disabled={busyId === "manual"} onClick={() => void handleAddManual()}>
                {t("dialogs.marketSources.addStructure")}
              </RhineButton>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
