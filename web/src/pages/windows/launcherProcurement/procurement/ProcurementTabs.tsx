/**
 * ProcurementWindow 的 3 栏采购页签：挂买单、拖卖单、缺蓝图与分组复制。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton, RhineTabs } from "../../../../components/ui/RhineControls";
import { fmtIsk } from "../../../../lib/api";
import type { MissingBlueprintRow, ProcurementRow } from "../types";

export interface ProcurementTabsProps {
  procTab: "buy" | "sell" | "blueprints";
  setProcTab: React.Dispatch<React.SetStateAction<"buy" | "sell" | "blueprints">>;
  buyOrderRows: ProcurementRow[];
  sellOrderRows: ProcurementRow[];
  missingBlueprints: MissingBlueprintRow[];
  buyOrderTotal: number;
  sellOrderTotal: number;
  copyGroup: (rows: ProcurementRow[], label: string) => Promise<void>;
}

export const ProcurementTabs: React.FC<ProcurementTabsProps> = ({
  procTab,
  setProcTab,
  buyOrderRows,
  sellOrderRows,
  missingBlueprints,
  buyOrderTotal,
  sellOrderTotal,
  copyGroup,
}) => {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col gap-1.5 shrink-0 px-0.5 text-[11px]">
      <RhineTabs
        variant="segmented"
        value={procTab}
        onChange={setProcTab}
        items={[
          {
            key: "buy",
            label: t("windows.procurement.tabs.buyTab", {
              count: buyOrderRows.length,
              total: fmtIsk(buyOrderTotal, 2),
            }),
          },
          {
            key: "sell",
            label: t("windows.procurement.tabs.sellTab", {
              count: sellOrderRows.length,
              total: fmtIsk(sellOrderTotal, 2),
            }),
          },
          {
            key: "blueprints",
            label: t("windows.procurement.tabs.blueprintsTab", { count: missingBlueprints.length }),
          },
        ]}
      />
      {(procTab === "buy" || procTab === "sell") && (
        <div className="flex items-center justify-end">
          {procTab === "buy" && (
            <RhineButton
              size="compact"
              icon="copy"
              onClick={() => void copyGroup(buyOrderRows, t("windows.procurement.tabs.buyListLabel"))}
            >
              {t("windows.procurement.tabs.copyBuy")}
            </RhineButton>
          )}
          {procTab === "sell" && (
            <RhineButton
              size="compact"
              icon="copy"
              onClick={() => void copyGroup(sellOrderRows, t("windows.procurement.tabs.sellListLabel"))}
            >
              {t("windows.procurement.tabs.copySell")}
            </RhineButton>
          )}
        </div>
      )}
    </div>
  );
};
