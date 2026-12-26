/**
 * 系统设置对话框「常规」分组面板。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton, RhineInput } from "../../ui/RhineControls";
import { isDesktopEnv, openToolWindow } from "../../../lib/desktop";
import type { GeneralSettingsController } from "./useGeneralSettings";

export const GeneralSettingsTab: React.FC<{
  general: GeneralSettingsController;
  setWizardOpen: React.Dispatch<React.SetStateAction<boolean>>;
}> = ({ general, setWizardOpen }) => {
  const { t } = useTranslation();
  const { fontDraft, setFontDraft, aboutVisible, setAboutVisible } = general;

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
