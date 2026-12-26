/** 决策工作台 Tab 与价格模式带：方案决策/缺料采购/参数与工具、省钱门槛、材料定价口径。 */

import React from "react";
import { useTranslation } from "react-i18next";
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
  const { t } = useTranslation();
  const tabDecisionLabel = t("industry.workbench.tabDecision");
  const tabProcurementLabel = t("industry.workbench.tabProcurement");
  const tabParamsLabel = t("industry.workbench.tabParams");
  return (
    <div className="px-2 py-1.5 border-b border-[var(--border)] flex items-center justify-between gap-2 bg-[var(--bg-surface)]">
      <div className="flex items-center gap-1">
        <RhineButton
          size="compact"
          variant={tab === "decision" ? "primary" : "default"}
          onClick={() => onTabChange("decision")}
          title={tabDecisionLabel}
        >
          {tabDecisionLabel}
        </RhineButton>
        <RhineButton
          size="compact"
          variant={tab === "procurement" ? "primary" : "default"}
          onClick={() => onTabChange("procurement")}
          title={tabProcurementLabel}
        >
          {tabProcurementLabel}
        </RhineButton>
        <RhineButton
          size="compact"
          variant={tab === "params" ? "primary" : "default"}
          onClick={() => onTabChange("params")}
          title={tabParamsLabel}
        >
          {tabParamsLabel}
        </RhineButton>
      </div>
      <div className="flex items-center gap-1">
        <select
          value={String(minSavePct)}
          onChange={(e) => onMinSavePctChange(Number(e.target.value))}
          className="h-6 px-1 text-[11px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
          title={t("industry.workbench.minSaveTip")}
        >
          <option value="0">{t("industry.workbench.minSave0")}</option>
          <option value="5">{t("industry.workbench.minSave5")}</option>
          <option value="10">{t("industry.workbench.minSave10")}</option>
          <option value="15">{t("industry.workbench.minSave15")}</option>
        </select>
        <select
          value={priceMode}
          onChange={(e) => onPriceModeChange(e.target.value as "tiered" | "sell" | "buy")}
          className="h-6 px-1.5 text-[11px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
          title={t("industry.workbench.priceModeTip")}
        >
          <option value="tiered">{t("industry.price.modeTiered")}</option>
          <option value="sell">{t("industry.price.modeSellAll")}</option>
          <option value="buy">{t("industry.price.modeBuyAll")}</option>
        </select>
      </div>
    </div>
  );
};
