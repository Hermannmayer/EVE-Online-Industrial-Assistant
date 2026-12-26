/** 经典 MER 面板的五大贸易枢纽快照状态卡。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge, RhineCard } from "../../../../components/ui/RhineControls";
import type { MerHubStatus } from "../../types/legacyMer";

interface LegacyMerHubStatusCardProps {
  hubs: MerHubStatus[];
}

export const LegacyMerHubStatusCard: React.FC<LegacyMerHubStatusCardProps> = ({ hubs }) => {
  const { t } = useTranslation();
  return (
    <RhineCard title={t("monitor.mer.hubsTitle")} className="shrink-0">
      <div className="px-3 py-2 flex flex-wrap items-center gap-2" style={{ fontSize: "var(--fs-sm)" }}>
        {hubs.length === 0 ? (
          <span className="text-[var(--text-secondary)]">{t("monitor.mer.hubsEmpty")}</span>
        ) : (
          hubs.map((h) => (
            <RhineBadge key={h.hub} tone={h.short ? "yellow" : "green"} className="gap-1.5">
              <span className="font-semibold">{h.hub}</span>
                <span>{t("monitor.common.days", { days: h.days })}</span>
              {h.last && <span className="opacity-75">· {h.last}</span>}
              {h.short && <span>{t("monitor.mer.hubShort")}</span>}
            </RhineBadge>
          ))
        )}
      </div>
    </RhineCard>
  );
};
