/** AI 投资简报面板的今日市场简报摘要卡展示组件。 */

import React from "react";
import { RhineCard } from "../../../../components/ui/RhineControls";

export const AiInvestmentSummaryCard: React.FC<{ summaryLines: string[] }> = ({ summaryLines }) => (
  <RhineCard title="今日 AI 市场简报" className="shrink-0">
    <div className="px-3 py-2 flex flex-col gap-1.5" style={{ fontSize: "var(--fs-base)" }}>
      {summaryLines.length === 0 ? (
        <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
          尚未生成研判，点击上方「生成 AI 市场研判」。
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
