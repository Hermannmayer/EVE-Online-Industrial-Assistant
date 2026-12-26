/** 经典 MER 面板的顶部引导与周期控制工具栏。 */

import React from "react";
import { RhineButton } from "../../../../components/ui/RhineControls";

const DAY_OPTIONS = [
  { days: 90, label: "近 90 天" },
  { days: 180, label: "近 180 天" },
  { days: 365, label: "近 365 天" },
] as const;

interface LegacyMerToolbarProps {
  days: number;
  showMa7: boolean;
  loading: boolean;
  onDaysChange: (days: number) => void;
  onShowMa7Change: (show: boolean) => void;
  onRefresh: () => void;
}

export const LegacyMerToolbar: React.FC<LegacyMerToolbarProps> = ({
  days,
  showMa7,
  loading,
  onDaysChange,
  onShowMa7Change,
  onRefresh,
}) => (
  <div
    className="shrink-0 flex items-center justify-between flex-wrap gap-2 px-2.5 py-1.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
    style={{ fontSize: "var(--fs-sm)" }}
  >
    <span className="text-[var(--text-secondary)]">
      经典 MER（MPI/PPPI/SPPI/CPI/PLEX 宏观物价）看全服通胀与矿价周期；看板块轮动请切回「宏观矩阵」。
    </span>
    <div className="flex items-center gap-1.5 flex-wrap shrink-0">
      {DAY_OPTIONS.map((opt) => (
        <RhineButton
          key={opt.days}
          size="compact"
          variant={days === opt.days ? "primary" : "default"}
          onClick={() => onDaysChange(opt.days)}
        >
          {opt.label}
        </RhineButton>
      ))}
      <label className="inline-flex items-center gap-1 px-1.5 cursor-pointer select-none text-[var(--text-primary)]">
        <input
          type="checkbox"
          checked={showMa7}
          onChange={(e) => onShowMa7Change(e.target.checked)}
          className="accent-[var(--primary)]"
        />
        <span>MA7</span>
      </label>
      <RhineButton size="compact" disabled={loading} onClick={() => void onRefresh()}>
        {loading ? "加载中..." : "刷新"}
      </RhineButton>
    </div>
  </div>
);
