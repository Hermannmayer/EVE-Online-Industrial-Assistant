/** 关注列表面板的预警横幅与手动检测按钮。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton } from "../../../../components/ui/RhineControls";
import { RhineIcon } from "../../../../components/ui/RhineIcon";

export interface WatchlistAlertBannerProps {
  triggeredCount: number;
  summary: string;
  checkingAlerts: boolean;
  onCheckAlerts: () => Promise<void>;
}

export const WatchlistAlertBanner: React.FC<WatchlistAlertBannerProps> = ({
  triggeredCount,
  summary,
  checkingAlerts,
  onCheckAlerts,
}) => {
  const { t } = useTranslation();
  return (
    <div
      className="shrink-0 flex items-center gap-2 px-3 py-1.5 rounded-[2px] border border-[var(--accent-yellow)] bg-[var(--accent-yellow)]/12"
      style={{ fontSize: "var(--fs-sm)" }}
    >
      <RhineIcon name="warning" size={14} className="text-[var(--accent-yellow)] shrink-0" />
      <span className="flex-1 truncate font-semibold text-[var(--accent-yellow)]">
        {t("monitor.watchlist.alertBanner.triggered", { count: triggeredCount })}
        {summary ? ` · ${summary}` : ""}
      </span>
      <RhineButton
        size="compact"
        variant="primary"
        disabled={checkingAlerts}
        onClick={() => void onCheckAlerts()}
      >
        {checkingAlerts
          ? t("monitor.watchlist.alertBanner.checking")
          : t("monitor.watchlist.alertBanner.checkNow")}
      </RhineButton>
    </div>
  );
};
