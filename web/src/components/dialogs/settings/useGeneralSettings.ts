/**
 * 系统设置对话框「常规」分组的状态与保存逻辑。
 */

import { useCallback, useEffect, useRef, useState } from "react";
import i18n, {
  applyAppLanguage,
  getStoredLanguagePreference,
  type LanguagePreference,
} from "../../../i18n";
import { apiGet, apiSend } from "../../../lib/api";
import { getAppraisalHotkeyStatus, getDesktopApi, setAppraisalHotkey, type HotkeyStatusResult } from "../../../lib/desktop";
import { useShellStore } from "../../../stores/useShellStore";

export interface UpdateCheckResult {
  has_update?: boolean;
  current_version?: string;
  latest_version?: string;
  release_notes?: string;
  release_url?: string;
  download_url?: string;
  published_at?: string;
  already_downloaded?: boolean;
  error?: string;
}

interface UpdateStatusResult {
  ok?: boolean;
  mode?: string;
  current_version?: string;
  status?: string;
  progress?: number;
  progress_pct?: number;
  speed_bps?: number;
  eta_seconds?: number | null;
  resumed?: boolean;
  already_downloaded?: boolean;
  cancelled?: boolean;
  downloaded_path?: string;
  file_path?: string;
  path?: string;
  mirror_label?: string;
  attempt?: number;
  total_attempts?: number;
  sha256_verified?: boolean | null;
  unverified?: boolean;
  message?: string;
  error?: string;
}

export type CloseActionPref = "ask" | "tray" | "exit";

export function resolveCloseActionPref(raw: unknown): CloseActionPref {
  if (raw === "tray" || raw === "exit") return raw;
  return "ask";
}

function resolveSavedLanguagePref(raw: unknown): LanguagePreference {
  if (raw === "auto" || raw === "zh-CN" || raw === "en-US") return raw;
  return getStoredLanguagePreference();
}

