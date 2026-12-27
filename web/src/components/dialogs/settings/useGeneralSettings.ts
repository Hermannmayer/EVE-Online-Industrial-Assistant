/**
 * 系统设置对话框「常规」分组的状态与保存逻辑。
 */

import { useEffect, useState } from "react";
import {
  applyAppLanguage,
  getStoredLanguagePreference,
  type LanguagePreference,
} from "../../../i18n";
import { apiGet, apiSend } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";

export interface UpdateCheckResult {
  has_update?: boolean;
  current_version?: string;
  latest_version?: string;
  release_notes?: string;
  release_url?: string;
  download_url?: string;
  published_at?: string;
  error?: string;
}

interface UpdateStatusResult {
  current_version?: string;
  status?: string;
  progress?: number;
  downloaded_path?: string;
  path?: string;
  message?: string;
  error?: string;
}

function resolveSavedLanguagePref(raw: unknown): LanguagePreference {
  if (raw === "auto" || raw === "zh-CN" || raw === "en-US") return raw;
  return getStoredLanguagePreference();
}

export function useGeneralSettings(open: boolean, initialTab: number) {
  const fontSize = useShellStore((s) => s.fontSize);
  const autoUpdateEnabled = useShellStore((s) => s.autoUpdateEnabled);
  const updateInterval = useShellStore((s) => s.updateInterval);
  const setFontSize = useShellStore((s) => s.setFontSize);
  const pushToast = useShellStore((s) => s.pushToast);
  const settingsRaw = useShellStore((s) => s.settingsRaw);

  const savedLanguagePref = resolveSavedLanguagePref(settingsRaw.language);
  const savedAutoUpdateCheck = settingsRaw.update_check_enabled !== false;
  const savedUpdateMirror = typeof settingsRaw.update_mirror_prefix === "string" ? settingsRaw.update_mirror_prefix : "";

  const [intervalDraft, setIntervalDraft] = useState(updateInterval);
  const [fontDraft, setFontDraft] = useState(fontSize);
  const [autoDraft, setAutoDraft] = useState(autoUpdateEnabled);
  const [languagePref, setLanguagePref] = useState<LanguagePreference>(savedLanguagePref);
  const [autoUpdateCheckDraft, setAutoUpdateCheckDraft] = useState(savedAutoUpdateCheck);
  const [updateMirrorDraft, setUpdateMirrorDraft] = useState(savedUpdateMirror);
  const [aboutVisible, setAboutVisible] = useState(false);

  const [currentVersion, setCurrentVersion] = useState<string>(
    typeof settingsRaw.app_version === "string" ? settingsRaw.app_version : ""
  );
  const [checkingUpdate, setCheckingUpdate] = useState(false);
  const [updateInfo, setUpdateInfo] = useState<UpdateCheckResult | null>(null);
  const [downloadingUpdate, setDownloadingUpdate] = useState(false);
  const [downloadProgress, setDownloadProgress] = useState<number | null>(null);
  const [downloadMessage, setDownloadMessage] = useState("");
  const [downloadedPath, setDownloadedPath] = useState("");

  const generalDirty =
    intervalDraft !== updateInterval ||
    fontDraft !== fontSize ||
    autoDraft !== autoUpdateEnabled ||
    languagePref !== savedLanguagePref ||
    autoUpdateCheckDraft !== savedAutoUpdateCheck ||
    updateMirrorDraft.trim() !== savedUpdateMirror.trim();

  useEffect(() => {
    if (!open) return;
    setAboutVisible(false);
    setIntervalDraft(updateInterval);
    setFontDraft(fontSize);
    setAutoDraft(autoUpdateEnabled);
    const raw = useShellStore.getState().settingsRaw;
    setLanguagePref(resolveSavedLanguagePref(raw.language));
    setAutoUpdateCheckDraft(raw.update_check_enabled !== false);
    setUpdateMirrorDraft(typeof raw.update_mirror_prefix === "string" ? raw.update_mirror_prefix : "");
    if (typeof raw.app_version === "string" && raw.app_version) {
      setCurrentVersion(raw.app_version);
    } else {
      void apiGet<UpdateStatusResult>("/api/system/update/download/status")
        .then((res) => {
          if (res?.current_version) setCurrentVersion(res.current_version);
          if (typeof res?.progress === "number") setDownloadProgress(res.progress);
          const p = res?.downloaded_path || res?.path;
          if (p) setDownloadedPath(p);
        })
        .catch(() => {});
    }
  }, [open, initialTab]);

  const applyGeneral = async () => {
    const mirror = updateMirrorDraft.trim();
    setFontSize(fontDraft);
    applyAppLanguage(languagePref);
    await apiSend("PATCH", "/api/system/settings", {
      auto_update_enabled: autoDraft,
      update_interval: intervalDraft,
      font_size: fontDraft,
      language: languagePref,
      update_check_enabled: autoUpdateCheckDraft,
      update_mirror_prefix: mirror,
    });
    useShellStore.setState((st) => ({
      autoUpdateEnabled: autoDraft,
      updateInterval: intervalDraft,
      settingsRaw: {
        ...st.settingsRaw,
        auto_update_enabled: autoDraft,
        update_interval: intervalDraft,
        font_size: fontDraft,
        language: languagePref,
        update_check_enabled: autoUpdateCheckDraft,
        update_mirror_prefix: mirror,
      },
    }));
  };

  const checkForUpdates = async () => {
    if (checkingUpdate) return;
    setCheckingUpdate(true);
    setDownloadMessage("");
    try {
      const mirror = updateMirrorDraft.trim();
      const qs = new URLSearchParams({ force: "true" });
      if (mirror) qs.set("mirror", mirror);
      const res = await apiGet<UpdateCheckResult>(`/api/system/update/check?${qs.toString()}`);
      setUpdateInfo(res);
      if (res?.current_version) setCurrentVersion(res.current_version);
      if (res?.has_update && res.latest_version) {
        pushToast("发现新版本", `最新版本 ${res.latest_version}`, "info");
      } else {
        pushToast("已是最新版本", res?.current_version ? `当前版本 ${res.current_version}` : "未检测到新版本", "success");
      }
    } catch (err) {
      pushToast("检查更新失败", String(err), "error");
    } finally {
      setCheckingUpdate(false);
    }
  };

  const startDownloadUpdate = async () => {
    if (downloadingUpdate) return;
    setDownloadingUpdate(true);
    setDownloadProgress(0);
    setDownloadMessage("正在请求下载更新...");
    try {
      const res = await apiSend<UpdateStatusResult & { ok?: boolean }>("POST", "/api/system/update/download", {
        mirror: updateMirrorDraft.trim() || undefined,
        download_url: updateInfo?.download_url || undefined,
        version: updateInfo?.latest_version || undefined,
      });
      if (res?.ok === false) {
        setDownloadMessage(res.error || res.message || "下载失败");
        pushToast("下载更新失败", res.error || res.message || "请重试或手动打开 Release 页面", "error");
        setDownloadingUpdate(false);
        return;
      }
      if (typeof res?.progress === "number") {
        setDownloadProgress(Math.max(0, Math.min(100, Math.round(res.progress))));
      } else {
        setDownloadProgress(100);
      }
      const p = res?.downloaded_path || res?.path || "";
      if (p) setDownloadedPath(p);
      setDownloadMessage(res?.message || (p ? `已下载至 ${p}` : "下载任务已启动/完成"));
      pushToast("更新下载", res?.message || "已完成下载", "success");
    } catch (err) {
      setDownloadMessage(String(err));
      pushToast("下载更新失败", String(err), "error");
    } finally {
      setDownloadingUpdate(false);
    }
  };

  const openUpdateDir = async () => {
    try {
      await apiSend("POST", "/api/system/update/open-dir");
    } catch (err) {
      pushToast("打开目录失败", String(err), "error");
    }
  };

  return {
    generalDirty,
    intervalDraft,
    setIntervalDraft,
    fontDraft,
    setFontDraft,
    autoDraft,
    setAutoDraft,
    languagePref,
    setLanguagePref,
    autoUpdateCheckDraft,
    setAutoUpdateCheckDraft,
    updateMirrorDraft,
    setUpdateMirrorDraft,
    currentVersion,
    checkingUpdate,
    updateInfo,
    downloadingUpdate,
    downloadProgress,
    downloadMessage,
    downloadedPath,
    checkForUpdates,
    startDownloadUpdate,
    openUpdateDir,
    aboutVisible,
    setAboutVisible,
    applyGeneral,
  };
}

export type GeneralSettingsController = ReturnType<typeof useGeneralSettings>;
