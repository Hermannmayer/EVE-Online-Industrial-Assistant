/**
 * 关于与支持对话框：展示版本、GitHub 署名与许可证，提供点 Star、复制推荐文案、反馈与更新日志入口。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import pkg from "../../../package.json";
import { copyToClipboard, openExternalUrl } from "../../lib/desktop";
import {
  buildShareSnippet,
  PROJECT_AUTHOR,
  PROJECT_LICENSE,
  PROJECT_REPO_SLUG,
  PROJECT_URLS,
  resolveDisplayVersion,
} from "../../lib/projectMeta";
import { markStarred } from "../../lib/starNudge";
import { useShellStore } from "../../stores/useShellStore";
import { RhineButton } from "../ui/RhineControls";
import { RhineDialog } from "../ui/RhineDialog";
import { RhineIcon } from "../ui/RhineIcon";

export interface AboutDialogProps {
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
}

export const AboutDialog: React.FC<AboutDialogProps> = ({ open = true, onOpenChange }) => {
  const { t } = useTranslation();
  const settingsRaw = useShellStore((s) => s.settingsRaw);
  const closeDialog = useShellStore((s) => s.closeDialog);
  const pushToast = useShellStore((s) => s.pushToast);

  const version = resolveDisplayVersion(settingsRaw, pkg.version);

  const handleOpenChange = (next: boolean) => {
    if (onOpenChange) {
      onOpenChange(next);
      return;
    }
    if (!next) closeDialog();
  };

  const handleStar = () => {
    markStarred();
    void openExternalUrl(PROJECT_URLS.repo);
    pushToast(t("dialogs.about.starToastTitle"), t("dialogs.about.starToastMsg"), "success");
  };

  const handleCopyShare = async () => {
    const ok = await copyToClipboard(
      buildShareSnippet(t("dialogs.about.shareSnippet", { url: PROJECT_URLS.repo }))
    );
    if (ok) {
      pushToast(t("dialogs.about.copyShareSuccess"), PROJECT_URLS.repo, "success");
    } else {
      pushToast(t("dialogs.about.copyFailed"), "", "error");
    }
  };

  const handleCopyRepoUrl = async () => {
    const ok = await copyToClipboard(PROJECT_URLS.repo);
    if (ok) {
      pushToast(t("dialogs.about.copyUrlSuccess"), PROJECT_URLS.repo, "success");
    } else {
      pushToast(t("dialogs.about.copyFailed"), "", "error");
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={handleOpenChange}
      title={t("dialogs.about.title")}
      subtitle={PROJECT_REPO_SLUG}
      sizeKey="about-dialog"
      width={560}
      resizable={false}
      footer={
        <div className="flex w-full items-center justify-end">
          <RhineButton size="compact" onClick={() => handleOpenChange(false)}>
            {t("dialogs.about.close")}
          </RhineButton>
        </div>
      }
    >
      <div className="space-y-4">
        <div className="flex items-center gap-3.5 p-3.5 rounded-[3px] border border-[var(--border)] bg-[var(--bg-surface)]">
          <img
            src="/assets/app.png"
            alt=""
            className="w-12 h-12 object-contain shrink-0 rounded-[3px]"
            draggable={false}
          />
          <div className="min-w-0 flex-1 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-bold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-lg)" }}>
                {t("dialogs.settings.generalSettings.aboutProduct")}
              </span>
              {version && (
                <span className="px-1.5 py-0.5 rounded-[2px] text-[11px] font-mono tabular-nums border border-[var(--primary)]/40 bg-[var(--primary)]/10 text-[var(--primary)]">
                  v{version}
                </span>
              )}
              <span className="px-1.5 py-0.5 rounded-[2px] text-[11px] font-mono border border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-secondary)]">
                {PROJECT_LICENSE}
              </span>
            </div>
            <div className="text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-sm)" }}>
              {t("dialogs.about.authorLine", { author: PROJECT_AUTHOR, slug: PROJECT_REPO_SLUG })}
            </div>
          </div>
        </div>

        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <RhineButton variant="primary" onClick={handleStar}>
              <RhineIcon name="star" size={14} />
              <span>{t("dialogs.about.starCta")}</span>
            </RhineButton>
            <RhineButton onClick={() => void handleCopyShare()}>
              <RhineIcon name="copy" size={14} />
              <span>{t("dialogs.about.copyShare")}</span>
            </RhineButton>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <RhineButton
              size="compact"
              onClick={() => void openExternalUrl(PROJECT_URLS.issues)}
            >
              {t("dialogs.about.reportIssue")}
            </RhineButton>
            <RhineButton
              size="compact"
              onClick={() => void openExternalUrl(PROJECT_URLS.releases)}
            >
              {t("dialogs.about.viewReleases")}
            </RhineButton>
            <RhineButton size="compact" variant="ghost" onClick={() => void handleCopyRepoUrl()}>
              {t("dialogs.about.copyRepoUrl")}
            </RhineButton>
          </div>
          <div className="text-[var(--text-secondary)] leading-relaxed" style={{ fontSize: "var(--fs-xs)" }}>
            {t("dialogs.about.networkHint")}
          </div>
        </div>

        <div
          className="p-3 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)] space-y-1 text-[var(--text-secondary)]"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          <div>{t("dialogs.settings.generalSettings.aboutArchitecture")}</div>
          <div>{t("dialogs.settings.generalSettings.aboutDataSources")}</div>
          <div>{t("dialogs.settings.generalSettings.aboutUsage")}</div>
        </div>
      </div>
    </RhineDialog>
  );
};
