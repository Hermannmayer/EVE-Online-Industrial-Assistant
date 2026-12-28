/** 市场脉搏交易信号类型切换工具栏。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineTabs } from "../../../../components/ui/RhineControls";

export const PulseSignalTabs: React.FC<{
  signalTab: "pullback" | "volume" | "spread";
  pullbackCount: number;
  volumeCount: number;
  spreadCount: number;
  signalExplain: string;
  onSelectSignalTab: (tab: "pullback" | "volume" | "spread") => void;
}> = ({ signalTab, pullbackCount, volumeCount, spreadCount, signalExplain, onSelectSignalTab }) => {
  const { t } = useTranslation();
  return (
  <div className="shrink-0 flex flex-col gap-1">
    <RhineTabs
      variant="segmented"
      value={signalTab}
      onChange={onSelectSignalTab}
      items={[
        { key: "pullback", label: t("monitor.pulse.tabPullback", { count: pullbackCount }) },
        { key: "volume", label: t("monitor.pulse.tabVolume", { count: volumeCount }) },
        { key: "spread", label: t("monitor.pulse.tabSpread", { count: spreadCount }) },
      ]}
    />
    <span className="text-[var(--text-secondary)] truncate text-right" style={{ fontSize: "var(--fs-xs)" }}>
      {signalExplain}
    </span>
  </div>
  );
};
