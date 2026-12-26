/** PLEX 与 SP 面板的顶部引导条，展示数据口径与刷新、AI 诊断入口。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { fmtIsk } from "../../../../lib/api";
import { RhineBadge, RhineButton } from "../../../../components/ui/RhineControls";
import type { PlexResponse } from "../../types/plexSp";
import { fmtSignedIsk } from "./plexSpFormat";

interface PlexSpIntroBarProps {
  data: PlexResponse | null;
  loading: boolean;
  onRefresh: () => void;
  onAskAi?: (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => void;
}

export const PlexSpIntroBar: React.FC<PlexSpIntroBarProps> = ({ data, loading, onRefresh, onAskAi }) => {
  const { t } = useTranslation();
  const pct90 = data?.percentiles?.pct_90d;
  const pct365 = data?.percentiles?.pct_365d;

  return (
    <div
      className="shrink-0 flex items-center justify-between gap-2 px-2.5 py-1.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
      style={{ fontSize: "var(--fs-sm)" }}
    >
      <span className="text-[var(--text-secondary)]">
        {t("monitor.plex.intro")}
        {data?.price_basis_text ? ` · ${data.price_basis_text}` : ""}
      </span>
      <div className="flex items-center gap-1.5 shrink-0">
        {loading && <RhineBadge tone="cyan">{t("monitor.common.refreshing")}</RhineBadge>}
        <RhineButton size="compact" onClick={onRefresh}>
          {t("monitor.common.refresh")}
        </RhineButton>
        {onAskAi && (
          <RhineButton
            size="compact"
            onClick={() =>
              onAskAi(
                t("monitor.plex.aiPlexPrompt", {
                  price: fmtIsk(data?.plex_price, 2),
                  p90: pct90 ?? "—",
                  p365: pct365 ?? "—",
                  net: fmtSignedIsk(data?.brain_net_profit),
                  breakeven: fmtIsk(data?.breakeven_plex_isk, 2),
                }),
                [
                  { id: "44992", label: "PLEX", type: "item" },
                  { id: "40520", label: t("monitor.plex.largeSkillInjector"), type: "item" },
                ]
              )
            }
          >
            {t("monitor.plex.askAiDiagnose")}
          </RhineButton>
        )}
      </div>
    </div>
  );
};
