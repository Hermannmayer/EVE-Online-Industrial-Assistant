/** 经典 MER 面板的量价/市场宽度与背离度卡片。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { fmtIsk } from "../../../../lib/api";
import { RhineBadge, RhineCard } from "../../../../components/ui/RhineControls";
import type { MerBreadth } from "../../types/legacyMer";
import { fmtPct, pctToneClass } from "./legacyMerFormat";

interface LegacyMerBreadthCardProps {
  breadth: MerBreadth | undefined;
}

export const LegacyMerBreadthCard: React.FC<LegacyMerBreadthCardProps> = ({ breadth }) => {
  const { t } = useTranslation();
  return (
    <RhineCard title={t("monitor.mer.breadthTitle")} className="shrink-0">
      <div
        className="px-3 py-2 flex flex-wrap items-center gap-4 tabular-nums"
        style={{ fontSize: "var(--fs-base)" }}
      >
        <div>
          <span className="text-[var(--text-secondary)] mr-1.5">{t("monitor.mer.anchorDate")}</span>
          <span className="text-[var(--text-bright)]">{breadth?.date || "—"}</span>
        </div>
        <div>
          <span className="text-[var(--text-secondary)] mr-1.5">{t("monitor.mer.dailyTurnover")}</span>
          <span className="text-[var(--text-bright)] font-semibold">{fmtIsk(breadth?.turnover, 2)} ISK</span>
          {breadth?.turnover_chg_pct !== null && breadth?.turnover_chg_pct !== undefined && (
            <span className={`ml-1.5 ${pctToneClass(breadth.turnover_chg_pct)}`} style={{ fontSize: "var(--fs-sm)" }}>
              {t("monitor.mer.turnoverChange", { change: fmtPct(breadth.turnover_chg_pct, 1) })}
            </span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <span className="text-[var(--accent-green)]">
            {t("monitor.mer.advancers", { value: breadth?.advancers ?? "—" })}
          </span>
          <span className="text-[var(--accent-red)]">
            {t("monitor.mer.decliners", { value: breadth?.decliners ?? "—" })}
          </span>
          <span className="text-[var(--text-secondary)]">
            {t("monitor.common.flat")} {breadth?.unchanged ?? "—"}
          </span>
        </div>
        {breadth?.divergence && breadth.divergence_message && (
          <RhineBadge tone="yellow">{breadth.divergence_message}</RhineBadge>
        )}
      </div>
    </RhineCard>
  );
};
