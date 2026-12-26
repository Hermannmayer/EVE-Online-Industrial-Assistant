/** 市场脉搏商贸机会信号卡片。 */

import React from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import { RhineCard } from "../../../../components/ui/RhineControls";
import { RhineDataTable, type TableContextItem } from "../../../../components/table/RhineDataTable";
import type { MoverRow } from "../../types/pulse";
import { PulseMoverToolbar } from "./PulseMoverToolbar";
import { PulseSignalTabs } from "./PulseSignalTabs";

export const PulseSignalCard: React.FC<{
  minDailyIsk: number;
  salesTax: number | null;
  brokerFee: number | null;
  signalTab: "pullback" | "volume" | "spread";
  signals: {
    pullback_materials: MoverRow[];
    volume_spikes: MoverRow[];
    net_spread_ops: MoverRow[];
  };
  activeSignalRows: MoverRow[];
  moverColumns: ColumnDef<MoverRow, unknown>[];
  loading: boolean;
  signalExplain: string;
  onSelectMinDailyIsk: (value: number) => void;
  onSelectSignalTab: (tab: "pullback" | "volume" | "spread") => void;
  onMoverRowClick: (row: MoverRow) => void;
  getMoverContextMenu: (row: MoverRow, selected: MoverRow[]) => TableContextItem<MoverRow>[];
}> = ({
  minDailyIsk,
  salesTax,
  brokerFee,
  signalTab,
  signals,
  activeSignalRows,
  moverColumns,
  loading,
  signalExplain,
  onSelectMinDailyIsk,
  onSelectSignalTab,
  onMoverRowClick,
  getMoverContextMenu,
}) => {
  const { t } = useTranslation();
  const minDailyAmount = Math.round(minDailyIsk / 100_000_000);
  return (
  <RhineCard
    title={t("monitor.pulse.signalCardTitle", { amount: minDailyAmount })}
    className="xl:col-span-3 h-full min-h-[330px]"
    extra={
      <PulseMoverToolbar
        minDailyIsk={minDailyIsk}
        salesTax={salesTax}
        brokerFee={brokerFee}
        onSelectMinDailyIsk={onSelectMinDailyIsk}
      />
    }
  >
    <div className="h-full flex flex-col gap-1.5 p-2 min-h-0">
      <PulseSignalTabs
        signalTab={signalTab}
        pullbackCount={signals.pullback_materials.length}
        volumeCount={signals.volume_spikes.length}
        spreadCount={signals.net_spread_ops.length}
        signalExplain={signalExplain}
        onSelectSignalTab={onSelectSignalTab}
      />

      <div className="flex-1 min-h-0 overflow-y-auto border border-[var(--border)]/60 rounded-[2px]">
        <RhineDataTable
          data={activeSignalRows}
          columns={moverColumns}
          persistKey={`pulse_movers_${signalTab}`}
          emptyText={loading ? t("monitor.pulse.scanningSignals") : t("monitor.pulse.noSignals")}
          onRowClick={onMoverRowClick}
          getContextMenu={getMoverContextMenu}
        />
      </div>
    </div>
  </RhineCard>
  );
};
