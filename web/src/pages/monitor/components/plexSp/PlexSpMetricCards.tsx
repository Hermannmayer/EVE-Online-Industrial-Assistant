/** PLEX 与 SP 面板顶部的四张晴雨表指标卡。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { fmtIsk } from "../../../../lib/api";
import { RhineBadge } from "../../../../components/ui/RhineControls";
import type { PlexResponse } from "../../types/plexSp";
import { fmtSignedIsk, fmtSignedPct, pctToneBadge, valueToneClass } from "./plexSpFormat";

interface PlexSpMetricCardsProps {
  data: PlexResponse | null;
}

export const PlexSpMetricCards: React.FC<PlexSpMetricCardsProps> = ({ data }) => {
  const { t } = useTranslation();
  const pct90 = data?.percentiles?.pct_90d;
  const pct365 = data?.percentiles?.pct_365d;
  const low365 = data?.percentiles?.low_365d;
  const high365 = data?.percentiles?.high_365d;

  return (
    <div className="shrink-0 grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-2">
      <div className="bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] p-2.5 flex flex-col gap-1 min-w-0">
        <div className="flex items-center justify-between gap-1" style={{ fontSize: "var(--fs-sm)" }}>
          <span className="text-[var(--text-secondary)] truncate">{t("monitor.plex.plexMetricTitle")}</span>
          <div className="flex items-center gap-1 shrink-0">
            <RhineBadge tone={pctToneBadge(pct90)} className="py-0 text-[10px]">
              90d {pct90 !== null && pct90 !== undefined ? `${pct90.toFixed(0)}%` : "—"}
            </RhineBadge>
            <RhineBadge tone={pctToneBadge(pct365)} className="py-0 text-[10px]">
              {t("monitor.plex.yearBadge", {
                pct: pct365 !== null && pct365 !== undefined ? `${pct365.toFixed(0)}%` : "—",
              })}
            </RhineBadge>
          </div>
        </div>
        <div className="text-[var(--text-bright)] font-bold tabular-nums truncate" style={{ fontSize: "var(--fs-xl)" }}>
          {fmtIsk(data?.plex_price, 2)} <span className="text-[var(--text-secondary)] font-normal text-[11px]">ISK</span>
        </div>
        <div className="text-[var(--text-primary)] tabular-nums truncate" style={{ fontSize: "var(--fs-sm)" }}>
          {t("monitor.plex.omegaMonthlyLine", { price: fmtIsk(data?.omega_monthly_isk, 0) })}
        </div>
        <div className={`tabular-nums truncate ${valueToneClass(data?.plex_chg_7d)}`} style={{ fontSize: "var(--fs-xs)" }}>
          {t("monitor.plex.sevenDayLine", { pct: fmtSignedPct(data?.plex_chg_7d, 2) })}
          {low365 && high365
            ? t("monitor.plex.yearRange", { low: fmtIsk(low365, 2), high: fmtIsk(high365, 2) })
            : ""}
        </div>
      </div>

      <div className="bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] p-2.5 flex flex-col gap-1 min-w-0">
        <span className="text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-sm)" }}>
          {t("monitor.plex.extractorCardTitle")}
        </span>
        <div className="text-[var(--text-primary)] font-bold tabular-nums truncate" style={{ fontSize: "var(--fs-xl)" }}>
          {fmtIsk(data?.extractor_price, 0)} <span className="text-[var(--text-secondary)] font-normal text-[11px]">ISK</span>
        </div>
        <div className={`tabular-nums truncate ${valueToneClass(data?.extractor_chg_7d)}`} style={{ fontSize: "var(--fs-sm)" }}>
          {t("monitor.plex.sevenDayLine", { pct: fmtSignedPct(data?.extractor_chg_7d, 2) })}
        </div>
        <div className="text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-xs)" }}>
          {t("monitor.plex.jitaAvgTrade")}
        </div>
      </div>

      <div className="bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] p-2.5 flex flex-col gap-1 min-w-0">
        <span className="text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-sm)" }}>
          {t("monitor.plex.injectorCardTitle")}
        </span>
        <div className="text-[var(--text-primary)] font-bold tabular-nums truncate" style={{ fontSize: "var(--fs-xl)" }}>
          {fmtIsk(data?.injector_price, 0)} <span className="text-[var(--text-secondary)] font-normal text-[11px]">ISK</span>
        </div>
        <div className={`tabular-nums truncate ${valueToneClass(data?.injector_chg_7d)}`} style={{ fontSize: "var(--fs-sm)" }}>
          {t("monitor.plex.sevenDayLine", { pct: fmtSignedPct(data?.injector_chg_7d, 2) })}
        </div>
        <div className="text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-xs)" }}>
          {t("monitor.plex.jitaAvgTrade")}
        </div>
      </div>

      <div className="bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] p-2.5 flex flex-col gap-1 min-w-0">
        <span className="text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-sm)" }}>
          {t("monitor.plex.brainProfitTitle")}
        </span>
        <div
          className={`font-bold tabular-nums truncate ${valueToneClass(data?.single_slot_monthly_gross ?? data?.brain_net_profit)}`}
          style={{ fontSize: "var(--fs-xl)" }}
        >
          {fmtSignedIsk(data?.single_slot_monthly_gross ?? data?.brain_net_profit, 0)}
        </div>
        <div className={`tabular-nums truncate ${valueToneClass(data?.brain_net_profit)}`} style={{ fontSize: "var(--fs-sm)" }}>
          {t("monitor.plex.singleTubeNetAfterTaxLabel")}{fmtSignedIsk(data?.brain_net_profit, 0)}
          {data?.brain_margin_pct != null ? ` (${fmtSignedPct(data.brain_margin_pct, 1)})` : ""}
        </div>
        <div className="text-[var(--text-secondary)] tabular-nums truncate" style={{ fontSize: "var(--fs-xs)" }}>
          {t("monitor.plex.breakevenLabel")}{fmtIsk(data?.breakeven_plex_isk, 2)}/PLEX
          {data?.skill_farm_monthly_net != null
            ? t("monitor.plex.monthlyNetSuffix", { value: fmtSignedIsk(data.skill_farm_monthly_net, 0) })
            : ""}
        </div>
      </div>
    </div>
  );
};
