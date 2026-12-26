/** AI 投资简报面板的交易画像偏好编辑卡展示组件。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge, RhineButton, RhineCard } from "../../../../components/ui/RhineControls";
import type { TradingProfile } from "../../types/aiInvestment";
import { CAPITAL_OPTIONS, FOCUS_OPTIONS, RISK_OPTIONS } from "./aiInvestmentUtils";

export const AiInvestmentProfileCard: React.FC<{
  profile: TradingProfile;
  savingProfile: boolean;
  onUpdateProfile: (patch: Partial<TradingProfile>) => Promise<void>;
}> = ({ profile, savingProfile, onUpdateProfile }) => {
  const { t } = useTranslation();
  return (
    <RhineCard
      title={t("monitor.ai.profileTitle")}
      extra={
        savingProfile ? (
          <RhineBadge tone="cyan">{t("monitor.common.saving")}</RhineBadge>
        ) : (
          <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
            {t("monitor.ai.autoSaveHint")}
          </span>
        )
      }
      className="shrink-0"
    >
      <div className="px-3 py-2 flex flex-wrap items-center gap-x-5 gap-y-2" style={{ fontSize: "var(--fs-sm)" }}>
        <div className="flex items-center gap-1">
          <span className="text-[var(--text-secondary)] mr-1">{t("monitor.ai.capitalLabel")}</span>
          {CAPITAL_OPTIONS.map((opt) => (
            <RhineButton
              key={opt.key}
              size="compact"
              variant={profile.capital === opt.key ? "primary" : "default"}
              onClick={() => void onUpdateProfile({ capital: opt.key })}
            >
              {t(opt.labelKey)}
            </RhineButton>
          ))}
        </div>

        <div className="flex items-center gap-1">
          <span className="text-[var(--text-secondary)] mr-1">{t("monitor.ai.focusLabel")}</span>
          {FOCUS_OPTIONS.map((opt) => (
            <RhineButton
              key={opt.key}
              size="compact"
              variant={profile.focus === opt.key ? "primary" : "default"}
              onClick={() => void onUpdateProfile({ focus: opt.key })}
            >
              {t(opt.labelKey)}
            </RhineButton>
          ))}
        </div>

        <div className="flex items-center gap-1">
          <span className="text-[var(--text-secondary)] mr-1">{t("monitor.ai.riskLabel")}</span>
          {RISK_OPTIONS.map((opt) => (
            <RhineButton
              key={opt.key}
              size="compact"
              variant={profile.risk === opt.key ? "primary" : "default"}
              onClick={() => void onUpdateProfile({ risk: opt.key })}
            >
              {t(opt.labelKey)}
            </RhineButton>
          ))}
        </div>
      </div>
    </RhineCard>
  );
};
