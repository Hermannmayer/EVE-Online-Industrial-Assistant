/** 工业制造页底部信息状态栏：运行/待排/待下线/备料统计、全部下线与待购金额。 */

import React from "react";
import { fmtIsk, fmtNum } from "../../../lib/api";
import { RhineBadge, RhineButton } from "../../../components/ui/RhineControls";
import type { PlanStats } from "../types";

export interface IndustryStatusBarProps {
  stats: PlanStats;
  readyCount: number;
  onCompleteReady: () => void;
}

export const IndustryStatusBar: React.FC<IndustryStatusBarProps> = ({ stats, readyCount, onCompleteReady }) => {
  return (
    <div className="flex items-center justify-between px-3 h-8 shrink-0 text-[11px] text-[var(--text-secondary)] gap-3 border-t border-[var(--border)]/60 bg-[var(--bg-dark)] tabular-nums">
      <div className="flex items-center gap-2 min-w-0 truncate">
        <RhineBadge tone="yellow">运行中 {stats.running}</RhineBadge>
        <RhineBadge tone="neutral">待排 {stats.pending}</RhineBadge>
        <RhineBadge tone={stats.ready > 0 ? "green" : "neutral"}>待下线 {stats.ready}</RhineBadge>
        <span className="truncate">备料产线 {stats.prepared_lines}</span>
        {readyCount > 0 && (
          <RhineButton size="compact" variant="primary" onClick={onCompleteReady}>
            全部下线 ({readyCount})
          </RhineButton>
        )}
      </div>
      <div className="flex items-center gap-3 shrink-0">
        <span>
          待购 <b className="text-[var(--text-primary)]">{fmtIsk(stats.prep_buy_isk, 0)}</b> ISK · {fmtNum(stats.prep_buy_vol, 0)} m³
        </span>
      </div>
    </div>
  );
};
