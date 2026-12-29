/** 市场脉搏交易信号与生产计划成本影响面板展示组件。 */

import React from "react";
import type { PulseMoverTablesProps } from "../../types/pulse";
import { usePulseMoverTables } from "../../hooks/usePulseMoverTables";
import { PulseSignalCard } from "./PulseSignalCard";
import { PulsePlanImpactCard } from "./PulsePlanImpactCard";

export const PulseMoverTables: React.FC<PulseMoverTablesProps> = ({
  regionId,
  refreshToken = 0,
  isActive = true,
  onSelectItem,
}) => {
  const panel = usePulseMoverTables({ regionId, refreshToken, isActive, onSelectItem });

  return (
    <div className="grid grid-cols-1 xl:grid-cols-5 gap-2 flex-1 min-h-[330px]">
      <PulseSignalCard
        minDailyIsk={panel.minDailyIsk}
        salesTax={panel.taxInfo.salesTax}
        brokerFee={panel.taxInfo.brokerFee}
        signalTab={panel.signalTab}
        signals={panel.signals}
        activeSignalRows={panel.activeSignalRows}
        moverColumns={panel.moverColumns}
        loading={panel.loading}
        signalExplain={panel.signalExplain}
        onSelectMinDailyIsk={panel.setMinDailyIsk}
        onSelectSignalTab={panel.setSignalTab}
        onMoverRowClick={panel.handleMoverRowClick}
        getMoverContextMenu={panel.getMoverContextMenu}
      />

      <PulsePlanImpactCard
        planImpacts={panel.planImpacts}
        affectedAlerts={panel.affectedAlerts}
        planColumns={panel.planColumns}
        alertColumns={panel.alertColumns}
        loading={panel.loading}
        onPlanRowClick={panel.handlePlanRowClick}
        onAlertRowClick={panel.handleAlertRowClick}
      />
    </div>
  );
};
