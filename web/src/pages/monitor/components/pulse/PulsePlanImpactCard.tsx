/** 市场脉搏生产计划成本影响卡片。 */

import React from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import { RhineCard } from "../../../../components/ui/RhineControls";
import { RhineDataTable } from "../../../../components/table/RhineDataTable";
import type { AffectedAlertRow, PlanImpactRow } from "../../types/pulse";

export const PulsePlanImpactCard: React.FC<{
  planImpacts: PlanImpactRow[];
  affectedAlerts: AffectedAlertRow[];
  planColumns: ColumnDef<PlanImpactRow, unknown>[];
  alertColumns: ColumnDef<AffectedAlertRow, unknown>[];
  loading: boolean;
  onPlanRowClick: (row: PlanImpactRow) => void;
  onAlertRowClick: (row: AffectedAlertRow) => void;
}> = ({ planImpacts, affectedAlerts, planColumns, alertColumns, loading, onPlanRowClick, onAlertRowClick }) => {
  const { t } = useTranslation();
  return (
  <RhineCard title={t("monitor.pulse.planImpactTitle")} className="xl:col-span-2 h-full min-h-[330px]">
    <div className="h-full flex flex-col gap-1.5 p-2 min-h-0">
      <div className="shrink-0 text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-xs)" }}>
        {planImpacts.length > 0
          ? t("monitor.pulse.planImpactHint")
          : t("monitor.pulse.materialAlertHint")}
      </div>
      <div className="flex-1 min-h-0 overflow-y-auto border border-[var(--border)]/60 rounded-[2px]">
        {planImpacts.length > 0 ? (
          <RhineDataTable
            data={planImpacts}
            columns={planColumns}
            rowHeight={34}
            persistKey="pulse_plan_impacts"
            emptyText={t("monitor.pulse.noPlanImpact")}
            onRowClick={onPlanRowClick}
          />
        ) : (
          <RhineDataTable
            data={affectedAlerts}
            columns={alertColumns}
            persistKey="pulse_affected_alerts"
            emptyText={
              loading
                ? t("monitor.pulse.calculatingPlanImpact")
                : t("monitor.pulse.addPlanHint")
            }
            onRowClick={onAlertRowClick}
          />
        )}
      </div>
    </div>
  </RhineCard>
  );
};
