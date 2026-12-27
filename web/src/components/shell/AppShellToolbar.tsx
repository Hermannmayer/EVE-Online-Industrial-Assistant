/**
 * 主壳层工具行：AI 助手开关与「数据同步中心」胶囊（同步进度、数据域刷新、行情区域、自动更新）。
 */

import React from "react";
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";
import { applyAppLanguage } from "../../i18n";
import { apiSend } from "../../lib/api";
import { TRADE_HUBS } from "../../theme/tokens";
import { RhineIcon } from "../ui/RhineIcon";
import type { JobSnapshot, PriceFreshness, SyncDomain } from "../../stores/useShellStore";

const HUB_NAMES = new Set<string>(TRADE_HUBS.map((h) => h.name));

function formatRegionLabel(regions: string[], t: TFunction): string {
  const valid = regions.filter((r) => HUB_NAMES.has(r));
  if (valid.length === HUB_NAMES.size && HUB_NAMES.size > 0) return t("common.regions.all");
  if (valid.length === 0) return t("common.regions.none");
  return valid.length <= 2 ? valid.join(", ") : `${valid.slice(0, 2).join(", ")} +${valid.length - 2}`;
}

function formatPriceAgeLabel(freshness: PriceFreshness, t: TFunction): string {
  if (freshness.level === "none") return t("shell.priceNone");
  if (typeof freshness.minutes_ago === "number") {
    return t("shell.price", {
      value: t("common.shell.priceAge", {
        minutes: freshness.minutes_ago,
        time: freshness.bj_time,
      }),
    });
  }
  return t("shell.price", { value: t("common.shell.checking") });
}

interface AppShellToolbarProps {
  aiOpen: boolean;
  aiConfigured: boolean;
  onToggleAi: () => void;
  syncMenuRef: React.RefObject<HTMLDivElement | null>;
  syncMenuOpen: boolean;
  onToggleSyncMenu: () => void;
  isSyncBusy: boolean;
  activeSyncJob: JobSnapshot | null;
  freshnessColor: string;
  priceFreshness: PriceFreshness;
  updateRegions: string[];
  syncDomains: SyncDomain[];
  autoUpdateEnabled: boolean;
  autoUpdateText: string;
  onCancelSync: () => void | Promise<void>;
  onRunSync: (domain: string, force?: boolean) => void | Promise<void>;
  onToggleRegion: (region: string) => void;
  onToggleAutoUpdate: () => void;
}

