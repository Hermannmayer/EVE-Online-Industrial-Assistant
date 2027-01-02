/**
 * 主壳层工具行：AI 助手开关与「数据同步中心」胶囊（统一状态汇总、补齐过期/强制全量、自动同步开关、单域刷新与策略配置入口）。
 */

import React from "react";
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";
import { openExternalUrl } from "../../lib/desktop";
import { PROJECT_URLS } from "../../lib/projectMeta";
import { markStarred } from "../../lib/starNudge";
import { useOnboardingStore } from "../../stores/useOnboardingStore";
import { RhineIcon } from "../ui/RhineIcon";
import { EsiStatusCapsule } from "./EsiStatusCapsule";
import type { JobSnapshot, PriceFreshness, SyncDomain } from "../../stores/useShellStore";

function formatShortPriceAge(freshness: PriceFreshness, t: TFunction): string {
  if (freshness.level === "none") return t("shell.priceNone");
  if (typeof freshness.minutes_ago === "number") {
    return `${freshness.minutes_ago}m`;
  }
  return "";
}

function getDomainFresh(d: SyncDomain): boolean {
  if (typeof d.isFresh === "boolean") return d.isFresh;
  if (typeof d.stale === "boolean") return !d.stale;
  return false;
}

function getDomainAgeText(d: SyncDomain, t: TFunction): string {
  if (typeof d.ageText === "string" && d.ageText.trim()) return d.ageText;
  if (typeof d.last_updated === "string" && d.last_updated.trim()) return d.last_updated;
  return getDomainFresh(d) ? t("shell.fresh") : t("common.shell.toolbar.unsynced");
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
  syncDomains: SyncDomain[];
  autoUpdateEnabled: boolean;
  onCancelSync: () => void | Promise<void>;
  onRunSync: (domain: string, force?: boolean) => void | Promise<void>;
  onToggleAutoUpdate: () => void;
  onOpenSyncConfig: () => void;
  onOpenShortcuts?: () => void;
  onOpenAbout?: () => void;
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
  syncDomains,
  autoUpdateEnabled,
  onCancelSync,
  onRunSync,
  onToggleAutoUpdate,
  onOpenSyncConfig,
  onOpenShortcuts,
  onOpenAbout,
}) => {
  const { t } = useTranslation();
  const [helpMenuOpen, setHelpMenuOpen] = React.useState(false);
  const helpMenuRef = React.useRef<HTMLDivElement | null>(null);
  const startTour = useOnboardingStore((s) => s.startTour);
  const reopenChecklist = useOnboardingStore((s) => s.reopenChecklist);

  React.useEffect(() => {
    if (!helpMenuOpen) return;
    const onDown = (e: MouseEvent) => {
      if (helpMenuRef.current && !helpMenuRef.current.contains(e.target as Node)) {
        setHelpMenuOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setHelpMenuOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [helpMenuOpen]);

  const staleCount = syncDomains.filter((d) => !getDomainFresh(d)).length;
  const hasDomains = syncDomains.length > 0;
  const allFresh = hasDomains ? staleCount === 0 : priceFreshness.level === "fresh";
  const statusDotColor = hasDomains
    ? allFresh
      ? "var(--accent-green)"
      : "var(--accent-yellow)"
    : freshnessColor;

  const shortAge = formatShortPriceAge(priceFreshness, t);
  const idleSummaryParts: string[] = [];
  if (hasDomains) {
    idleSummaryParts.push(
      allFresh
        ? t("common.shell.toolbar.dataFresh")
        : t("common.shell.toolbar.staleCount", { count: staleCount })
    );
  } else {
    idleSummaryParts.push(
      priceFreshness.level === "fresh"
        ? t("common.shell.toolbar.dataFresh")
        : t("common.shell.toolbar.needsUpdate")
    );
  }
  if (shortAge) {
    idleSummaryParts.push(shortAge);
  }
  if (!autoUpdateEnabled) {
    idleSummaryParts.push(t("common.shell.toolbar.paused"));
  }
  const idleSummaryText = idleSummaryParts.join(" · ");

  return (
    <div
      style={{ height: "max(36px, calc(var(--fs-base) + 24px))", fontSize: "var(--fs-base)" }}
      className="shrink-0 flex items-center justify-end gap-2 px-3 bg-[var(--bg-surface)]/90 border-b border-[var(--border)]"
    >
      <div ref={helpMenuRef} className="relative">
        <button
          type="button"
          data-tour-id="tour-help-entry"
          aria-label={t("onboarding.help.buttonTitle")}
          title={t("onboarding.help.buttonTitle")}
          onClick={() => setHelpMenuOpen((v) => !v)}
          className="flex items-center justify-center w-7 h-7 rounded-[2px] bg-transparent border border-transparent hover:border-[var(--border)] hover:bg-[var(--bg-hover)] text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer transition-colors"
        >
          <span className="text-[13px] font-semibold leading-none">?</span>
        </button>
        {helpMenuOpen && (
          <div className="absolute right-0 top-full mt-1 z-50 w-52 max-w-[calc(100vw-16px)] rounded-[2px] border border-[var(--border)] bg-[var(--bg-elevated)] shadow-2xl p-1 text-[12px]">
            <button
              type="button"
              onClick={() => {
                setHelpMenuOpen(false);
                startTour(0);
              }}
              className="w-full text-left px-2.5 py-1.5 rounded-[2px] hover:bg-[var(--bg-hover)] text-[var(--text-primary)] cursor-pointer"
            >
              {t("onboarding.help.replayTour")}
            </button>
            <button
              type="button"
              onClick={() => {
                setHelpMenuOpen(false);
                reopenChecklist();
              }}
              className="w-full text-left px-2.5 py-1.5 rounded-[2px] hover:bg-[var(--bg-hover)] text-[var(--text-primary)] cursor-pointer"
            >
              {t("onboarding.help.reopenChecklist")}
            </button>
            {onOpenShortcuts && (
              <button
                type="button"
                onClick={() => {
                  setHelpMenuOpen(false);
                  onOpenShortcuts();
                }}
                className="w-full text-left px-2.5 py-1.5 rounded-[2px] hover:bg-[var(--bg-hover)] text-[var(--text-primary)] cursor-pointer"
              >
                {t("onboarding.help.shortcuts")}
              </button>
            )}
            <div className="my-1 border-t border-[var(--border)]/70" />
            <button
              type="button"
              onClick={() => {
                setHelpMenuOpen(false);
                markStarred();
                void openExternalUrl(PROJECT_URLS.repo);
              }}
              className="w-full text-left px-2.5 py-1.5 rounded-[2px] hover:bg-[var(--bg-hover)] text-[var(--primary)] font-medium cursor-pointer flex items-center gap-1.5"
            >
              <RhineIcon name="star" size={12} color="var(--primary)" />
              <span>{t("onboarding.help.githubStar")}</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setHelpMenuOpen(false);
                void openExternalUrl(PROJECT_URLS.issues);
              }}
              className="w-full text-left px-2.5 py-1.5 rounded-[2px] hover:bg-[var(--bg-hover)] text-[var(--text-primary)] cursor-pointer"
            >
              {t("onboarding.help.githubIssues")}
            </button>
            {onOpenAbout && (
              <button
                type="button"
                onClick={() => {
                  setHelpMenuOpen(false);
                  onOpenAbout();
                }}
                className="w-full text-left px-2.5 py-1.5 rounded-[2px] hover:bg-[var(--bg-hover)] text-[var(--text-primary)] cursor-pointer"
              >
                {t("onboarding.help.aboutProject")}
              </button>
            )}
          </div>
        )}
      </div>

      <button
        type="button"
        data-tour-id="tour-ai-toggle"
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

      <EsiStatusCapsule />

      <div ref={syncMenuRef} className="relative">
        <button
          type="button"
          data-tour-id="tour-sync-center"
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
              className="inline-block w-2 h-2 rounded-full shrink-0"
              style={{ backgroundColor: statusDotColor }}
            />
          )}
          <span
            className={`tabular-nums whitespace-nowrap max-w-[220px] truncate ${
              !isSyncBusy && hasDomains && !allFresh ? "text-[var(--accent-yellow)]" : ""
            }`}
            style={{ fontSize: "var(--fs-sm)" }}
            title={
              isSyncBusy
                ? t("common.shell.toolbar.syncingPrefix", {
                    msg: activeSyncJob?.message || activeSyncJob?.title || t("shell.processing"),
                  })
                : idleSummaryText
            }
          >
            {isSyncBusy
              ? t("common.shell.toolbar.syncingPrefix", {
                  msg: activeSyncJob?.message || activeSyncJob?.title || t("shell.processing"),
                })
              : idleSummaryText}
          </span>
          <RhineIcon name="caret-down" size={11} />
        </button>

        {syncMenuOpen && (
          <div
            style={{ fontSize: "var(--fs-base)" }}
            className="absolute right-0 top-full mt-1 z-50 w-[390px] max-w-[calc(100vw-16px)] bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl p-2 space-y-2"
          >
            {/* 顶部操作栏 */}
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
                  disabled={Boolean(activeSyncJob?.cancelled)}
                  onClick={() => void onCancelSync()}
                  className="shrink-0 px-2 py-0.5 rounded-[2px] text-[11px] bg-[var(--accent-red)]/15 text-[var(--accent-red)] border border-[var(--accent-red)]/50 hover:bg-[var(--accent-red)]/25 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
                >
                  {activeSyncJob?.cancelled ? t("shell.stopping") : t("shell.stop")}
                </button>
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-1.5">
                <button
                  type="button"
                  onClick={() => void onRunSync("stale", false)}
                  className="px-2.5 py-1.5 rounded-[2px] bg-[var(--primary)]/15 hover:bg-[var(--primary)]/25 border border-[var(--primary)]/50 cursor-pointer flex items-center justify-center gap-1.5 transition-colors text-[var(--text-bright)] font-medium text-[12px]"
                >
                  <RhineIcon name="lightning" size={13} className="text-[var(--primary)]" />
                  <span>{t("common.shell.toolbar.syncStale")}</span>
                </button>
                <button
                  type="button"
                  onClick={() => void onRunSync("all", true)}
                  className="px-2.5 py-1.5 rounded-[2px] bg-[var(--bg-surface-light)] hover:bg-[var(--bg-hover)] border border-[var(--border)] cursor-pointer flex items-center justify-center gap-1.5 transition-colors text-[var(--text-primary)] text-[12px]"
                >
                  <RhineIcon name="arrows-clockwise" size={12} />
                  <span>{t("common.shell.toolbar.forceFull")}</span>
                </button>
              </div>
            )}

            {/* 自动同步总开关 */}
            <button
              type="button"
              onClick={onToggleAutoUpdate}
              className="w-full flex items-center justify-between px-2.5 py-1.5 rounded-[2px] border border-[var(--border)]/80 bg-[var(--bg-surface)]/70 hover:bg-[var(--bg-hover)] cursor-pointer transition-colors"
            >
              <span className="flex items-center gap-1.5 text-[12px] text-[var(--text-secondary)]">
                <RhineIcon name="clock" size={12} />
                <span>{t("common.shell.toolbar.autoSyncSwitch")}</span>
              </span>
              <span
                className={`inline-flex items-center gap-1 text-[11px] font-medium px-1.5 py-0.5 rounded-[2px] border ${
                  autoUpdateEnabled
                    ? "border-[var(--accent-green)]/50 bg-[var(--accent-green)]/10 text-[var(--accent-green)]"
                    : "border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-secondary)]"
                }`}
              >
                <span
                  className="inline-block w-1.5 h-1.5 rounded-full"
                  style={{
                    backgroundColor: autoUpdateEnabled ? "var(--accent-green)" : "var(--text-secondary)",
                  }}
                />
                {autoUpdateEnabled ? t("common.shell.toolbar.enabled") : t("common.shell.toolbar.paused")}
              </span>
            </button>

            {/* 7 个数据域紧凑行 */}
            {syncDomains.length > 0 && (
              <div className="space-y-0.5 border-t border-[var(--border)]/70 pt-1.5">
                {syncDomains.map((d) => {
                  const isFresh = getDomainFresh(d);
                  const ageText = getDomainAgeText(d, t);
                  const domainKey = String(d.key ?? d.domain ?? d.label);
                  const manualOnly = d.autoEnabled === false;
                  return (
                    <div
                      key={domainKey}
                      style={{ fontSize: "var(--fs-sm)" }}
                      className="flex items-center justify-between gap-2 px-2 py-1 rounded-[2px] hover:bg-[var(--bg-hover)]/60"
                    >
                      <div className="min-w-0 flex items-center gap-1.5">
                        <span
                          className="inline-block w-1.5 h-1.5 rounded-full shrink-0"
                          style={{
                            backgroundColor: isFresh ? "var(--accent-green)" : "var(--accent-yellow)",
                          }}
                        />
                        <span className="truncate text-[var(--text-primary)]" title={d.description || d.label}>
                          {d.label}
                        </span>
                        {manualOnly && (
                          <span className="shrink-0 px-1 py-0 text-[10px] rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-secondary)]">
                            {t("common.shell.toolbar.manualTag")}
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        <span
                          className={`tabular-nums ${
                            isFresh ? "text-[var(--accent-green)]" : "text-[var(--accent-yellow)]"
                          }`}
                        >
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

            {/* 底部通栏入口 */}
            <div className="border-t border-[var(--border)]/70 pt-1.5">
              <button
                type="button"
                onClick={onOpenSyncConfig}
                className="w-full px-2.5 py-1.5 rounded-[2px] bg-[var(--bg-surface-light)] hover:bg-[var(--bg-hover)] border border-[var(--border)] hover:border-[var(--primary)]/50 cursor-pointer flex items-center justify-center gap-1.5 text-[12px] text-[var(--text-primary)] transition-colors"
              >
                <RhineIcon name="gear-six" size={13} />
                <span>{t("common.shell.toolbar.customizeSync")}</span>
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
