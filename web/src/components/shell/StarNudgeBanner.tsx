/**
 * 底部一次性 GitHub Star 轻提示条：满足活跃或升级条件后非阻塞浮现一次，操作后永久不再弹出。
 */

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { openExternalUrl } from "../../lib/desktop";
import { PROJECT_URLS } from "../../lib/projectMeta";
import {
  dismissStarNudge,
  markStarred,
  recordAppLaunch,
  shouldShowStarNudge,
} from "../../lib/starNudge";
import { useShellStore } from "../../stores/useShellStore";
import { RhineButton } from "../ui/RhineControls";
import { RhineIcon } from "../ui/RhineIcon";

export interface StarNudgeBannerProps {
  appVersion: string;
  delayMs?: number;
}

export const StarNudgeBanner: React.FC<StarNudgeBannerProps> = ({
  appVersion,
  delayMs = 20_000,
}) => {
  const { t } = useTranslation();
  const activeDialog = useShellStore((s) => s.activeDialog);
  const pushToast = useShellStore((s) => s.pushToast);
  const [eligible, setEligible] = useState(false);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const { state, upgraded } = recordAppLaunch(appVersion);
    setEligible(shouldShowStarNudge(state, upgraded));
  }, [appVersion]);

  useEffect(() => {
    if (!eligible) return;
    const timer = window.setTimeout(() => {
      setReady(true);
    }, Math.max(0, delayMs));
    return () => {
      window.clearTimeout(timer);
    };
  }, [eligible, delayMs]);

  if (!eligible || !ready || activeDialog !== null) return null;

  const handleStar = () => {
    markStarred();
    setEligible(false);
    void openExternalUrl(PROJECT_URLS.repo);
    pushToast(t("dialogs.about.starToastTitle"), t("dialogs.about.starToastMsg"), "success");
  };

  const handleDismiss = () => {
    dismissStarNudge();
    setEligible(false);
  };

  return (
    <div
      role="status"
      data-testid="star-nudge-banner"
      className="shrink-0 z-10 flex items-center justify-between gap-3 px-3 py-1.5 border-t border-[var(--primary)]/40 border-l-[3px] border-l-[var(--primary)] bg-[var(--bg-surface-light)] text-[12px]"
    >
      <div className="flex items-center gap-2 min-w-0 text-[var(--text-primary)]">
        <RhineIcon name="star" size={14} color="var(--primary)" />
        <span className="truncate">{t("common.shell.starNudge.message")}</span>
      </div>
      <div className="shrink-0 flex items-center gap-1.5">
        <RhineButton size="compact" variant="primary" onClick={handleStar}>
          {t("common.shell.starNudge.starAction")}
        </RhineButton>
        <RhineButton size="compact" variant="ghost" onClick={handleDismiss}>
          {t("common.shell.starNudge.dismiss")}
        </RhineButton>
      </div>
    </div>
  );
};
