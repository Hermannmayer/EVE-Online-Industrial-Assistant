/**
 * LauncherWindow 的 L2 产线占用面板：标题栏折叠与占用条列表。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton } from "../../../../components/ui/RhineControls";
import type { OccupancyRow } from "../types";
import { CapacityRowBar } from "./CapacityRowBar";

export interface LauncherOccupancyPanelProps {
  showOccupancy: boolean;
  setShowOccupancy: React.Dispatch<React.SetStateAction<boolean>>;
  occupancyRows: OccupancyRow[];
  slotTotal: number;
  occupancySummary?: string;
}

export const LauncherOccupancyPanel: React.FC<LauncherOccupancyPanelProps> = ({
  showOccupancy,
  setShowOccupancy,
  occupancyRows,
  slotTotal,
  occupancySummary,
}) => {
  const { t } = useTranslation();
  return (
    <div className="shrink-0 space-y-1">
      <div className="flex items-center gap-2 px-1 h-6">
        <RhineButton
          size="compact"
          onClick={() => setShowOccupancy((v) => !v)}
          className="w-6 px-0 justify-center"
          title={t("windows.launcher.occupancy.collapseTitle")}
        >
          {showOccupancy ? "−" : "+"}
        </RhineButton>
        <span className="text-[12px] font-medium text-[var(--text-primary)]">
          {t("windows.launcher.occupancy.title")}
        </span>
        <span className="text-[11px] text-[var(--text-secondary)] truncate">{occupancySummary ?? ""}</span>
      </div>
      {showOccupancy && occupancyRows.length > 0 && (
        <div className="space-y-0.5 max-h-[138px] overflow-auto px-0.5">
          {occupancyRows.map((r) => (
            <CapacityRowBar key={r.name} row={r} slotTotal={slotTotal} />
          ))}
        </div>
      )}
    </div>
  );
};
