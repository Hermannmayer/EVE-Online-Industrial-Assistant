/** 市场脉搏单品详情抽屉的 1-Tick 市场挂单建议卡。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { fmtEvePrice, fmtNum } from "../../../../lib/api";
import { copyToClipboard } from "../../../../lib/desktop";
import { RhineBadge, RhineCard } from "../../../../components/ui/RhineControls";
import { useShellStore } from "../../../../stores/useShellStore";
import type { AdviceData } from "../../types/pulse";
import { fmtPct } from "./pulseFormat";

export const PulseAdviceCard: React.FC<{
  advice: AdviceData;
  vMeta: { label: string; tone: string };
}> = ({ advice, vMeta }) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const copyPrice = (val: number | null | undefined, label: string) => {
    if (val === null || val === undefined || !Number.isFinite(val) || val <= 0) return;
    const text = String(val);
    void copyToClipboard(text);
    pushToast(label, `${fmtEvePrice(val)} ISK`, "success");
  };
  return (
  <RhineCard title={t("monitor.pulse.adviceTitle")}>
    <div className="p-2.5 flex flex-col gap-2" style={{ fontSize: "var(--fs-sm)" }}>
      <div className="flex items-center justify-between gap-2">
        <span className={`font-semibold ${vMeta.tone}`} style={{ fontSize: "var(--fs-base)" }}>
          {advice.title || vMeta.label}
        </span>
        {advice.percentile_90d !== null && advice.percentile_90d !== undefined && (
          <RhineBadge tone="cyan">{t("monitor.pulse.p90d", { value: advice.percentile_90d.toFixed(0) })}</RhineBadge>
        )}
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 gap-1.5 tabular-nums">
        <button
          type="button"
          onClick={() => copyPrice(advice.suggestedBuyPrice, t("monitor.pulse.suggestedBuy"))}
          className="px-2 py-1 rounded-[2px] bg-[var(--bg-surface-light)]/70 border border-[var(--border)]/60 text-left hover:border-[var(--accent-green)] cursor-pointer"
          title={t("monitor.pulse.clickToCopyPrice")}
        >
          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>{t("monitor.pulse.suggestedBuy")}</div>
          <div className="font-semibold text-[var(--accent-green)]">{fmtEvePrice(advice.suggestedBuyPrice)}</div>
        </button>
        <button
          type="button"
          onClick={() => copyPrice(advice.suggestedSellPrice, t("monitor.pulse.suggestedSell"))}
          className="px-2 py-1 rounded-[2px] bg-[var(--bg-surface-light)]/70 border border-[var(--border)]/60 text-left hover:border-[var(--accent-yellow)] cursor-pointer"
          title={t("monitor.pulse.clickToCopyPrice")}
        >
          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>{t("monitor.pulse.suggestedSell")}</div>
          <div className="font-semibold text-[var(--accent-yellow)]">{fmtEvePrice(advice.suggestedSellPrice)}</div>
        </button>
        <div className="px-2 py-1 rounded-[2px] bg-[var(--bg-surface-light)]/70 border border-[var(--border)]/60">
          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>{t("monitor.pulse.netSpreadRoundTrip")}</div>
          <div className="font-semibold text-[var(--text-primary)]">
            {fmtPct(advice.net_spread_pct)} / {advice.roundTripFeePct !== null && advice.roundTripFeePct !== undefined ? `${advice.roundTripFeePct.toFixed(2)}%` : "—"}
          </div>
        </div>
        <div className="px-2 py-1 rounded-[2px] bg-[var(--bg-surface-light)]/70 border border-[var(--border)]/60">
          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>{t("monitor.pulse.dailyVolume")}</div>
          <div className="font-medium">{fmtNum(advice.dayVolume, 1)}</div>
        </div>
        <div className="px-2 py-1 rounded-[2px] bg-[var(--bg-surface-light)]/70 border border-[var(--border)]/60">
          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>{t("monitor.pulse.safeDailyThroughput")}</div>
          <div className="font-medium">{fmtNum(advice.safe_daily_volume, 1)}</div>
        </div>
        <div className="px-2 py-1 rounded-[2px] bg-[var(--bg-surface-light)]/70 border border-[var(--border)]/60">
          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>{t("monitor.pulse.sellQueueDays")}</div>
          <div className="font-medium">
            {advice.turnDays !== null && advice.turnDays !== undefined
                  ? t("monitor.common.days", { days: advice.turnDays.toFixed(1) })
              : "—"}
          </div>
        </div>
      </div>

      {advice.buyAdvice && (
        <div className="text-[var(--text-primary)]">
          <span className="text-[var(--accent-green)] font-semibold">{t("monitor.pulse.buyLabelColon")}</span>
          {advice.buyAdvice}
        </div>
      )}
      {advice.sellAdvice && (
        <div className="text-[var(--text-primary)]">
          <span className="text-[var(--accent-yellow)] font-semibold">{t("monitor.pulse.sellLabelColon")}</span>
          {advice.sellAdvice}
        </div>
      )}
      {advice.marketMakingAdvice && (
        <div className="text-[var(--text-primary)]">
          <span className="text-[var(--accent-cyan)] font-semibold">{t("monitor.pulse.marketMakingColon")}</span>
          {advice.marketMakingAdvice}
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
        {t("monitor.pulse.formulaDisclaimer", { caliber: advice.caliber || "" })}
      </div>
    </div>
  </RhineCard>
  );
};
