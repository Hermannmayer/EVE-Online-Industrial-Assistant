/** 运行中计划行的本地倒计时单元格，只在行内每秒重绘。 */

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { fmtDhms } from "../helpers";

export const RunningCountdownCell: React.FC<{ initialSec: number; extraTip?: string }> = ({
  initialSec,
  extraTip,
}) => {
  const { t } = useTranslation();
  const [rem, setRem] = useState(initialSec);
  useEffect(() => {
    setRem(initialSec);
    if (initialSec <= 0) return;
    const endMs = Date.now() + initialSec * 1000;
    const tick = () => {
      if (document.hidden) return;
      setRem(Math.max(0, Math.round((endMs - Date.now()) / 1000)));
    };
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [initialSec]);
  if (rem <= 0) {
    const overdueText = t("industry.countdown.overdue");
    return (
      <span
        className="text-[var(--accent-red)] font-medium"
        title={extraTip ? `${overdueText} · ${extraTip}` : overdueText}
      >
        {overdueText}
      </span>
    );
  }
  const remainingText = t("industry.countdown.remaining", { time: fmtDhms(rem) });
  return (
    <span
      className="text-[var(--accent-cyan)] tabular-nums"
      title={extraTip ? `${remainingText} · ${extraTip}` : remainingText}
    >
      {remainingText}
    </span>
  );
};
