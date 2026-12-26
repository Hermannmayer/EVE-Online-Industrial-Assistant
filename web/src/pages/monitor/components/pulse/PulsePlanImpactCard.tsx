/** 市场脉搏生产计划成本影响卡片。 */

import React from "react";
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
}> = ({ planImpacts, affectedAlerts, planColumns, alertColumns, loading, onPlanRowClick, onAlertRowClick }) => (
  <RhineCard title="影响我的生产计划成本（近 7 日）" className="xl:col-span-2 h-full min-h-[330px]">
    <div className="h-full flex flex-col gap-1.5 p-2 min-h-0">
      <div className="shrink-0 text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-xs)" }}>
        {planImpacts.length > 0
          ? "活跃排产计划近 7 日原料成本与毛利变动；点击主因材料查看详情。"
          : "机库与活跃排产中近 7 日涨跌 ≥ 3% 的物料预警。"}
      </div>
      <div className="flex-1 min-h-0 overflow-y-auto border border-[var(--border)]/60 rounded-[2px]">
        {planImpacts.length > 0 ? (
          <RhineDataTable
            data={planImpacts}
            columns={planColumns}
            rowHeight={34}
            persistKey="pulse_plan_impacts"
            emptyText="暂无排产计划成本变动"
            onRowClick={onPlanRowClick}
          />
        ) : (
          <RhineDataTable
            data={affectedAlerts}
            columns={alertColumns}
            persistKey="pulse_affected_alerts"
            emptyText={
              loading
                ? "计算计划成本影响中..."
                : "在「工业生产」添加排产计划后自动追踪原料成本与毛利变动"
            }
            onRowClick={onAlertRowClick}
          />
        )}
      </div>
    </div>
  </RhineCard>
);
