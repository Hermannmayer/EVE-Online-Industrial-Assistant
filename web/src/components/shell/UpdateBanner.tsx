/**
 * 主壳层顶部自动更新提示条：启动后按 12h 节流检查更新，发现新版本时提供下载、查看与忽略操作。
 */

import React, { useEffect, useState } from "react";
import { apiGet, apiSend } from "../../lib/api";
import { useShellStore } from "../../stores/useShellStore";
import { RhineButton } from "../ui/RhineControls";
import { RhineIcon } from "../ui/RhineIcon";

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
  status?: string;
  path?: string;
  file_path?: string;
  dir?: string;
  progress?: number;
  progress_pct?: number;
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
  const [downloading, setDownloading] = useState(false);
  const [downloaded, setDownloaded] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);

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
    setProgress(null);
    try {
      const res = await apiSend<UpdateDownloadResponse>("POST", "/api/system/update/download", {
        mirror: updateMirror.trim() || undefined,
        download_url: info.download_url || undefined,
        version: latestVersion || undefined,
      });
      const pct = typeof res?.progress === "number" ? res.progress : res?.progress_pct;
      if (typeof pct === "number") {
        setProgress(Math.max(0, Math.min(100, Math.round(pct))));
      }
      if (res?.ok === false) {
        pushToast("下载更新失败", res.error || res.message || "请尝试打开 Release 页面手动下载", "error");
      } else {
        setDownloaded(true);
        pushToast("更新已开始/完成下载", res?.message || res?.path || res?.file_path || `新版本 ${latestVersion}`, "success");
      }
    } catch (err) {
      pushToast("下载更新失败", String(err), "error");
    } finally {
      setDownloading(false);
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
    <div className="shrink-0 z-20 flex items-center gap-2.5 px-3 py-1.5 bg-[var(--bg-surface-light)] border-b border-[var(--primary)]/50 text-[12px]">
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
      {progress !== null && (
        <span className="shrink-0 text-[var(--primary)] tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
          {progress}%
        </span>
      )}
      <div className="shrink-0 flex items-center gap-1.5">
        {!downloaded ? (
          <RhineButton size="compact" variant="primary" disabled={downloading} onClick={() => void handleDownload()}>
            {downloading ? "下载中..." : "一键下载"}
          </RhineButton>
        ) : (
          <RhineButton size="compact" variant="primary" onClick={() => void handleOpenDir()}>
            打开目录
          </RhineButton>
        )}
        {info.release_url && (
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
  );
};
