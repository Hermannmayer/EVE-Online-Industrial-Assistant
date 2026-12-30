/**
 * 主壳层顶部自动更新提示条：启动后按 12h 节流检查更新，发现新版本时提供下载、查看与忽略操作。
 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import i18n from "../../i18n";
import { apiGet, apiSend } from "../../lib/api";
import { getDesktopApi } from "../../lib/desktop";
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
  mirror_label?: string;
  attempt?: number;
  total_attempts?: number;
  sha256_verified?: boolean | null;
  message?: string;
  error?: string;
  unverified?: boolean;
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
  const pollTimerRef = useRef<number | null>(null);

  const stopPolling = useCallback(() => {
    if (pollTimerRef.current !== null) {
      window.clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  useEffect(() => () => stopPolling(), [stopPolling]);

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
          if (st?.status === "completed") {
            stopPolling();
            setDownloading(false);
            setDownloaded(true);
            setProgress(100);
            const verifiedHint = st.sha256_verified === true ? "SHA-256 校验通过" : st.sha256_verified === false ? "SHA-256 校验失败，请谨慎安装" : "Release 未提供 SHA-256";
            pushToast(
              "更新下载完成",
              `${st.mirror_label || "默认线路"} · ${verifiedHint}`,
              "success"
            );
          } else if (st?.status === "failed") {
            stopPolling();
            setDownloading(false);
            setDownloaded(false);
            pushToast(
              "下载更新失败",
              st.error || "所有下载线路均失败，请打开 Release 页面手动下载",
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
  }, [pushToast, stopPolling]);

  useEffect(() => {
    if (autoUpdateCheck === false) return;
    const now = Date.now();
    const lastTs = Number(readStorage(LAST_CHECK_KEY) || "0");
    if (Number.isFinite(lastTs) && lastTs > 0 && now - lastTs < CHECK_INTERVAL_MS) {
      return;
    }

    let cancelled = false;
    const timer = window.setTimeout(() => {
      writeStorage(LAST_CHECK_KEY, String(Date.now()));
      const params = updateMirror.trim()
        ? `?mirror=${encodeURIComponent(updateMirror.trim())}`
        : "";
      void apiGet<UpdateCheckResponse>(`/api/system/update/check${params}`)
        .then((res) => {
          if (cancelled || !res?.has_update || !res.latest_version) return;
          const dismissed = readStorage(DISMISSED_VERSION_KEY);
          if (dismissed && dismissed === res.latest_version) return;
          setInfo(res);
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
    setDownloading(true);
    setDownloaded(false);
    setProgress(0);
    setMirrorLabel("");
    try {
      const res = await apiSend<UpdateDownloadResponse>("POST", "/api/system/update/download", {
        mirror: updateMirror.trim() || undefined,
        download_url: info.download_url || undefined,
        version: latestVersion || undefined,
      });
      if (res?.ok === false) {
        setDownloading(false);
        pushToast("下载更新失败", res.error || res.message || "请尝试打开 Release 页面手动下载", "error");
        return;
      }
      if (res?.mirror_label) {
        const suffix =
          res.attempt && res.total_attempts ? ` (${res.attempt}/${res.total_attempts})` : "";
        setMirrorLabel(`${res.mirror_label}${suffix}`);
      }
      startPollingStatus();
    } catch (err) {
      setDownloading(false);
      pushToast("下载更新失败", String(err), "error");
    }
  };

  const handleOpenInstaller = async () => {
    try {
      const res = await apiSend<UpdateDownloadResponse>("POST", "/api/system/update/open-installer", {
        silent: true,
      });
      if (res?.unverified && res.message) {
        pushToast("安全提示", res.message, "warning");
        return;
      }
      if (res?.ok && res.mode === "installer") {
        const bridge = getDesktopApi();
        if (bridge?.window_close) {
          pushToast(
            i18n.t("common.shell.installerLaunchingTitle"),
            i18n.t("common.shell.installerLaunchingMessage"),
            "info"
          );
          window.setTimeout(() => {
            void bridge.window_close?.();
          }, 600);
        }
      }
    } catch (err) {
      pushToast("打开安装包失败", String(err), "error");
    }
  };

  const handleOpenDir = async () => {
    try {
      await apiSend("POST", "/api/system/update/open-dir");
    } catch (err) {
      pushToast("打开目录失败", String(err), "error");
    }
  };

  const handleOpenRelease = () => {
    if (!info.release_url || !/^https:\/\//i.test(info.release_url)) return;
    window.open(info.release_url, "_blank", "noopener,noreferrer");
  };

  const handleDismiss = () => {
    if (latestVersion) writeStorage(DISMISSED_VERSION_KEY, latestVersion);
    setHidden(true);
  };

  return (
    <div className="shrink-0 z-20 flex flex-col bg-[var(--bg-surface-light)] border-b border-[var(--primary)]/50 text-[12px]">
      <div className="flex items-center gap-2.5 px-3 py-1.5">
        <RhineIcon name="arrows-clockwise" size={14} color="var(--primary)" />
        <span className="shrink-0 font-semibold text-[var(--text-bright)] tabular-nums">
          发现新版本 {latestVersion}
        </span>
        {currentVersion && (
          <span className="shrink-0 text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
            当前 {currentVersion}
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
        {(progress !== null || mirrorLabel) && (
          <span className="shrink-0 text-[var(--primary)] tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
            {[mirrorLabel, progress !== null ? `${progress}%` : ""].filter(Boolean).join(" · ")}
          </span>
        )}
        <div className="shrink-0 flex items-center gap-1.5">
          {info.release_notes && (
            <RhineButton size="compact" variant="ghost" onClick={() => setNotesExpanded((v) => !v)}>
              {notesExpanded ? i18n.t("common.shell.updateHideNotes") : i18n.t("common.shell.updateShowNotes")}
            </RhineButton>
          )}
          {!downloaded ? (
            <RhineButton size="compact" variant="primary" disabled={downloading} onClick={() => void handleDownload()}>
              {downloading ? "下载中..." : "一键下载"}
            </RhineButton>
          ) : (
            <>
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
              打开 Release 页
            </RhineButton>
          )}
          <RhineButton size="compact" variant="ghost" onClick={handleDismiss}>
            忽略此版本
          </RhineButton>
          <button
            type="button"
            title="暂时关闭"
            onClick={() => setHidden(true)}
            className="w-5 h-5 flex items-center justify-center rounded-[2px] text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:bg-[var(--bg-hover)] cursor-pointer"
          >
            ×
          </button>
        </div>
      </div>
      {notesExpanded && info.release_notes && (
        <div className="px-3 py-2 border-t border-[var(--border)]/60 bg-[var(--bg-surface)]">
          <ReleaseNotesView notes={info.release_notes} maxHeightClass="max-h-56" />
        </div>
      )}
    </div>
  );
};
