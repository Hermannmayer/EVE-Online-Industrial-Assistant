/** AI 投资简报面板顶部的作用域切换、生成按钮与状态徽标工具栏。 */

import React from "react";
import { RhineBadge, RhineButton } from "../../../../components/ui/RhineControls";
import type { BriefScope, GenerateResponse } from "../../types/aiInvestment";
import { SCOPE_OPTIONS } from "./aiInvestmentUtils";

export const AiInvestmentToolbar: React.FC<{
  scope: BriefScope;
  onScopeChange: (scope: BriefScope) => void;
  generating: boolean;
  elapsedSec: number;
  brief: GenerateResponse | null;
  alertCount: number;
  onGenerate: () => Promise<void>;
}> = ({ scope, onScopeChange, generating, elapsedSec, brief, alertCount, onGenerate }) => (
  <div className="shrink-0 flex items-center flex-wrap gap-2">
    <div className="flex items-center gap-1">
      {SCOPE_OPTIONS.map((opt) => (
        <RhineButton
          key={opt.key}
          size="compact"
          variant={scope === opt.key ? "primary" : "default"}
          onClick={() => onScopeChange(opt.key)}
        >
          {opt.label}
        </RhineButton>
      ))}
    </div>

    <RhineButton
      variant="primary"
      disabled={generating}
      onClick={() => void onGenerate()}
    >
      {generating ? `研判生成中…（${elapsedSec}s）` : "生成 AI 市场研判"}
    </RhineButton>

    <RhineBadge tone={brief?.degraded ? "yellow" : brief ? "green" : "neutral"}>
      {brief
        ? `${brief.mode_label}${brief.updated_at ? ` · ${brief.updated_at}` : ""}`
        : "待生成"}
    </RhineBadge>

    {alertCount === 0 && (
      <RhineBadge tone="neutral" className="ml-auto">
        当前无 0-Token 告警
      </RhineBadge>
    )}
  </div>
);
