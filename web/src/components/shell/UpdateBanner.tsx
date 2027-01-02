/**
 * 主壳层顶部自动更新提示条：启动后按 12h 节流检查更新，发现新版本时提供下载、查看与忽略操作。
 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import i18n from "../../i18n";
import { apiGet, apiSend } from "../../lib/api";
import { getDesktopApi, openExternalUrl } from "../../lib/desktop";
import { PROJECT_URLS } from "../../lib/projectMeta";
import { markStarred } from "../../lib/starNudge";
import { useShellStore } from "../../stores/useShellStore";
import { RhineButton } from "../ui/RhineControls";
import { RhineIcon } from "../ui/RhineIcon";
import { ReleaseNotesView } from "./ReleaseNotesView";

const LAST_CHECK_KEY = "eve_update_last_check_ts";
const DISMISSED_VERSION_KEY = "eve_update_dismissed_version";
const CHECK_INTERVAL_MS = 12 * 60 * 60 * 1000;

export interface UpdateCheckResponse {
  has_update?: boolean;
  current_version?: string;
  latest_version?: string;
  release_notes?: string;
  release_url?: string;
  download_url?: string;
  published_at?: string;
  already_downloaded?: boolean;
  silent_install_allowed?: boolean;
  error?: string;
}

interface UpdateDownloadResponse {
  ok?: boolean;
  mode?: string;
  status?: string;
  path?: string;
  file_path?: string;
  dir?: string;
  progress?: number;
  progress_pct?: number;
  downloaded_bytes?: number;
  total_bytes?: number;
  speed_bps?: number;
  eta_seconds?: number | null;
  resumed?: boolean;
  already_downloaded?: boolean;
  cancelled?: boolean;
  mirror_label?: string;
  attempt?: number;
  total_attempts?: number;
  sha256_verified?: boolean | null;
  silent_install_allowed?: boolean;
  silent_blocked?: boolean;
  message?: string;
  error?: string;
  unverified?: boolean;
}

function formatUpdateBytes(bytes: number | undefined): string {
  if (typeof bytes !== "number" || !Number.isFinite(bytes) || bytes <= 0) return "";
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  if (bytes >= 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${Math.round(bytes)} B`;
}

function formatUpdateSpeed(bps: number | undefined): string {
  if (typeof bps !== "number" || !Number.isFinite(bps) || bps <= 0) return "";
  if (bps >= 1024 * 1024) return `${(bps / (1024 * 1024)).toFixed(2)} MB/s`;
  return `${Math.round(bps / 1024)} KB/s`;
}

function formatUpdateEta(seconds: number | null | undefined): string {
  if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds <= 0) return "";
  const s = Math.max(1, Math.round(seconds));
  if (s >= 60) {
    const mins = Math.floor(s / 60);
    const rem = s % 60;
    return `${mins}m${rem > 0 ? ` ${rem}s` : ""}`;
  }
  return `${s}s`;
}

function readStorage(key: string): string {
  try {
    return window.localStorage.getItem(key) || "";
  } catch {
    return "";
  }
}

function writeStorage(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // 忽略隐私模式或配额异常
  }
}

export const UpdateBanner: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const autoUpdateCheck = useShellStore((s) => s.settingsRaw.update_check_enabled);
  const updateMirror = useShellStore((s) =>
    typeof s.settingsRaw.update_mirror_prefix === "string" ? s.settingsRaw.update_mirror_prefix : ""
  );

  const [info, setInfo] = useState<UpdateCheckResponse | null>(null);
  const [hidden, setHidden] = useState(false);
  const [notesExpanded, setNotesExpanded] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [downloaded, setDownloaded] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [mirrorLabel, setMirrorLabel] = useState("");
  const [speedText, setSpeedText] = useState("");
  const [transferText, setTransferText] = useState("");
  const [resumed, setResumed] = useState(false);
  const [autoInstallAfterDownload, setAutoInstallAfterDownload] = useState(false);
  const [autoInstallCountdown, setAutoInstallCountdown] = useState<number | null>(null);
  const pollTimerRef = useRef<number | null>(null);
  const countdownTimerRef = useRef<number | null>(null);
  const countdownDeadlineRef = useRef<number>(0);
  const autoInstallRef = useRef<boolean>(false);

  useEffect(() => {
    autoInstallRef.current = autoInstallAfterDownload;
  }, [autoInstallAfterDownload]);

  const stopPolling = useCallback(() => {
    if (pollTimerRef.current !== null) {
      window.clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  const stopCountdown = useCallback(() => {
    if (countdownTimerRef.current !== null) {
      window.clearInterval(countdownTimerRef.current);
      countdownTimerRef.current = null;
    }
    countdownDeadlineRef.current = 0;
    setAutoInstallCountdown(null);
  }, []);

  useEffect(
    () => () => {
      stopPolling();
      stopCountdown();
    },
    [stopCountdown, stopPolling]
  );

  const launchInstaller = useCallback(async () => {
    try {
      const res = await apiSend<UpdateDownloadResponse>("POST", "/api/system/update/open-installer", {
        silent: true,
      });
      if ((res?.unverified || res?.silent_blocked) && res.message) {
        pushToast(i18n.t("common.shell.update.securityTipTitle"), res.message, "warning");
        return;
      }
      if (res?.ok && res.mode === "installer") {
        const bridge = getDesktopApi();
        if (bridge?.window_close) {
          pushToast(
            i18n.t("common.shell.installerLaunchingTitle"),
            res.message || i18n.t("common.shell.installerLaunchingMessage"),
            "info"
          );
          window.setTimeout(() => {
            void bridge.window_close?.();
          }, 600);
        }
      }
    } catch (err) {
      pushToast(i18n.t("common.shell.update.openInstallerFailedTitle"), String(err), "error");
    }
  }, [pushToast]);

  const startAutoInstallCountdown = useCallback(() => {
    stopCountdown();
    countdownDeadlineRef.current = Date.now() + 3000;
    setAutoInstallCountdown(3);
    countdownTimerRef.current = window.setInterval(() => {
      if (document.hidden) return;
      const remainingMs = countdownDeadlineRef.current - Date.now();
      if (remainingMs <= 0) {
        stopCountdown();
        void launchInstaller();
        return;
      }
      setAutoInstallCountdown(Math.ceil(remainingMs / 1000));
    }, 250);
  }, [launchInstaller, stopCountdown]);

  const startPollingStatus = useCallback(() => {
    stopPolling();
    const pollOnce = () => {
      void apiGet<UpdateDownloadResponse>("/api/system/update/download/status")
        .then((st) => {
          const pct = typeof st?.progress_pct === "number" ? st.progress_pct : st?.progress;
          if (typeof pct === "number") {
            setProgress(Math.max(0, Math.min(100, Math.round(pct))));
          }
          if (st?.mirror_label) {
            const suffix =
              st.attempt && st.total_attempts ? ` (${st.attempt}/${st.total_attempts})` : "";
            setMirrorLabel(`${st.mirror_label}${suffix}`);
          }
          setResumed(Boolean(st?.resumed));
          const dlText = formatUpdateBytes(st?.downloaded_bytes);
          const totalText = formatUpdateBytes(st?.total_bytes);
          setTransferText(dlText && totalText ? `${dlText}/${totalText}` : dlText);
          const spd = formatUpdateSpeed(st?.speed_bps);
          const eta = formatUpdateEta(st?.eta_seconds);
          setSpeedText(
            [spd, eta ? i18n.t("common.shell.updateEtaRemaining", { eta }) : ""]
              .filter(Boolean)
              .join(" · ")
          );

          if (st?.status === "completed") {
            stopPolling();
            setDownloading(false);
            setDownloaded(true);
            setProgress(100);
            setSpeedText("");
            const verifiedHint =
              st.sha256_verified === true
                ? i18n.t("common.shell.update.shaVerified")
                : st.sha256_verified === false
                  ? i18n.t("common.shell.update.shaFailed")
                  : i18n.t("common.shell.update.shaMissing");
            pushToast(
              i18n.t("common.shell.update.downloadCompletedTitle"),
              `${st.mirror_label || i18n.t("common.shell.update.defaultMirror")} · ${verifiedHint}`,
              "success"
            );
            const allowSilent = st.silent_install_allowed !== false && info?.silent_install_allowed !== false;
            if (autoInstallRef.current && st.sha256_verified === true && allowSilent) {
              startAutoInstallCountdown();
            } else if (autoInstallRef.current && !allowSilent) {
              pushToast(
                i18n.t("common.shell.update.securityTipTitle"),
                i18n.t("common.shell.update.silentBlockedManualHint"),
                "warning"
              );
            }
          } else if (st?.status === "cancelled") {
            stopPolling();
            stopCountdown();
            setDownloading(false);
            setDownloaded(false);
            setSpeedText("");
          } else if (st?.status === "failed") {
            stopPolling();
            stopCountdown();
            setDownloading(false);
            setDownloaded(false);
            setSpeedText("");
            pushToast(
              i18n.t("common.shell.update.downloadFailedTitle"),
              st.error || i18n.t("common.shell.update.allMirrorsFailed"),
              "error"
            );
          }
        })
        .catch(() => {
          // 瞬时轮询异常不中断任务
        });
    };
    pollOnce();
    pollTimerRef.current = window.setInterval(() => {
      if (document.hidden) return;
      pollOnce();
    }, 600);
  }, [info?.silent_install_allowed, pushToast, startAutoInstallCountdown, stopCountdown, stopPolling]);

  useEffect(() => {
    if (autoUpdateCheck === false) return;
    const now = Date.now();
    const lastTs = Number(readStorage(LAST_CHECK_KEY) || "0");
    if (Number.isFinite(lastTs) && lastTs > 0 && now - lastTs < CHECK_INTERVAL_MS) {
      return;
    }

    let cancelled = false;
    const timer = window.setTimeout(() => {
      const params = updateMirror.trim()
        ? `?mirror=${encodeURIComponent(updateMirror.trim())}`
        : "";
      void apiGet<UpdateCheckResponse>(`/api/system/update/check${params}`)
        .then((res) => {
          writeStorage(LAST_CHECK_KEY, String(Date.now()));
          if (cancelled || !res?.has_update || !res.latest_version) return;
          const dismissed = readStorage(DISMISSED_VERSION_KEY);
          if (dismissed && dismissed === res.latest_version) return;
          setInfo(res);
          if (res.already_downloaded) {
            setDownloaded(true);
            setProgress(100);
            setMirrorLabel(i18n.t("common.shell.updateReadyLocal"));
          }
        })
        .catch(() => {
          // 后台静默检查失败不打扰用户
        });
    }, 1500);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [autoUpdateCheck, updateMirror]);

  if (!info || !info.has_update || hidden) return null;

  const latestVersion = info.latest_version || "";
  const currentVersion = info.current_version || "";
  const summary = String(info.release_notes || "")
    .replace(/\r?\n+/g, " ")
    .replace(/^#+\s*/g, "")
    .trim();

  const handleDownload = async () => {
    if (downloading) return;
    stopCountdown();
    setDownloading(true);
    setDownloaded(false);
    setProgress(0);
    setMirrorLabel("");
    setSpeedText("");
    setTransferText("");
    setResumed(false);
    try {
      const res = await apiSend<UpdateDownloadResponse>("POST", "/api/system/update/download", {
        mirror: updateMirror.trim() || undefined,
        download_url: info.download_url || undefined,
        version: latestVersion || undefined,
      });
      if (res?.ok === false) {
        setDownloading(false);
        pushToast(
          i18n.t("common.shell.update.downloadFailedTitle"),
          res.error || res.message || i18n.t("common.shell.update.manualDownloadHint"),
          "error"
        );
        return;
      }
      if (res?.mirror_label) {
        const suffix =
          res.attempt && res.total_attempts ? ` (${res.attempt}/${res.total_attempts})` : "";
        setMirrorLabel(`${res.mirror_label}${suffix}`);
      }
      if (res?.status === "completed" && res.already_downloaded) {
        setDownloading(false);
        setDownloaded(true);
        setProgress(100);
        const allowSilent = res.silent_install_allowed !== false && info.silent_install_allowed !== false;
        if (autoInstallRef.current && res.sha256_verified === true && allowSilent) {
          startAutoInstallCountdown();
        } else if (autoInstallRef.current && !allowSilent) {
          pushToast(
            i18n.t("common.shell.update.securityTipTitle"),
            i18n.t("common.shell.update.silentBlockedManualHint"),
            "warning"
          );
        }
        return;
      }
      startPollingStatus();
    } catch (err) {
      setDownloading(false);
      pushToast(i18n.t("common.shell.update.downloadFailedTitle"), String(err), "error");
    }
  };

  const handleCancelDownload = async () => {
    try {
      await apiSend<UpdateDownloadResponse>("POST", "/api/system/update/download/cancel");
      stopPolling();
      stopCountdown();
      setDownloading(false);
      setSpeedText("");
      pushToast(
        i18n.t("common.shell.updateCancelledTitle"),
        i18n.t("common.shell.updateCancelledMessage"),
        "info"
      );
    } catch (err) {
      pushToast(i18n.t("common.shell.stopFailed"), String(err), "error");
    }
  };

  const handleOpenInstaller = async () => {
    stopCountdown();
    await launchInstaller();
  };

  const handleOpenDir = async () => {
    try {
      await apiSend("POST", "/api/system/update/open-dir");
    } catch (err) {
      pushToast(i18n.t("common.shell.update.openDirFailedTitle"), String(err), "error");
    }
  };

  const handleOpenRelease = () => {
    if (!info.release_url || !/^https:\/\//i.test(info.release_url)) return;
    void openExternalUrl(info.release_url);
  };

  const handleDismiss = () => {
    if (latestVersion) writeStorage(DISMISSED_VERSION_KEY, latestVersion);
    setHidden(true);
  };

  return (
    <div className="shrink-0 z-20 flex flex-col bg-[var(--bg-surface-light)] border-b border-[var(--primary)]/50 text-[12px]">
      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5 px-3 py-1.5">
        <RhineIcon name="arrows-clockwise" size={14} color="var(--primary)" />
        <span className="shrink-0 font-semibold text-[var(--text-bright)] tabular-nums">
          {i18n.t("common.shell.update.newVersionAvailable", { version: latestVersion })}
        </span>
        {currentVersion && (
          <span className="shrink-0 text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
            {i18n.t("common.shell.update.currentVersion", { version: currentVersion })}
          </span>
        )}
        {summary && (
          <span
            className="flex-1 min-w-0 truncate text-[var(--text-secondary)]"
            title={info.release_notes || summary}
          >
            {summary}
          </span>
        )}
        {!summary && <span className="flex-1" />}
        {(progress !== null || mirrorLabel || speedText || transferText) && (
          <span className="shrink-0 text-[var(--primary)] tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
            {[
              mirrorLabel,
              resumed ? i18n.t("common.shell.updateResumedTag") : "",
              progress !== null ? `${progress}%` : "",
              transferText,
              speedText,
            ]
              .filter(Boolean)
              .join(" · ")}
          </span>
        )}
        <div className="shrink-0 flex flex-wrap items-center gap-1.5">
          {info.release_notes && (
            <RhineButton size="compact" variant="ghost" onClick={() => setNotesExpanded((v) => !v)}>
              {notesExpanded ? i18n.t("common.shell.updateHideNotes") : i18n.t("common.shell.updateShowNotes")}
            </RhineButton>
          )}
          {!downloaded ? (
            <>
              <label className="flex items-center gap-1 text-[var(--text-secondary)] cursor-pointer select-none px-1" style={{ fontSize: "var(--fs-xs)" }}>
                <input
                  type="checkbox"
                  checked={autoInstallAfterDownload}
                  onChange={(e) => setAutoInstallAfterDownload(e.target.checked)}
                  className="accent-[var(--primary)]"
                />
                {i18n.t("common.shell.updateAutoInstallLabel")}
              </label>
              <RhineButton size="compact" variant="primary" disabled={downloading} onClick={() => void handleDownload()}>
                {downloading
                  ? i18n.t("common.shell.update.downloading")
                  : i18n.t("common.shell.update.oneClickDownload")}
              </RhineButton>
              {downloading && (
                <RhineButton size="compact" variant="ghost" onClick={() => void handleCancelDownload()}>
                  {i18n.t("common.shell.updateCancelDownload")}
                </RhineButton>
              )}
            </>
          ) : (
            <>
              {autoInstallCountdown !== null && (
                <>
                  <span className="text-[var(--primary)] tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
                    {i18n.t("common.shell.updateAutoInstallCountdown", { seconds: autoInstallCountdown })}
                  </span>
                  <RhineButton size="compact" variant="ghost" onClick={stopCountdown}>
                    {i18n.t("common.shell.updateCancelAutoInstall")}
                  </RhineButton>
                </>
              )}
              <RhineButton size="compact" variant="primary" onClick={() => void handleOpenInstaller()}>
                {i18n.t("common.shell.updateInstallAndRestart")}
              </RhineButton>
              <RhineButton size="compact" onClick={() => void handleOpenDir()}>
                {i18n.t("common.shell.updateOpenInstallerDir")}
              </RhineButton>
            </>
          )}
          {info.release_url && /^https:\/\//i.test(info.release_url) && (
            <RhineButton size="compact" onClick={handleOpenRelease}>
              {i18n.t("common.shell.update.openReleasePage")}
            </RhineButton>
          )}
          <RhineButton size="compact" variant="ghost" onClick={handleDismiss}>
            {i18n.t("common.shell.update.ignoreVersion")}
          </RhineButton>
          <button
            type="button"
            title={i18n.t("common.shell.update.closeTemporarily")}
            onClick={() => setHidden(true)}
            className="w-5 h-5 flex items-center justify-center rounded-[2px] text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:bg-[var(--bg-hover)] cursor-pointer"
          >
            ×
          </button>
        </div>
      </div>
      {notesExpanded && info.release_notes && (
        <div className="px-3 py-2 border-t border-[var(--border)]/60 bg-[var(--bg-surface)] space-y-2">
          <ReleaseNotesView notes={info.release_notes} maxHeightClass="max-h-56" />
          <div className="flex items-center justify-between gap-2 pt-1.5 border-t border-[var(--border)]/50 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
            <span>{i18n.t("common.shell.update.starHint")}</span>
            <RhineButton
              size="compact"
              variant="ghost"
              onClick={() => {
                markStarred();
                void openExternalUrl(PROJECT_URLS.repo);
              }}
            >
              <RhineIcon name="star" size={12} color="var(--primary)" />
              <span>{i18n.t("common.shell.update.starAction")}</span>
            </RhineButton>
          </div>
        </div>
      )}
    </div>
  );
};