export function useGeneralSettings(open: boolean, initialTab: number) {
  const fontSize = useShellStore((s) => s.fontSize);
  const autoUpdateEnabled = useShellStore((s) => s.autoUpdateEnabled);
  const updateInterval = useShellStore((s) => s.updateInterval);
  const pushToast = useShellStore((s) => s.pushToast);
  const settingsRaw = useShellStore((s) => s.settingsRaw);

  const savedLanguagePref = resolveSavedLanguagePref(settingsRaw.language);
  const savedAutoUpdateCheck = settingsRaw.update_check_enabled !== false;
  const savedUpdateMirror = typeof settingsRaw.update_mirror_prefix === "string" ? settingsRaw.update_mirror_prefix : "";
  const savedAppraisalHotkey =
    typeof settingsRaw.appraisal_hotkey === "string" ? settingsRaw.appraisal_hotkey : "CommandOrControl+Shift+E";
  const savedCloseAction = resolveCloseActionPref(settingsRaw.close_action);

  const [intervalDraft, setIntervalDraft] = useState(updateInterval);
  const [fontDraft, setFontDraft] = useState(fontSize);
  const [autoDraft, setAutoDraft] = useState(autoUpdateEnabled);
  const [languagePref, setLanguagePref] = useState<LanguagePreference>(savedLanguagePref);
  const [autoUpdateCheckDraft, setAutoUpdateCheckDraft] = useState(savedAutoUpdateCheck);
  const [updateMirrorDraft, setUpdateMirrorDraft] = useState(savedUpdateMirror);
  const [appraisalHotkeyDraft, setAppraisalHotkeyDraft] = useState(savedAppraisalHotkey);
  const [closeActionDraft, setCloseActionDraft] = useState<CloseActionPref>(savedCloseAction);
  const [hotkeyStatus, setHotkeyStatus] = useState<HotkeyStatusResult | null>(null);
  const [aboutVisible, setAboutVisible] = useState(false);

  const [currentVersion, setCurrentVersion] = useState<string>(
    typeof settingsRaw.app_version === "string" ? settingsRaw.app_version : ""
  );
  const [checkingUpdate, setCheckingUpdate] = useState(false);
  const [updateInfo, setUpdateInfo] = useState<UpdateCheckResult | null>(null);
  const [downloadingUpdate, setDownloadingUpdate] = useState(false);
  const [downloadCompleted, setDownloadCompleted] = useState(false);
  const [downloadProgress, setDownloadProgress] = useState<number | null>(null);
  const [downloadMessage, setDownloadMessage] = useState("");
  const [downloadedPath, setDownloadedPath] = useState("");
  const pollTimerRef = useRef<number | null>(null);

  const stopPolling = useCallback(() => {
    if (pollTimerRef.current !== null) {
      window.clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  useEffect(() => () => stopPolling(), [stopPolling]);

  const generalDirty =
    intervalDraft !== updateInterval ||
    fontDraft !== fontSize ||
    autoDraft !== autoUpdateEnabled ||
    languagePref !== savedLanguagePref ||
    autoUpdateCheckDraft !== savedAutoUpdateCheck ||
    updateMirrorDraft.trim() !== savedUpdateMirror.trim() ||
    appraisalHotkeyDraft.trim() !== savedAppraisalHotkey.trim() ||
    closeActionDraft !== savedCloseAction;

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
    setAppraisalHotkeyDraft(
      typeof raw.appraisal_hotkey === "string" ? raw.appraisal_hotkey : "CommandOrControl+Shift+E"
    );
    setCloseActionDraft(resolveCloseActionPref(raw.close_action));
    void getAppraisalHotkeyStatus().then((st) => {
      if (st) setHotkeyStatus(st);
    });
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
    const hotkey = appraisalHotkeyDraft.trim();
    await apiSend("PATCH", "/api/system/settings", {
      auto_update_enabled: autoDraft,
      update_interval: intervalDraft,
      font_size: fontDraft,
      language: languagePref,
      update_check_enabled: autoUpdateCheckDraft,
      update_mirror_prefix: mirror,
      appraisal_hotkey: hotkey,
      close_action: closeActionDraft,
    });
    const root = document.documentElement;
    root.style.setProperty("--base-font-px", `${fontDraft}px`);
    root.style.setProperty("--font-scale", String((fontDraft / 13).toFixed(3)));
    applyAppLanguage(languagePref);
    const nextHotkeyStatus = await setAppraisalHotkey(hotkey);
    if (nextHotkeyStatus) setHotkeyStatus(nextHotkeyStatus);
    useShellStore.setState((st) => ({
      fontSize: fontDraft,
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
        appraisal_hotkey: hotkey,
        close_action: closeActionDraft,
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
      if (res?.error) {
        pushToast(i18n.t("dialogs.settings.generalSettings.checkUpdateFailed"), res.error, "error");
        return;
      }
      if (res?.already_downloaded) {
        setDownloadCompleted(true);
        setDownloadProgress(100);
        setDownloadMessage(i18n.t("common.shell.updateReadyLocal"));
      }
      if (res?.has_update && res.latest_version) {
        pushToast(
          i18n.t("dialogs.settings.generalSettings.updateFoundToastTitle"),
          i18n.t("dialogs.settings.generalSettings.updateFoundToastMsg", { version: res.latest_version }),
          "info"
        );
      } else {
        pushToast(
          i18n.t("dialogs.settings.generalSettings.updateLatestToastTitle"),
          res?.current_version
            ? i18n.t("dialogs.settings.generalSettings.updateLatestToastMsg", { version: res.current_version })
            : i18n.t("dialogs.settings.generalSettings.updateLatestNone"),
          "success"
        );
      }
    } catch (err) {
      pushToast(i18n.t("dialogs.settings.generalSettings.checkUpdateFailed"), String(err), "error");
    } finally {
      setCheckingUpdate(false);
    }
  };

  const startPollingDownload = useCallback(() => {
    stopPolling();
    const pollOnce = () => {
      void apiGet<UpdateStatusResult>("/api/system/update/download/status")
        .then((st) => {
          const pct = typeof st?.progress_pct === "number" ? st.progress_pct : st?.progress;
          if (typeof pct === "number") {
            setDownloadProgress(Math.max(0, Math.min(100, Math.round(pct))));
          }
          const line = st?.mirror_label
            ? `${st.mirror_label}${st.attempt && st.total_attempts ? ` (${st.attempt}/${st.total_attempts})` : ""}`
            : "";
          const p = st?.file_path || st?.downloaded_path || st?.path || "";
          if (p) setDownloadedPath(p);

          if (st?.status === "downloading") {
            const speedStr =
              typeof st.speed_bps === "number" && st.speed_bps > 0
                ? st.speed_bps >= 1024 * 1024
                  ? `${(st.speed_bps / (1024 * 1024)).toFixed(2)} MB/s`
                  : `${Math.round(st.speed_bps / 1024)} KB/s`
                : "";
            const etaStr =
              typeof st.eta_seconds === "number" && st.eta_seconds > 0
                ? i18n.t("common.shell.updateEtaRemaining", { eta: `${Math.round(st.eta_seconds)}s` })
                : "";
            const extra = [speedStr, etaStr].filter(Boolean).join(" · ");
            const baseMsg = line
              ? i18n.t("dialogs.settings.generalSettings.downloadingVia", { line })
              : i18n.t("dialogs.settings.generalSettings.downloadingGeneric");
            setDownloadMessage(extra ? `${baseMsg} (${extra})` : baseMsg);
          } else if (st?.status === "cancelled") {
            stopPolling();
            setDownloadingUpdate(false);
            setDownloadCompleted(false);
            setDownloadMessage(i18n.t("common.shell.updateCancelledMessage"));
          } else if (st?.status === "completed") {
            stopPolling();
            setDownloadingUpdate(false);
            setDownloadCompleted(true);
            setDownloadProgress(100);
            const verifiedHint =
              st.sha256_verified === true
                ? i18n.t("dialogs.settings.generalSettings.sha256Passed")
                : i18n.t("dialogs.settings.generalSettings.sha256Missing");
            const msg = `${st.mirror_label || i18n.t("dialogs.settings.generalSettings.defaultRoute")} · ${verifiedHint}${p ? ` · ${p}` : ""}`;
            setDownloadMessage(i18n.t("dialogs.settings.generalSettings.downloadCompleted", { msg }));
            pushToast(i18n.t("dialogs.settings.generalSettings.downloadCompletedTitle"), msg, "success");
          } else if (st?.status === "failed") {
            stopPolling();
            setDownloadingUpdate(false);
            setDownloadCompleted(false);
            const errMsg = st.error || i18n.t("dialogs.settings.generalSettings.allRoutesFailed");
            setDownloadMessage(errMsg);
            pushToast(i18n.t("dialogs.settings.generalSettings.downloadFailedTitle"), errMsg, "error");
          }
        })
        .catch(() => {
          // 瞬时轮询异常不中断后台下载
        });
    };
    pollOnce();
    pollTimerRef.current = window.setInterval(() => {
      if (document.hidden) return;
      pollOnce();
    }, 600);
  }, [pushToast, stopPolling]);

  const startDownloadUpdate = async () => {
    if (downloadingUpdate) return;
    setDownloadingUpdate(true);
    setDownloadCompleted(false);
    setDownloadProgress(0);
    setDownloadMessage(i18n.t("dialogs.settings.generalSettings.requestingDownload"));
    try {
      const res = await apiSend<UpdateStatusResult & { ok?: boolean }>("POST", "/api/system/update/download", {
        mirror: updateMirrorDraft.trim() || undefined,
        download_url: updateInfo?.download_url || undefined,
        version: updateInfo?.latest_version || undefined,
      });
      if (res?.ok === false) {
        setDownloadMessage(res.error || res.message || i18n.t("dialogs.settings.generalSettings.downloadFailed"));
        pushToast(
          i18n.t("dialogs.settings.generalSettings.downloadFailedTitle"),
          res.error || res.message || i18n.t("dialogs.settings.generalSettings.downloadFailedRetry"),
          "error"
        );
        setDownloadingUpdate(false);
        return;
      }
      startPollingDownload();
    } catch (err) {
      setDownloadMessage(String(err));
      pushToast(i18n.t("dialogs.settings.generalSettings.downloadFailedTitle"), String(err), "error");
      setDownloadingUpdate(false);
    }
  };

  const cancelDownloadUpdate = async () => {
    try {
      await apiSend<UpdateStatusResult>("POST", "/api/system/update/download/cancel");
      stopPolling();
      setDownloadingUpdate(false);
      setDownloadCompleted(false);
      setDownloadMessage(i18n.t("common.shell.updateCancelledMessage"));
      pushToast(
        i18n.t("common.shell.updateCancelledTitle"),
        i18n.t("common.shell.updateCancelledMessage"),
        "info"
      );
    } catch (err) {
      pushToast(i18n.t("common.shell.stopFailed"), String(err), "error");
    }
  };

  const openInstaller = async () => {
    try {
      const res = await apiSend<UpdateStatusResult>("POST", "/api/system/update/open-installer", {
        silent: true,
      });
      if (res?.unverified && res.message) {
        pushToast(i18n.t("dialogs.settings.generalSettings.securityWarningTitle"), res.message, "warning");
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
      pushToast(i18n.t("dialogs.settings.generalSettings.openInstallerFailed"), String(err), "error");
    }
  };

  const openUpdateDir = async () => {
    try {
      await apiSend("POST", "/api/system/update/open-dir");
    } catch (err) {
      pushToast(i18n.t("dialogs.settings.generalSettings.openDirFailed"), String(err), "error");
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
    appraisalHotkeyDraft,
    setAppraisalHotkeyDraft,
    closeActionDraft,
    setCloseActionDraft,
    hotkeyStatus,
    currentVersion,
    checkingUpdate,
    updateInfo,
    downloadingUpdate,
    downloadCompleted,
    downloadProgress,
    downloadMessage,
    downloadedPath,
    checkForUpdates,
    startDownloadUpdate,
    cancelDownloadUpdate,
    openInstaller,
    openUpdateDir,
    aboutVisible,
    setAboutVisible,
    applyGeneral,
  };
}

export type GeneralSettingsController = ReturnType<typeof useGeneralSettings>;
