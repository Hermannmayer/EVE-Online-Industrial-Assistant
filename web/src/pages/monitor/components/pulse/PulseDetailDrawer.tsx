/** 市场脉搏单品详情抽屉展示组件。 */

import React from "react";
import type { PulseDetailDrawerProps } from "../../types/pulse";
import { usePulseDetailDrawer } from "../../hooks/usePulseDetailDrawer";
import { PulseDetailHeader } from "./PulseDetailHeader";
import { PulseDetailChartCard } from "./PulseDetailChartCard";
import { PulseAdviceCard } from "./PulseAdviceCard";
import { PulseTransmissionTable } from "./PulseTransmissionTable";

export const PulseDetailDrawer: React.FC<PulseDetailDrawerProps> = ({
  open,
  typeId,
  name,
  regionId,
  onClose,
  onSelectItem,
  onAskAi,
}) => {
  const panel = usePulseDetailDrawer({ open, typeId, name, regionId, onClose, onAskAi });

  if (!open || !typeId) return null;

  return (
    <div className="fixed inset-0 z-[90] flex justify-end">
      <div
        className="absolute inset-0 bg-black/45 backdrop-blur-[1px]"
        onClick={onClose}
      />

      <div
        className={`relative z-10 h-full flex flex-col bg-[var(--bg-dark)] border-l border-[var(--border)] shadow-2xl transition-all duration-150 ${
          panel.fullscreen ? "w-full" : "w-full max-w-[660px]"
        }`}
      >
        <div className="rhine-scanbar w-full shrink-0" />

        <PulseDetailHeader
          typeId={typeId}
          displayName={panel.displayName}
          data={panel.data}
          fullscreen={panel.fullscreen}
          onCopyMultibuy={panel.handleCopyMultibuy}
          onAskAi={panel.handleAskAi}
          onToggleFullscreen={panel.toggleFullscreen}
          onClose={onClose}
        />

        <div className="flex-1 min-h-0 overflow-auto p-3 flex flex-col gap-2.5">
          <PulseDetailChartCard
            chartType={panel.chartType}
            days={panel.days}
            fullscreen={panel.fullscreen}
            loading={panel.loading}
            data={panel.data}
            chartOption={panel.chartOption}
            effectiveRefs={panel.effectiveRefs}
            onSelectChartType={panel.setChartType}
            onSelectDays={panel.setDays}
          />

          {panel.advice && panel.advice.verdict && (
            <PulseAdviceCard advice={panel.advice} vMeta={panel.vMeta} />
          )}

          <PulseTransmissionTable data={panel.data} loading={panel.loading} onSelectItem={onSelectItem} />
        </div>
      </div>
    </div>
  );
};
