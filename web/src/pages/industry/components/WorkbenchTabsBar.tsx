/** 决策工作台 Tab 与价格模式带：方案决策/缺料采购/参数与工具、省钱门槛、材料定价口径。 */

import React from "react";
import { RhineButton } from "../../../components/ui/RhineControls";

export interface WorkbenchTabsBarProps {
  tab: "decision" | "procurement" | "params";
  onTabChange: (tab: "decision" | "procurement" | "params") => void;
  minSavePct: number;
  onMinSavePctChange: (value: number) => void;
  priceMode: "tiered" | "sell" | "buy";
  onPriceModeChange: (mode: "tiered" | "sell" | "buy") => void;
}

export const WorkbenchTabsBar: React.FC<WorkbenchTabsBarProps> = ({
  tab,
  onTabChange,
  minSavePct,
  onMinSavePctChange,
  priceMode,
  onPriceModeChange,
}) => {
  return (
    <div className="px-2 py-1.5 border-b border-[var(--border)] flex items-center justify-between gap-2 bg-[var(--bg-surface)]">
      <div className="flex items-center gap-1">
        <RhineButton size="compact" variant={tab === "decision" ? "primary" : "default"} onClick={() => onTabChange("decision")}>
          方案决策
        </RhineButton>
        <RhineButton size="compact" variant={tab === "procurement" ? "primary" : "default"} onClick={() => onTabChange("procurement")}>
          缺料采购
        </RhineButton>
        <RhineButton size="compact" variant={tab === "params" ? "primary" : "default"} onClick={() => onTabChange("params")}>
          参数与工具
        </RhineButton>
      </div>
      <div className="flex items-center gap-1">
        <select
          value={String(minSavePct)}
          onChange={(e) => onMinSavePctChange(Number(e.target.value))}
          className="h-6 px-1 text-[11px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
          title="自制推荐的最小省钱率门槛：低于此比例将推荐直接市场扫货省槽位"
        >
          <option value="0">&gt;0% 全自制</option>
          <option value="5">≥5% 推荐</option>
          <option value="10">≥10% 高毛利</option>
          <option value="15">≥15% 暴利件</option>
        </select>
        <select
          value={priceMode}
          onChange={(e) => onPriceModeChange(e.target.value as "tiered" | "sell" | "buy")}
          className="h-6 px-1.5 text-[11px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
          title="材料定价口径（与左侧主表实时同步）"
        >
          <option value="tiered">智能分级</option>
          <option value="sell">全卖单</option>
          <option value="buy">全买单</option>
        </select>
      </div>
    </div>
  );
};