export const AppShellToolbar: React.FC<AppShellToolbarProps> = ({
  aiOpen,
  aiConfigured,
  onToggleAi,
  syncMenuRef,
  syncMenuOpen,
  onToggleSyncMenu,
  isSyncBusy,
  activeSyncJob,
  freshnessColor,
  priceFreshness,
  updateRegions,
  syncDomains,
  autoUpdateEnabled,
  autoUpdateText,
  onCancelSync,
  onRunSync,
  onToggleRegion,
  onToggleAutoUpdate,
}) => {
  const { t, i18n } = useTranslation();
  const toggleLanguage = () => {
    const prev = i18n.resolvedLanguage?.startsWith("en") ? "en-US" : "zh-CN";
    const next = prev === "en-US" ? "zh-CN" : "en-US";
    applyAppLanguage(next);
    void apiSend("PATCH", "/api/system/settings", { language: next })
      .then(() => {
        window.location.reload();
      })
      .catch(() => {
        applyAppLanguage(prev);
      });
  };
  return (
  <div
    style={{ height: "max(36px, calc(var(--fs-base) + 24px))", fontSize: "var(--fs-base)" }}
    className="shrink-0 flex items-center justify-end gap-2 px-3 bg-[var(--bg-surface)]/90 border-b border-[var(--border)]"
  >
    <button
      type="button"
      onClick={toggleLanguage}
      title={t("shell.language")}
      className="mr-auto flex items-center gap-1 px-2 py-1 rounded-[2px] bg-transparent border border-[var(--border)] text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:bg-[var(--bg-hover)] cursor-pointer transition-colors"
    >
      <span className="whitespace-nowrap">{t("shell.switchLanguage")}</span>
    </button>
    <button
      type="button"
      onClick={onToggleAi}
      title={aiConfigured ? t("shell.aiTitleConfigured") : t("shell.aiTitleUnconfigured")}
      style={{
        fontSize: "var(--fs-base)",
        color: aiOpen ? "var(--primary)" : "var(--text-primary)",
      }}
      className="flex items-center gap-1 px-2 py-1 rounded-[2px] bg-transparent border-0 hover:bg-[var(--bg-hover)] cursor-pointer transition-colors"
    >
      <RhineIcon name="star" size={13} />
      <span className="whitespace-nowrap">{aiOpen ? t("shell.hideAi") : t("shell.ai")}</span>
    </button>

    <div ref={syncMenuRef} className="relative">
      <button
        type="button"
        title={t("shell.syncCenter")}
        onClick={onToggleSyncMenu}
        style={{
          fontSize: "var(--fs-base)",
          color: isSyncBusy ? "var(--accent-cyan)" : "var(--text-primary)",
        }}
        className="flex items-center gap-1.5 px-2.5 py-1 rounded-[2px] bg-[var(--bg-surface-light)]/70 border border-[var(--border)]/80 hover:bg-[var(--bg-hover)] cursor-pointer transition-colors"
      >
        {isSyncBusy ? (
          <RhineIcon name="arrows-clockwise" size={13} className="animate-spin text-[var(--accent-cyan)]" />
        ) : (
          <span
            className="inline-block w-2.5 h-2.5 rounded-full shrink-0"
            style={{ backgroundColor: freshnessColor }}
          />
        )}
        <span className="tabular-nums whitespace-nowrap" style={{ fontSize: "var(--fs-sm)" }}>
          {isSyncBusy
            ? t("shell.syncing", { message: activeSyncJob?.message || activeSyncJob?.title || t("shell.processing") })
            : `${formatPriceAgeLabel(priceFreshness, t)} · ${formatRegionLabel(updateRegions, t)}`}
        </span>
        <RhineIcon name="caret-down" size={11} />
      </button>

      {syncMenuOpen && (
        <div
          style={{ fontSize: "var(--fs-base)" }}
          className="absolute right-0 top-full mt-1 z-50 w-80 bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl p-2 space-y-2"
        >
          {/* 段 1：主控按钮（运行中替换为进度 + 停止按钮） */}
          {isSyncBusy ? (
            <div className="flex items-center justify-between gap-2 px-2.5 py-2 rounded-[2px] bg-[var(--accent-cyan)]/10 border border-[var(--accent-cyan)]/40">
              <div className="min-w-0 flex items-center gap-2">
                <RhineIcon name="arrows-clockwise" size={13} className="animate-spin text-[var(--accent-cyan)] shrink-0" />
                <span
                  className="text-[12px] text-[var(--text-bright)] truncate"
                  title={activeSyncJob?.message || activeSyncJob?.title || t("shell.syncingEllipsis")}
                >
                  {activeSyncJob?.message || activeSyncJob?.title || t("shell.syncingEllipsis")}
                </span>
              </div>
              <button
                type="button"
                onClick={() => void onCancelSync()}
                className="shrink-0 px-2 py-0.5 rounded-[2px] text-[11px] bg-[var(--accent-red)]/15 text-[var(--accent-red)] border border-[var(--accent-red)]/50 hover:bg-[var(--accent-red)]/25 cursor-pointer"
              >
                {t("shell.stop")}
              </button>
            </div>
          ) : (
            <button
              type="button"
              onClick={() => void onRunSync("smart", false)}
              className="w-full px-2.5 py-2 rounded-[2px] bg-[var(--primary)]/15 hover:bg-[var(--primary)]/25 border border-[var(--primary)]/50 cursor-pointer flex items-center justify-between gap-2 transition-colors"
            >
              <span className="flex items-center gap-2 font-semibold text-[var(--text-bright)]">
                <RhineIcon name="lightning" size={13} className="text-[var(--primary)]" />
                {t("shell.smartSync")}
              </span>
              <span className="text-[11px] text-[var(--text-secondary)]">{t("shell.smartSyncHint")}</span>
            </button>
          )}

          {/* 段 2：5 个数据域（每域独立刷新，不再重复主按钮） */}
          {syncDomains.length > 0 && (
            <div className="space-y-0.5 border-t border-[var(--border)]/70 pt-1.5">
              {syncDomains.map((d) => {
                const raw = d as unknown as Record<string, unknown>;
                const isFresh =
                  typeof raw.isFresh === "boolean"
                    ? raw.isFresh
                    : typeof raw.stale === "boolean"
                    ? !raw.stale
                    : false;
                const rawAge =
                  typeof raw.ageText === "string" && raw.ageText
                    ? raw.ageText
                    : typeof raw.last_updated === "string" && raw.last_updated
                    ? raw.last_updated
                    : "";
                const ageText = rawAge || (isFresh ? t("shell.fresh") : t("shell.stale"));
                const domainKey = String(raw.domain ?? raw.key ?? d.label);
                return (
                  <div
                    key={domainKey}
                    style={{ fontSize: "var(--fs-sm)" }}
                    className="flex items-center justify-between gap-2 px-2 py-1 rounded-[2px] hover:bg-[var(--bg-hover)]/60"
                  >
                    <span className="truncate text-[var(--text-primary)]" title={d.label}>
                      <span className={isFresh ? "text-[var(--accent-green)] mr-1" : "text-[var(--accent-yellow)] mr-1"}>
                        {isFresh ? "✓" : "•"}
                      </span>
                      {d.label}
                    </span>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <span className={isFresh ? "text-[var(--accent-green)] tabular-nums" : "text-[var(--accent-yellow)] tabular-nums"}>
                        {ageText}
                      </span>
                      <button
                        type="button"
                        disabled={isSyncBusy}
                        onClick={() => void onRunSync(domainKey, true)}
                        className="px-1.5 py-0.5 rounded-[2px] text-[10px] border border-[var(--border)] text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:border-[var(--primary)] disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
                      >
                        {t("shell.refresh")}
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {/* 段 3：内嵌行情拉取区域 & 自动更新配置 */}
          <div className="border-t border-[var(--border)]/70 pt-2 space-y-2">
            <div className="space-y-1">
              <div className="text-[11px] text-[var(--text-secondary)] px-1">{t("shell.regionsTitle")}</div>
              <div className="flex flex-wrap gap-1 px-1">
                {TRADE_HUBS.map((hub) => {
                  const active = updateRegions.includes(hub.name);
                  return (
                    <button
                      key={hub.name}
                      type="button"
                      onClick={() => onToggleRegion(hub.name)}
                      className={`px-2 py-0.5 rounded-[2px] text-[11px] border cursor-pointer flex items-center gap-1 transition-colors ${
                        active
                          ? "border-[var(--primary)] bg-[var(--primary)]/15 text-[var(--text-bright)]"
                          : "border-[var(--border)] bg-[var(--bg-surface)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                      }`}
                    >
                      <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ backgroundColor: hub.color }} />
                      {hub.name}
                    </button>
                  );
                })}
              </div>
            </div>
            <div className="flex items-center justify-between px-1 pt-0.5">
              <span className="text-[11px] text-[var(--text-secondary)]">{t("shell.autoUpdate")}</span>
              <button
                type="button"
                onClick={onToggleAutoUpdate}
                style={{
                  color: autoUpdateEnabled ? "var(--accent-green)" : "var(--text-secondary)",
                }}
                className="flex items-center gap-1 px-2 py-0.5 rounded-[2px] text-[11px] border border-[var(--border)] hover:bg-[var(--bg-hover)] cursor-pointer"
              >
                <RhineIcon name="clock" size={11} />
                <span>{autoUpdateText}</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  </div>
  );
};
