/** 运行中计划行的本地倒计时单元格，只在行内每秒重绘。 */

import React, { useEffect, useState } from "react";
import { fmtDhms } from "../helpers";

export const RunningCountdownCell: React.FC<{ initialSec: number }> = ({ initialSec }) => {
  const [rem, setRem] = useState(initialSec);
  useEffect(() => {
    setRem(initialSec);
    if (initialSec <= 0) return;
    const t = window.setInterval(() => {
      if (document.hidden) return;
      setRem((prev) => prev - 1);
    }, 1000);
    return () => window.clearInterval(t);
  }, [initialSec]);
  if (rem <= 0) return <span className="text-[var(--accent-red)] font-medium">已超时</span>;
  return <span className="text-[var(--accent-cyan)] tabular-nums">剩余 {fmtDhms(rem)}</span>;
};
