/** 决策工作台 Tab 与价格模式带：方案决策/缺料采购/参数与工具、省钱门槛、材料定价口径。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineSelect, RhineTabs } from "../../../components/ui/RhineControls";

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
  const { t } = useTranslation();
  const tabDecisionLabel = t("industry.workbench.tabDecision");
  const tabProcurementLabel = t("industry.workbench.tabProcurement");
  const tabParamsLabel = t("industry.workbench.tabParams");
  return (
    <div className="px-2 py-1.5 border-b border-[var(--border)] flex flex-col gap-1.5 bg-[var(--bg-surface)]">
      <RhineTabs
        variant="segmented"
        value={tab}
        onChange={onTabChange}
        items={[
          { key: "decision", label: tabDecisionLabel, title: tabDecisionLabel },
          { key: "procurement", label: tabProcurementLabel, title: tabProcurementLabel },
          { key: "params", label: tabParamsLabel, title: tabParamsLabel },
        ]}
      />
      <div className="flex items-center justify-end gap-1.5">
        <RhineSelect
          size="compact"
          value={String(minSavePct)}
          onChange={(val) => onMinSavePctChange(Number(val))}
          title={t("industry.workbench.minSaveTip")}
          options={[
            { value: "0", label: t("industry.workbench.minSave0") },
            { value: "5", label: t("industry.workbench.minSave5") },
            { value: "10", label: t("industry.workbench.minSave10") },
            { value: "15", label: t("industry.workbench.minSave15") },
          ]}
          className="w-[100px]"
        />
        <RhineSelect
          size="compact"
          value={priceMode}
          onChange={(val) => onPriceModeChange(val as "tiered" | "sell" | "buy")}
          title={t("industry.workbench.priceModeTip")}
          options={[
            { value: "tiered", label: t("industry.price.modeTiered") },
            { value: "sell", label: t("industry.price.modeSellAll") },
            { value: "buy", label: t("industry.price.modeBuyAll") },
          ]}
          className="w-[112px]"
        />
      </div>
    </div>
  );
};
