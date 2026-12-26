/** 市场脉搏单品详情抽屉的 1-Tick 市场挂单建议卡。 */

import React from "react";
import { fmtIsk, fmtNum } from "../../../../lib/api";
import { RhineBadge, RhineCard } from "../../../../components/ui/RhineControls";
import type { AdviceData } from "../../types/pulse";
import { fmtPct } from "./pulseFormat";

export const PulseAdviceCard: React.FC<{
  advice: AdviceData;
  vMeta: { label: string; tone: string };
}> = ({ advice, vMeta }) => (
  <RhineCard title="1-Tick 市场挂单建议">
    <div className="p-2.5 flex flex-col gap-2" style={{ fontSize: "var(--fs-sm)" }}>
      <div className="flex items-center justify-between gap-2">
        <span className={`font-semibold ${vMeta.tone}`} style={{ fontSize: "var(--fs-base)" }}>
          {advice.title || vMeta.label}
        </span>
        {advice.percentile_90d !== null && advice.percentile_90d !== undefined && (
          <RhineBadge tone="cyan">90日分位 {advice.percentile_90d.toFixed(0)}%</RhineBadge>
        )}
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 gap-1.5 tabular-nums">
        <div className="px-2 py-1 rounded-[2px] bg-[var(--bg-surface-light)]/70 border border-[var(--border)]/60">
          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>建议买单</div>
          <div className="font-semibold text-[var(--accent-green)]">{fmtIsk(advice.suggestedBuyPrice, 2)}</div>
        </div>
        <div className="px-2 py-1 rounded-[2px] bg-[var(--bg-surface-light)]/70 border border-[var(--border)]/60">
          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>建议卖单</div>
          <div className="font-semibold text-[var(--accent-yellow)]">{fmtIsk(advice.suggestedSellPrice, 2)}</div>
        </div>
        <div className="px-2 py-1 rounded-[2px] bg-[var(--bg-surface-light)]/70 border border-[var(--border)]/60">
          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>净价差 / 来回费</div>
          <div className="font-semibold text-[var(--text-primary)]">
            {fmtPct(advice.net_spread_pct)} / {advice.roundTripFeePct !== null && advice.roundTripFeePct !== undefined ? `${advice.roundTripFeePct.toFixed(2)}%` : "—"}
          </div>
        </div>
        <div className="px-2 py-1 rounded-[2px] bg-[var(--bg-surface-light)]/70 border border-[var(--border)]/60">
          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>日均成交量</div>
          <div className="font-medium">{fmtNum(advice.dayVolume, 1)}</div>
        </div>
        <div className="px-2 py-1 rounded-[2px] bg-[var(--bg-surface-light)]/70 border border-[var(--border)]/60">
          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>安全日吞吐</div>
          <div className="font-medium">{fmtNum(advice.safe_daily_volume, 1)}</div>
        </div>
        <div className="px-2 py-1 rounded-[2px] bg-[var(--bg-surface-light)]/70 border border-[var(--border)]/60">
          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>卖单排队天数</div>
          <div className="font-medium">
            {advice.turnDays !== null && advice.turnDays !== undefined ? `${advice.turnDays.toFixed(1)} 天` : "—"}
          </div>
        </div>
      </div>

      {advice.buyAdvice && (
        <div className="text-[var(--text-primary)]">
          <span className="text-[var(--accent-green)] font-semibold">买单：</span>
          {advice.buyAdvice}
        </div>
      )}
      {advice.sellAdvice && (
        <div className="text-[var(--text-primary)]">
          <span className="text-[var(--accent-yellow)] font-semibold">卖单：</span>
          {advice.sellAdvice}
        </div>
      )}

      {advice.reasons && advice.reasons.length > 0 && (
        <ul className="space-y-0.5 text-[var(--text-secondary)]">
          {advice.reasons.map((rs, idx) => (
            <li key={idx}>· {rs}</li>
          ))}
        </ul>
      )}

      <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
        {advice.caliber || ""} · 规则推导，不构成投资建议
      </div>
    </div>
  </RhineCard>
);
