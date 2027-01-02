/**
 * 跑快递规避黑名单与信任近道白名单二级管理弹窗。
 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../../../lib/api";
import { RhineBadge, RhineButton, RhineSearchField } from "../../../components/ui/RhineControls";
import { useShellStore } from "../../../stores/useShellStore";

export interface ManagedSystem {
  system_id: number;
  name: string;
  security: number;
}

interface SystemSearchItem {
  solar_system_id: number;
  name: string;
  region_name: string;
  security: number;
  ship_kills: number;
  pod_kills: number;
}

interface RiskPresetItem {
  solar_system_id: number;
  name: string;
  security: number;
  ship_kills: number;
  pod_kills: number;
  note?: string;
}

export interface CourierSystemManagerModalProps {
  open: boolean;
  onClose: () => void;
  avoidSystems: ManagedSystem[];
  whitelistSystems: ManagedSystem[];
  onChangeAvoid: (items: ManagedSystem[]) => void;
  onChangeWhitelist: (items: ManagedSystem[]) => void;
  initialTab?: "avoid" | "whitelist";
}

function getSecurityTone(security: number): "green" | "yellow" | "red" {
  if (security >= 0.45) return "green";
  if (security > 0.0) return "yellow";
  return "red";
}

export const CourierSystemManagerModal: React.FC<CourierSystemManagerModalProps> = ({
  open,
  onClose,
  avoidSystems,
  whitelistSystems,
  onChangeAvoid,
  onChangeWhitelist,
  initialTab = "avoid",
}) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const [tab, setTab] = useState<"avoid" | "whitelist">(initialTab);
  const [query, setQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [searchResults, setSearchResults] = useState<SystemSearchItem[]>([]);
  const [presets, setPresets] = useState<RiskPresetItem[]>([]);
  const [presetsOpen, setPresetsOpen] = useState(true);
  const [presetsLoading, setPresetsLoading] = useState(false);
  const searchReqIdRef = useRef(0);

  useEffect(() => {
    if (open) setTab(initialTab);
    else searchReqIdRef.current += 1;
  }, [open, initialTab]);

  useEffect(() => {
    if (!open || tab !== "avoid" || presets.length > 0) return;
    let active = true;
    setPresetsLoading(true);
    void apiGet<{ items: RiskPresetItem[] }>("/api/commerce/contracts/courier/risk-presets")
      .then((res) => {
        if (active) setPresets(res.items || []);
      })
      .catch((err) => {
        if (active) pushToast(t("contract.sysMgr.loadPresetsFailed"), String(err), "error");
      })
      .finally(() => {
        if (active) setPresetsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [open, tab, presets.length, pushToast, t]);

  const runSearch = useCallback(async (q: string) => {
    const reqId = ++searchReqIdRef.current;
    const trimmed = q.trim();
    if (!trimmed) {
      setSearchResults([]);
      setSearching(false);
      return;
    }
    setSearching(true);
    try {
      const res = await apiGet<{ items: SystemSearchItem[] }>(
        `/api/commerce/contracts/courier/systems/search?q=${encodeURIComponent(trimmed)}&limit=30`
      );
      if (reqId !== searchReqIdRef.current) return;
      setSearchResults(res.items || []);
    } catch (err) {
      if (reqId === searchReqIdRef.current) {
        pushToast(t("contract.sysMgr.searchFailed"), String(err), "error");
      }
    } finally {
      if (reqId === searchReqIdRef.current) setSearching(false);
    }
  }, [pushToast, t]);

  useEffect(() => {
    if (!open) return;
    const t = window.setTimeout(() => void runSearch(query), 220);
    return () => window.clearTimeout(t);
  }, [open, query, runSearch]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const avoidIds = new Set(avoidSystems.map((s) => s.system_id));
  const whiteIds = new Set(whitelistSystems.map((s) => s.system_id));

  const addToAvoid = (sys: ManagedSystem) => {
    if (avoidIds.has(sys.system_id)) return;
    onChangeAvoid([...avoidSystems, sys]);
  };

  const addToWhitelist = (sys: ManagedSystem) => {
    if (whiteIds.has(sys.system_id)) return;
    onChangeWhitelist([...whitelistSystems, sys]);
  };

  const removeFromAvoid = (systemId: number) => {
    onChangeAvoid(avoidSystems.filter((s) => s.system_id !== systemId));
  };

  const removeFromWhitelist = (systemId: number) => {
    onChangeWhitelist(whitelistSystems.filter((s) => s.system_id !== systemId));
  };

  const addAllPresets = () => {
    if (presets.length === 0) return;
    const next = [...avoidSystems];
    const seen = new Set(next.map((s) => s.system_id));
    let added = 0;
    for (const p of presets) {
      if (seen.has(p.solar_system_id)) continue;
      seen.add(p.solar_system_id);
      next.push({ system_id: p.solar_system_id, name: p.name, security: p.security });
      added += 1;
    }
    onChangeAvoid(next);
    pushToast(t("contract.sysMgr.addedToBlacklist"), t("contract.sysMgr.addedCount", { count: added }), "success");
  };

  const currentList = tab === "avoid" ? avoidSystems : whitelistSystems;
  const handleRemove = tab === "avoid" ? removeFromAvoid : removeFromWhitelist;
  const handleClear = async () => {
    const count = currentList.length;
    if (count === 0) return;
    const ok = await useShellStore.getState().openConfirm({
      title: t("contract.sysMgr.clearConfirmTitle"),
      message:
        tab === "avoid"
          ? t("contract.sysMgr.clearConfirmAvoid", { count })
          : t("contract.sysMgr.clearConfirmWhitelist", { count }),
      danger: true,
    });
    if (!ok) return;
    if (tab === "avoid") onChangeAvoid([]);
    else onChangeWhitelist([]);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t("contract.sysMgr.title")}
        className="w-full max-w-[760px] max-h-[84vh] flex flex-col border border-[var(--border)] bg-[var(--bg-surface)] rounded-[2px] shadow-2xl overflow-hidden text-[var(--text-primary)]"
      >
        {/* 标题栏 */}
        <div className="flex items-center justify-between gap-2 px-4 py-2.5 border-b border-[var(--border)] bg-[var(--bg-surface-light)] shrink-0">
          <div className="flex items-center gap-2 min-w-0">
            <span className="text-[13px] font-semibold truncate">{t("contract.sysMgr.title")}</span>
            <RhineBadge tone="red" className="shrink-0">{t("contract.sysMgr.blacklistBadge", { count: avoidSystems.length })}</RhineBadge>
            <RhineBadge tone="green" className="shrink-0">{t("contract.sysMgr.whitelistBadge", { count: whitelistSystems.length })}</RhineBadge>
          </div>
          <RhineButton size="compact" onClick={onClose}>
            {t("contract.sysMgr.close")}
          </RhineButton>
        </div>

        {/* 双 Tab */}
        <div className="flex items-center border-b border-[var(--border)] bg-[var(--bg-surface)] px-3 pt-2 gap-1 shrink-0">
          <button
            type="button"
            onClick={() => setTab("avoid")}
            className={`px-3 py-1.5 text-[12px] border-b-2 transition-colors cursor-pointer ${
              tab === "avoid"
                ? "border-[var(--accent-red)] text-[var(--text-primary)] font-semibold"
                : "border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            }`}
          >
            {t("contract.sysMgr.tabAvoid", { count: avoidSystems.length })}
          </button>
          <button
            type="button"
            onClick={() => setTab("whitelist")}
            className={`px-3 py-1.5 text-[12px] border-b-2 transition-colors cursor-pointer ${
              tab === "whitelist"
                ? "border-[var(--accent-green)] text-[var(--text-primary)] font-semibold"
                : "border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            }`}
          >
            {t("contract.sysMgr.tabWhitelist", { count: whitelistSystems.length })}
          </button>
        </div>

        {/* 主体内容 */}
        <div className="flex-1 min-h-0 overflow-auto p-3 space-y-3 text-[11px]">
          {/* 搜索框 */}
          <div className="space-y-1.5">
            <div className="flex items-center gap-2">
              <RhineSearchField
                value={query}
                onChange={setQuery}
                onSubmit={() => void runSearch(query)}
                placeholder={t("contract.sysMgr.searchPlaceholder")}
                className="flex-1"
              />
              {searching && <span className="text-[var(--text-secondary)] shrink-0">{t("contract.sysMgr.searching")}</span>}
            </div>

            {query.trim() && (
              <div className="border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface-light)] max-h-[200px] overflow-auto divide-y divide-[var(--border)]/40">
                {searchResults.length === 0 ? (
                  <div className="p-3 text-center text-[var(--text-secondary)]">
                    {searching ? t("contract.sysMgr.searchingList") : t("contract.sysMgr.noResults")}
                  </div>
                ) : (
                  searchResults.map((item) => {
                    const inAvoid = avoidIds.has(item.solar_system_id);
                    const inWhite = whiteIds.has(item.solar_system_id);
                    const managed: ManagedSystem = {
                      system_id: item.solar_system_id,
                      name: item.name,
                      security: item.security,
                    };
                    return (
                      <div
                        key={item.solar_system_id}
                        className="flex items-center justify-between gap-2 px-2.5 py-1.5 hover:bg-[var(--row-hover-bg)]"
                      >
                        <div className="min-w-0 flex items-center gap-2 flex-wrap">
                          <span className="font-medium text-[var(--text-primary)]">{item.name}</span>
                          <RhineBadge tone={getSecurityTone(item.security)}>
                            {item.security.toFixed(1)}
                          </RhineBadge>
                          <span className="text-[var(--text-secondary)]">{item.region_name}</span>
                          <span className="text-[10px] tabular-nums text-[var(--text-secondary)]">
                            {t("contract.sysMgr.recentKills", { ship: item.ship_kills, pod: item.pod_kills })}
                          </span>
                        </div>
                        <div className="flex items-center gap-1.5 shrink-0">
                          <button
                            type="button"
                            disabled={inAvoid}
                            onClick={() => addToAvoid(managed)}
                            className={`px-2 py-0.5 rounded-[2px] border text-[10px] cursor-pointer ${
                              inAvoid
                                ? "border-[var(--border)]/50 text-[var(--text-secondary)] opacity-60 cursor-default"
                                : "border-[var(--accent-red)]/60 text-[var(--accent-red)] hover:bg-[var(--accent-red)]/10"
                            }`}
                          >
                            {inAvoid ? t("contract.sysMgr.inBlacklist") : t("contract.sysMgr.addBlacklist")}
                          </button>
                          <button
                            type="button"
                            disabled={inWhite}
                            onClick={() => addToWhitelist(managed)}
                            className={`px-2 py-0.5 rounded-[2px] border text-[10px] cursor-pointer ${
                              inWhite
                                ? "border-[var(--border)]/50 text-[var(--text-secondary)] opacity-60 cursor-default"
                                : "border-[var(--accent-green)]/60 text-[var(--accent-green)] hover:bg-[var(--accent-green)]/10"
                            }`}
                          >
                            {inWhite ? t("contract.sysMgr.inWhitelist") : t("contract.sysMgr.addWhitelist")}
                          </button>
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            )}
          </div>

          {/* 常见高危瓶颈预设（仅黑名单 Tab） */}
          {tab === "avoid" && (
            <div className="border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface-light)] overflow-hidden">
              <div className="flex items-center justify-between px-2.5 py-1.5 border-b border-[var(--border)]/60">
                <button
                  type="button"
                  onClick={() => setPresetsOpen((v) => !v)}
                  className="flex items-center gap-1.5 font-semibold text-[var(--accent-yellow)] cursor-pointer"
                >
                  <span>{presetsOpen ? "▾" : "▸"}</span>
                  <span>{t("contract.sysMgr.presetsTitle")}</span>
                  {presets.length > 0 && (
                    <span className="text-[10px] text-[var(--text-secondary)] font-normal">
                      {t("contract.sysMgr.presetsCount", { count: presets.length })}
                    </span>
                  )}
                </button>
                <RhineButton
                  size="compact"
                  disabled={presetsLoading || presets.length === 0}
                  onClick={addAllPresets}
                >
                  {t("contract.sysMgr.addAllPresets")}
                </RhineButton>
              </div>
              {presetsOpen && (
                <div className="p-2 flex flex-wrap gap-1.5">
                  {presetsLoading ? (
                    <span className="text-[var(--text-secondary)]">{t("contract.sysMgr.loadingPresets")}</span>
                  ) : presets.length === 0 ? (
                    <span className="text-[var(--text-secondary)]">{t("contract.sysMgr.noPresets")}</span>
                  ) : (
                    presets.map((p) => {
                      const inAvoid = avoidIds.has(p.solar_system_id);
                      return (
                        <div
                          key={p.solar_system_id}
                          title={p.note || t("contract.sysMgr.presetTip", { name: p.name, sec: p.security.toFixed(1), ship: p.ship_kills, pod: p.pod_kills })}
                          className="inline-flex items-center gap-1.5 px-2 py-1 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]"
                        >
                          <span className="font-medium">{p.name}</span>
                          <RhineBadge tone={getSecurityTone(p.security)}>
                            {p.security.toFixed(1)}
                          </RhineBadge>
                          <span className="text-[10px] text-[var(--text-secondary)] tabular-nums">
                            {p.ship_kills}/{p.pod_kills}
                          </span>
                          <button
                            type="button"
                            disabled={inAvoid}
                            onClick={() =>
                              addToAvoid({
                                system_id: p.solar_system_id,
                                name: p.name,
                                security: p.security,
                              })
                            }
                            className={`text-[11px] min-h-[22px] px-2 py-0.5 rounded-[var(--radius-control)] border cursor-pointer ${
                              inAvoid
                                ? "border-[var(--border)]/50 text-[var(--text-secondary)] opacity-60 cursor-default"
                                : "border-[var(--accent-red)]/50 text-[var(--accent-red)] hover:bg-[var(--accent-red)]/10"
                            }`}
                          >
                            {inAvoid ? t("contract.sysMgr.addedShort") : "+"}
                          </button>
                        </div>
                      );
                    })
                  )}
                </div>
              )}
            </div>
          )}

          {/* 已管理列表 */}
          <div className="border border-[var(--border)] rounded-[2px] overflow-hidden">
            <div className="flex items-center justify-between px-2.5 py-1.5 bg-[var(--bg-surface-light)] border-b border-[var(--border)]">
              <span className="font-semibold">
                {tab === "avoid" ? t("contract.sysMgr.currentAvoid") : t("contract.sysMgr.currentWhitelist")} ({currentList.length})
              </span>
              {currentList.length > 0 && (
                <button
                  type="button"
                  onClick={() => void handleClear()}
                  className="text-[10px] text-[var(--accent-red)] hover:underline cursor-pointer"
                >
                  {t("contract.sysMgr.clear")}
                </button>
              )}
            </div>
            {currentList.length === 0 ? (
              <div className="p-4 text-center text-[var(--text-secondary)]">
                {tab === "avoid"
                  ? t("contract.sysMgr.emptyAvoid")
                  : t("contract.sysMgr.emptyWhitelist")}
              </div>
            ) : (
              <div className="divide-y divide-[var(--border)]/40 max-h-[240px] overflow-auto">
                {currentList.map((sys) => (
                  <div
                    key={sys.system_id}
                    className="flex items-center justify-between px-2.5 py-1.5 hover:bg-[var(--row-hover-bg)]"
                  >
                    <div className="flex items-center gap-2">
                      <span className="font-medium">{sys.name}</span>
                      <RhineBadge tone={getSecurityTone(sys.security)}>
                        {sys.security.toFixed(1)}
                      </RhineBadge>
                      <span className="text-[10px] text-[var(--text-secondary)] tabular-nums">
                        #{sys.system_id}
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleRemove(sys.system_id)}
                      className="text-[10px] px-1.5 py-0.5 rounded-[2px] border border-[var(--border)] text-[var(--text-secondary)] hover:text-[var(--accent-red)] hover:border-[var(--accent-red)]/60 cursor-pointer"
                    >
                      {t("contract.sysMgr.remove")}
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
