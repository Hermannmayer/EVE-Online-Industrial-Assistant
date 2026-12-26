/** AI 投资简报面板的今日市场简报摘要卡展示组件。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineCard } from "../../../../components/ui/RhineControls";

export const AiInvestmentSummaryCard: React.FC<{ summaryLines: string[] }> = ({ summaryLines }) => {
  const { t } = useTranslation();
  return (
    <RhineCard title={t("monitor.ai.summaryTitle")} className="shrink-0">
      <div className="px-3 py-2 flex flex-col gap-1.5" style={{ fontSize: "var(--fs-base)" }}>
        {summaryLines.length === 0 ? (
          <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            {t("monitor.ai.summaryEmpty")}
          </span>
        ) : (
          summaryLines.map((line, i) => (
            <div key={i} className="text-[var(--text-primary)] leading-relaxed">
              • {line}
            </div>
          ))
        )}
      </div>
    </RhineCard>
  );
};
