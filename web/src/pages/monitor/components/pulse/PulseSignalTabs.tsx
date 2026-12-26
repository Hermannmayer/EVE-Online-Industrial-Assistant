/** 市场脉搏交易信号类型切换工具栏。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton } from "../../../../components/ui/RhineControls";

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
  <div className="shrink-0 flex flex-wrap items-center gap-1.5">
    <RhineButton
      size="compact"
      variant={signalTab === "pullback" ? "primary" : "default"}
      onClick={() => onSelectSignalTab("pullback")}
    >
      {t("monitor.pulse.tabPullback", { count: pullbackCount })}
    </RhineButton>
    <RhineButton
      size="compact"
      variant={signalTab === "volume" ? "primary" : "default"}
      onClick={() => onSelectSignalTab("volume")}
    >
      {t("monitor.pulse.tabVolume", { count: volumeCount })}
    </RhineButton>
    <RhineButton
      size="compact"
      variant={signalTab === "spread" ? "primary" : "default"}
      onClick={() => onSelectSignalTab("spread")}
    >
      {t("monitor.pulse.tabSpread", { count: spreadCount })}
    </RhineButton>
    <span className="text-[var(--text-secondary)] truncate ml-auto" style={{ fontSize: "var(--fs-xs)" }}>
      {signalExplain}
    </span>
  </div>
  );
};
