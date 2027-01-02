/**
 * 系统设置对话框「常规」分组面板。
 */

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { detectSystemLanguage, type LanguagePreference } from "../../../i18n";
import { RhineButton, RhineInput, RhineSelect } from "../../ui/RhineControls";
import { ReleaseNotesView } from "../../shell/ReleaseNotesView";
import { isDesktopEnv, openExternalUrl, openToolWindow } from "../../../lib/desktop";
import { PROJECT_AUTHOR, PROJECT_REPO_SLUG, PROJECT_URLS } from "../../../lib/projectMeta";
import { markStarred } from "../../../lib/starNudge";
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
  const systemLangLabel = detectSystemLanguage() === "en-US" ? "English" : t("dialogs.settings.generalSettings.langZhCN");
  const [fontInputDraft, setFontInputDraft] = useState(String(fontDraft));

  useEffect(() => {
    setFontInputDraft(String(fontDraft));
  }, [fontDraft]);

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
                      value={fontInputDraft}
                      onChange={(e) => {
                        const raw = e.target.value;
                        setFontInputDraft(raw);
                        const num = Number(raw);
                        if (raw.trim() !== "" && Number.isFinite(num)) {
                          setFontDraft(num);
                        }
                      }}
                      onBlur={() => {
                        const num = Number(fontInputDraft.trim());
                        if (!fontInputDraft.trim() || !Number.isFinite(num)) {
                          setFontInputDraft(String(fontDraft));
                          return;
                        }
                        const clamped = Math.min(20, Math.max(10, Math.round(num)));
                        setFontDraft(clamped);
                        setFontInputDraft(String(clamped));
                      }}
                      className="w-24"
                    />
                    <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                      {t("dialogs.settings.generalSettings.fontSizeRange")}
                    </span>
                  </div>
                </div>

                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-3">
                  <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                    {t("dialogs.settings.generalSettings.languageTitle")}
                  </div>
                  <div className="flex items-center gap-2">
                    <RhineSelect
                      ariaLabel={t("dialogs.settings.generalSettings.languageTitle")}
                      value={languagePref}
                      onChange={(v) => setLanguagePref(v as LanguagePreference)}
                      className="w-64"
                      options={[
                        { value: "auto", label: t("dialogs.settings.generalSettings.langFollowSystem", { lang: systemLangLabel }) },
                        { value: "zh-CN", label: t("dialogs.settings.generalSettings.langZhCN") },
                        { value: "en-US", label: "English" },
                      ]}
                    />
                    <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                      {t("dialogs.settings.generalSettings.langSaveHint")}
                    </span>
                  </div>
                </div>

                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-md)" }}>
                      {t("dialogs.settings.generalSettings.versionUpdateTitle")}
                    </div>
                    <span className="text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-sm)" }}>
                      {t("dialogs.settings.generalSettings.currentVersion", { version: currentVersion || "—" })}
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
                      {t("dialogs.settings.generalSettings.autoUpdateCheck")}
                    </label>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[var(--text-secondary)] shrink-0" style={{ fontSize: "var(--fs-sm)" }}>
                      {t("dialogs.settings.generalSettings.updateMirrorLabel")}
                    </span>
                    <RhineInput
                      aria-label={t("dialogs.settings.generalSettings.updateMirrorAria")}
                      value={updateMirrorDraft}
                      onChange={(e) => setUpdateMirrorDraft(e.target.value)}
                      placeholder={t("dialogs.settings.generalSettings.updateMirrorPlaceholder")}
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
                      {checkingUpdate
                        ? t("dialogs.settings.generalSettings.checking")
                        : t("dialogs.settings.generalSettings.checkNow")}
                    </RhineButton>
                    {updateInfo?.has_update && (
                      <>
                        <RhineButton
                          size="compact"
                          disabled={downloadingUpdate}
                          onClick={() => void startDownloadUpdate()}
                        >
                          {downloadingUpdate
                            ? t("dialogs.settings.generalSettings.downloading")
                            : t("dialogs.settings.generalSettings.downloadVersion", {
                                version: updateInfo.latest_version || t("dialogs.settings.generalSettings.newVersionFallback"),
                              })}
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
                            void openExternalUrl(updateInfo.release_url);
                          }
                        }}
                      >
                        {t("dialogs.settings.generalSettings.openReleasePage")}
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
                          ? t("dialogs.settings.generalSettings.newVersionFound", {
                              version: updateInfo.latest_version || t("dialogs.settings.generalSettings.unknownVersion"),
                            })
                          : t("dialogs.settings.generalSettings.alreadyLatest")}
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
                        <span className="truncate">{downloadMessage || downloadedPath || t("dialogs.settings.generalSettings.downloadingProgress")}</span>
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
                      className="mt-2 p-3 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)] space-y-2 text-[var(--text-secondary)]"
                      style={{ fontSize: "var(--fs-sm)" }}
                    >
                      <div className="space-y-1">
                        <div className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-base)" }}>
                          {t("dialogs.settings.generalSettings.aboutProduct")}
                        </div>
                        <div>{t("dialogs.about.authorLine", { author: PROJECT_AUTHOR, slug: PROJECT_REPO_SLUG })}</div>
                        <div>{t("dialogs.settings.generalSettings.aboutArchitecture")}</div>
                        <div>{t("dialogs.settings.generalSettings.aboutDataSources")}</div>
                        <div>{t("dialogs.settings.generalSettings.aboutUsage")}</div>
                      </div>
                      <div className="flex flex-wrap items-center gap-2 pt-1">
                        <RhineButton
                          size="compact"
                          variant="primary"
                          onClick={() => {
                            markStarred();
                            void openExternalUrl(PROJECT_URLS.repo);
                          }}
                        >
                          {t("dialogs.about.starCta")}
                        </RhineButton>
                        <RhineButton
                          size="compact"
                          onClick={() => void openExternalUrl(PROJECT_URLS.issues)}
                        >
                          {t("dialogs.about.reportIssue")}
                        </RhineButton>
                      </div>
                    </div>
                  )}
                </div>
              </div>

  );
};
