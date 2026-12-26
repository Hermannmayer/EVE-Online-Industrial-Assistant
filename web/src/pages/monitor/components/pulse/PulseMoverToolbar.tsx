/** 市场脉搏商贸机会信号卡片的日均额筛选与税率徽标工具栏。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge, RhineButton } from "../../../../components/ui/RhineControls";

export const PulseMoverToolbar: React.FC<{
  minDailyIsk: number;
  salesTax: number | null;
  brokerFee: number | null;
  onSelectMinDailyIsk: (value: number) => void;
}> = ({ minDailyIsk, salesTax, brokerFee, onSelectMinDailyIsk }) => {
  const { t } = useTranslation();
  const options = [
    { value: 100_000_000, labelKey: "monitor.pulse.minDailyIsk1e8" },
    { value: 500_000_000, labelKey: "monitor.pulse.minDailyIsk5e8" },
    { value: 2_000_000_000, labelKey: "monitor.pulse.minDailyIsk2e9" },
  ] as const;
  return (
  <div className="flex items-center gap-1.5 flex-wrap">
    {options.map((opt) => (
      <RhineButton
        key={opt.value}
        size="compact"
        variant={minDailyIsk === opt.value ? "primary" : "default"}
        onClick={() => onSelectMinDailyIsk(opt.value)}
      >
        {t(opt.labelKey)}
      </RhineButton>
    ))}
    {salesTax !== null && (
      <RhineBadge tone="neutral">
        {t("monitor.pulse.taxBrokerBadge", {
          tax: salesTax.toFixed(2),
          broker: brokerFee?.toFixed(2) ?? "—",
        })}
      </RhineBadge>
    )}
  </div>
  );
};
