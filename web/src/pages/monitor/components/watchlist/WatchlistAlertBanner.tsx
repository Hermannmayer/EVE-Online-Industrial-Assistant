/** 关注列表面板的预警横幅与手动检测按钮。 */

import React from "react";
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
}) => (
  <div
    className="shrink-0 flex items-center gap-2 px-3 py-1.5 rounded-[2px] border border-[var(--accent-yellow)] bg-[var(--accent-yellow)]/12"
    style={{ fontSize: "var(--fs-sm)" }}
  >
    <RhineIcon name="warning" size={14} className="text-[var(--accent-yellow)] shrink-0" />
    <span className="flex-1 truncate font-semibold text-[var(--accent-yellow)]">
      当前触发 {triggeredCount} 条价格/放量预警
      {summary ? ` · ${summary}` : ""}
    </span>
    <RhineButton
      size="compact"
      variant="primary"
      disabled={checkingAlerts}
      onClick={() => void onCheckAlerts()}
    >
      {checkingAlerts ? "检测中..." : "立即检测预警"}
    </RhineButton>
  </div>
);
