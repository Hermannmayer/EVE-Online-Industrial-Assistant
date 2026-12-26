/** 经典 MER 面板的顶部引导与周期控制工具栏。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton } from "../../../../components/ui/RhineControls";

const DAY_OPTIONS = [
  { days: 90, labelKey: "monitor.common.last90Days" },
  { days: 180, labelKey: "monitor.common.last180Days" },
  { days: 365, labelKey: "monitor.common.last365Days" },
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
}) => {
  const { t } = useTranslation();
  return (
    <div
      className="shrink-0 flex items-center justify-between flex-wrap gap-2 px-2.5 py-1.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
      style={{ fontSize: "var(--fs-sm)" }}
    >
      <span className="text-[var(--text-secondary)]">
        {t("monitor.mer.toolbarGuide")}
      </span>
      <div className="flex items-center gap-1.5 flex-wrap shrink-0">
        {DAY_OPTIONS.map((opt) => (
          <RhineButton
            key={opt.days}
            size="compact"
            variant={days === opt.days ? "primary" : "default"}
            onClick={() => onDaysChange(opt.days)}
          >
            {t(opt.labelKey)}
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
          {loading ? t("monitor.common.loading") : t("monitor.common.refresh")}
        </RhineButton>
      </div>
    </div>
  );
};
