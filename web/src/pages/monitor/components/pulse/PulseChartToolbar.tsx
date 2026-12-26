/** 市场脉搏图表舞台的工具栏。 */

import React from "react";
import { RhineButton } from "../../../../components/ui/RhineControls";

export const PulseChartToolbar: React.FC<{
  chartMode: "trend" | "kline";
  showScissors: boolean;
  showMa5: boolean;
  showMa10: boolean;
  showMa20: boolean;
  canShowKline: boolean;
  onShowTrend: () => void;
  onShowKline: () => void;
  onToggleScissors: () => void;
  onShowMa5Change: (checked: boolean) => void;
  onShowMa10Change: (checked: boolean) => void;
  onShowMa20Change: (checked: boolean) => void;
}> = ({
  chartMode,
  showScissors,
  showMa5,
  showMa10,
  showMa20,
  canShowKline,
  onShowTrend,
  onShowKline,
  onToggleScissors,
  onShowMa5Change,
  onShowMa10Change,
  onShowMa20Change,
}) => (
  <div className="flex flex-wrap items-center gap-1">
    <RhineButton
      size="compact"
      variant={chartMode === "trend" ? "primary" : "default"}
      onClick={onShowTrend}
    >
      板块走势
    </RhineButton>
    <RhineButton
      size="compact"
      variant={chartMode === "kline" ? "primary" : "default"}
      disabled={!canShowKline}
      onClick={onShowKline}
    >
      单品 K 线
    </RhineButton>
    {chartMode === "trend" ? (
      <RhineButton
        size="compact"
        variant={showScissors ? "primary" : "default"}
        onClick={onToggleScissors}
      >
        成品/原料对比
      </RhineButton>
    ) : (
      <>
        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)] px-1" style={{ fontSize: "var(--fs-xs)" }}>
          <input type="checkbox" checked={showMa5} onChange={(e) => onShowMa5Change(e.target.checked)} className="accent-[var(--primary)]" />
          MA5
        </label>
        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)] px-1" style={{ fontSize: "var(--fs-xs)" }}>
          <input type="checkbox" checked={showMa10} onChange={(e) => onShowMa10Change(e.target.checked)} className="accent-[var(--primary)]" />
          MA10
        </label>
        <label className="inline-flex items-center gap-1 text-[var(--text-secondary)] px-1" style={{ fontSize: "var(--fs-xs)" }}>
          <input type="checkbox" checked={showMa20} onChange={(e) => onShowMa20Change(e.target.checked)} className="accent-[var(--primary)]" />
          MA20
        </label>
      </>
    )}
  </div>
);
