/** AI 投资简报面板的交易画像偏好编辑卡展示组件。 */

import React from "react";
import { RhineBadge, RhineButton, RhineCard } from "../../../../components/ui/RhineControls";
import type { TradingProfile } from "../../types/aiInvestment";
import { CAPITAL_OPTIONS, FOCUS_OPTIONS, RISK_OPTIONS } from "./aiInvestmentUtils";

export const AiInvestmentProfileCard: React.FC<{
  profile: TradingProfile;
  savingProfile: boolean;
  onUpdateProfile: (patch: Partial<TradingProfile>) => Promise<void>;
}> = ({ profile, savingProfile, onUpdateProfile }) => (
  <RhineCard
    title="交易画像偏好"
    extra={
      savingProfile ? (
        <RhineBadge tone="cyan">保存中...</RhineBadge>
      ) : (
        <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
          点击即自动保存
        </span>
      )
    }
    className="shrink-0"
  >
    <div className="px-3 py-2 flex flex-wrap items-center gap-x-5 gap-y-2" style={{ fontSize: "var(--fs-sm)" }}>
      <div className="flex items-center gap-1">
        <span className="text-[var(--text-secondary)] mr-1">流动资金：</span>
        {CAPITAL_OPTIONS.map((opt) => (
          <RhineButton
            key={opt.key}
            size="compact"
            variant={profile.capital === opt.key ? "primary" : "default"}
            onClick={() => void onUpdateProfile({ capital: opt.key })}
          >
            {opt.label}
          </RhineButton>
        ))}
      </div>

      <div className="flex items-center gap-1">
        <span className="text-[var(--text-secondary)] mr-1">主攻方向：</span>
        {FOCUS_OPTIONS.map((opt) => (
          <RhineButton
            key={opt.key}
            size="compact"
            variant={profile.focus === opt.key ? "primary" : "default"}
            onClick={() => void onUpdateProfile({ focus: opt.key })}
          >
            {opt.label}
          </RhineButton>
        ))}
      </div>

      <div className="flex items-center gap-1">
        <span className="text-[var(--text-secondary)] mr-1">风险偏好：</span>
        {RISK_OPTIONS.map((opt) => (
          <RhineButton
            key={opt.key}
            size="compact"
            variant={profile.risk === opt.key ? "primary" : "default"}
            onClick={() => void onUpdateProfile({ risk: opt.key })}
          >
            {opt.label}
          </RhineButton>
        ))}
      </div>
    </div>
  </RhineCard>
);
