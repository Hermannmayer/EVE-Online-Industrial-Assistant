/** 运行中计划行的本地倒计时单元格，只在行内每秒重绘。 */

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { fmtDhms } from "../helpers";

export const RunningCountdownCell: React.FC<{ initialSec: number }> = ({ initialSec }) => {
  const { t } = useTranslation();
  const [rem, setRem] = useState(initialSec);
  useEffect(() => {
    setRem(initialSec);
    if (initialSec <= 0) return;
    const timer = window.setInterval(() => {
      if (document.hidden) return;
      setRem((prev) => prev - 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [initialSec]);
  if (rem <= 0) return <span className="text-[var(--accent-red)] font-medium">{t("industry.countdown.overdue")}</span>;
  return (
    <span className="text-[var(--accent-cyan)] tabular-nums">
      {t("industry.countdown.remaining", { time: fmtDhms(rem) })}
    </span>
  );
};
