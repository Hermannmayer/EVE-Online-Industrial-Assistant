/**
 * 系统设置对话框「常规」分组面板。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { detectSystemLanguage, type LanguagePreference } from "../../../i18n";
import { RhineButton, RhineInput, RhineSelect } from "../../ui/RhineControls";
import { ReleaseNotesView } from "../../shell/ReleaseNotesView";
import { isDesktopEnv, openToolWindow } from "../../../lib/desktop";
import type { GeneralSettingsController } from "./useGeneralSettings";

export const GeneralSettingsTab: React.FC<{
  general: GeneralSettingsController;
  setWizardOpen: React.Dispatch<React.SetStateAction<boolean>>;
}> = ({ general, setWizardOpen }) => {
  const { t } = useTranslation();
  const {
    fontDraft,
    setFontDraft,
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
  } = general;
  const systemLangLabel = detectSystemLanguage() === "en-US" ? "English" : "简体中文";

  return (

              <div className="space-y-4">
                <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-lg)" }}>
                  {t("dialogs.settings.generalSettings.title")}
                </div>

                <div className="px-3 py-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[12px] text-[var(--text-secondary)]">
                  {t("dialogs.settings.generalSettings.syncNotice")}
                </div>

                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-3">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                    {t("dialogs.settings.generalSettings.fontSizeTitle")}
                  </div>
                  <div className="flex items-center gap-2">
                    <RhineInput
                      label={t("dialogs.settings.generalSettings.globalFontSize")}
                      type="number"
                      min={10}
                      max={20}
                      value={fontDraft}
                      onChange={(e) => setFontDraft(Number(e.target.value))}
                      className="w-24"
                    />
                    <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                      {t("dialogs.settings.generalSettings.fontSizeRange")}
                    </span>
                  </div>
                </div>

                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-3">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                    界面语言
                  </div>
                  <div className="flex items-center gap-2">
                    <RhineSelect
                      ariaLabel="界面语言"
                      value={languagePref}
                      onChange={(v) => setLanguagePref(v as LanguagePreference)}
                      className="w-64"
                      options={[
                        { value: "auto", label: `跟随系统（当前：${systemLangLabel}）` },
                        { value: "zh-CN", label: "简体中文" },
                        { value: "en-US", label: "English" },
                      ]}
                    />
                    <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                      保存后立即生效
                    </span>
                  </div>
                </div>

                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                      版本与更新
                    </div>
                    <span className="text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-sm)" }}>
                      当前版本：{currentVersion || "—"}
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center gap-4">
                    <label className="flex items-center gap-1.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={autoUpdateCheckDraft}
                        onChange={(e) => setAutoUpdateCheckDraft(e.target.checked)}
                        className="accent-[var(--primary)]"
                      />
                      启动时自动检查更新（每 12 小时一次）
                    </label>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[var(--text-secondary)] shrink-0" style={{ fontSize: "var(--fs-sm)" }}>
                      下载加速镜像（可选）
                    </span>
                    <RhineInput
                      aria-label="下载加速镜像"
                      value={updateMirrorDraft}
                      onChange={(e) => setUpdateMirrorDraft(e.target.value)}
                      placeholder="留空默认内置 6 条国内加速源 + GitHub 直连；多条用逗号分隔，填 none 仅直连"
                      className="flex-1 min-w-[200px]"
                    />
                  </div>

                  <div className="flex flex-wrap items-center gap-2 pt-0.5">
                    <RhineButton
                      size="compact"
                      variant="primary"
                      disabled={checkingUpdate}
                      onClick={() => void checkForUpdates()}
                    >
                      {checkingUpdate ? "检查中..." : "立即检查"}
                    </RhineButton>
                    {updateInfo?.has_update && (
                      <>
                        <RhineButton
                          size="compact"
                          disabled={downloadingUpdate}
                          onClick={() => void startDownloadUpdate()}
                        >
                          {downloadingUpdate ? "下载中..." : `下载 ${updateInfo.latest_version || "新版本"}`}
                        </RhineButton>
                        {downloadingUpdate && (
                          <RhineButton
                            size="compact"
                            variant="ghost"
                            onClick={() => void cancelDownloadUpdate()}
                          >
                            {t("common.shell.updateCancelDownload")}
                          </RhineButton>
                        )}
                      </>
                    )}
                    {updateInfo?.release_url && /^https:\/\//i.test(updateInfo.release_url) && (
                      <RhineButton
                        size="compact"
                        onClick={() => {
                          if (updateInfo?.release_url && /^https:\/\//i.test(updateInfo.release_url)) {
                            window.open(updateInfo.release_url, "_blank", "noopener,noreferrer");
                          }
                        }}
                      >
                        打开 Release 页
                      </RhineButton>
                    )}
                    {downloadCompleted ? (
                      <>
                        <RhineButton
                          size="compact"
                          variant="primary"
                          onClick={() => void openInstaller()}
                        >
                          {t("common.shell.updateInstallAndRestart")}
                        </RhineButton>
                        <RhineButton size="compact" onClick={() => void openUpdateDir()}>
                          {t("common.shell.updateOpenInstallerDir")}
                        </RhineButton>
                      </>
                    ) : (
                      <RhineButton size="compact" onClick={() => void openUpdateDir()}>
                        {t("common.shell.updateOpenInstallerDir")}
                      </RhineButton>
                    )}
                  </div>

                  {updateInfo && (
                    <div
                      className="p-2 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)] space-y-1 text-[var(--text-secondary)]"
                      style={{ fontSize: "var(--fs-sm)" }}
                    >
                      <div className="text-[var(--text-bright)] font-medium">
                        {updateInfo.has_update
                          ? `发现新版本：${updateInfo.latest_version || "未知"}`
                          : "当前已是最新版本"}
                      </div>
                      {updateInfo.release_notes && (
                        <ReleaseNotesView notes={updateInfo.release_notes} maxHeightClass="max-h-48" />
                      )}
                    </div>
                  )}

                  {(downloadingUpdate || downloadProgress !== null || downloadMessage || downloadedPath) && (
                    <div className="space-y-1">
                      {downloadProgress !== null && (
                        <div className="w-full h-2 bg-[var(--bg-dark)] border border-[var(--border)] rounded-[1px] overflow-hidden">
                          <div
                            className="h-full bg-[var(--primary)] transition-all"
                            style={{ width: `${Math.max(0, Math.min(100, downloadProgress))}%` }}
                          />
                        </div>
                      )}
                      <div className="flex items-center justify-between gap-2 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                        <span className="truncate">{downloadMessage || downloadedPath || "下载进行中..."}</span>
                        {downloadProgress !== null && <span className="tabular-nums shrink-0">{downloadProgress}%</span>}
                      </div>
                    </div>
                  )}
                </div>

                {isDesktopEnv() && (
                  <>
                    <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2.5">
                      <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                        {t("dialogs.settings.generalSettings.closeActionTitle")}
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-[var(--text-secondary)] shrink-0" style={{ fontSize: "var(--fs-sm)" }}>
                          {t("dialogs.settings.generalSettings.closeActionLabel")}
                        </span>
                        <RhineSelect
                          ariaLabel={t("dialogs.settings.generalSettings.closeActionLabel")}
                          value={closeActionDraft}
                          onChange={(v) => setCloseActionDraft(v as "ask" | "tray" | "exit")}
                          className="w-56"
                          options={[
                            { value: "ask", label: t("dialogs.settings.generalSettings.closeActionAsk") },
                            { value: "tray", label: t("dialogs.settings.generalSettings.closeActionTray") },
                            { value: "exit", label: t("dialogs.settings.generalSettings.closeActionExit") },
                          ]}
                        />
                      </div>
                      <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                        {t("dialogs.settings.generalSettings.closeActionDesc")}
                      </div>
                    </div>

                    <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2.5">
                      <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                        {t("dialogs.settings.generalSettings.appraisalHotkeyTitle")}
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <RhineInput
                          value={appraisalHotkeyDraft}
                          onChange={(e) => setAppraisalHotkeyDraft(e.target.value)}
                          placeholder="CommandOrControl+Shift+E"
                          className="w-60"
                        />
                        <RhineButton
                          size="compact"
                          onClick={() => setAppraisalHotkeyDraft("CommandOrControl+Shift+E")}
                        >
                          {t("dialogs.settings.generalSettings.appraisalHotkeyReset")}
                        </RhineButton>
                        <RhineButton size="compact" onClick={() => setAppraisalHotkeyDraft("")}>
                          {t("dialogs.settings.generalSettings.appraisalHotkeyDisable")}
                        </RhineButton>
                      </div>
                      {hotkeyStatus?.conflict && (
                        <div className="text-[var(--accent-yellow)]" style={{ fontSize: "var(--fs-xs)" }}>
                          {t("dialogs.settings.generalSettings.appraisalHotkeyConflict", {
                            hotkey: hotkeyStatus.accelerator,
                          })}
                        </div>
                      )}
                      <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                        {t("dialogs.settings.generalSettings.appraisalHotkeyDesc")}
                      </div>
                    </div>
                  </>
                )}

                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2.5">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                    {t("dialogs.settings.generalSettings.tools")}
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <RhineButton
                      size="compact"
                      onClick={() => {
                        if (isDesktopEnv()) {
                          void openToolWindow(
                            "init-wizard",
                            "/window/init-wizard",
                            t("dialogs.settings.generalSettings.initWizardTitle"),
                            720,
                            580,
                            true
                          );
                        } else {
                          setWizardOpen(true);
                        }
                      }}
                    >
                      {t("dialogs.settings.generalSettings.openInitWizard")}
                    </RhineButton>
                    <RhineButton size="compact" onClick={() => setAboutVisible((v) => !v)}>
                      {aboutVisible
                        ? t("dialogs.settings.generalSettings.hideAbout")
                        : t("dialogs.settings.generalSettings.about")}
                    </RhineButton>
                  </div>

                  {aboutVisible && (
                    <div
                      className="mt-2 p-3 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)] space-y-1 text-[var(--text-secondary)]"
                      style={{ fontSize: "var(--fs-sm)" }}
                    >
                      <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-base)" }}>
                        {t("dialogs.settings.generalSettings.aboutProduct")}
                      </div>
                      <div>{t("dialogs.settings.generalSettings.aboutArchitecture")}</div>
                      <div>{t("dialogs.settings.generalSettings.aboutDataSources")}</div>
                      <div>{t("dialogs.settings.generalSettings.aboutUsage")}</div>
                    </div>
                  )}
                </div>
              </div>

  );
};
