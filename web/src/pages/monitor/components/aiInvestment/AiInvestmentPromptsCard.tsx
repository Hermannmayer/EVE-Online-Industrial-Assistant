/** AI 投资简报面板的快捷策略追问与自定义追问输入卡展示组件。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton, RhineCard, RhineInput } from "../../../../components/ui/RhineControls";
import type { AskAiHandler } from "../../types/aiInvestment";

export const AiInvestmentPromptsCard: React.FC<{
  scopeLabel: string;
  prompts: string[];
  customQuestion: string;
  onCustomQuestionChange: (value: string) => void;
  onAskAi?: AskAiHandler;
}> = ({ scopeLabel, prompts, customQuestion, onCustomQuestionChange, onAskAi }) => {
  const { t } = useTranslation();
  return (
    <RhineCard title={t("monitor.ai.promptsTitle", { scope: scopeLabel })} className="shrink-0">
      <div className="p-2.5 flex flex-col gap-2">
        <div className="flex flex-wrap gap-1.5">
          {prompts.map((q) => (
            <RhineButton
              key={q}
              size="compact"
              onClick={() => onAskAi?.(q)}
            >
              {q}
            </RhineButton>
          ))}
        </div>
        <div className="flex items-center gap-2">
          <RhineInput
            className="flex-1"
            value={customQuestion}
            onChange={(e) => onCustomQuestionChange(e.target.value)}
            placeholder={t("monitor.ai.customQuestionPlaceholder")}
            onKeyDown={(e) => {
              if (e.key === "Enter" && customQuestion.trim()) {
                onAskAi?.(customQuestion.trim());
                onCustomQuestionChange("");
              }
            }}
          />
          <RhineButton
            size="compact"
            variant="primary"
            disabled={!customQuestion.trim()}
            onClick={() => {
              if (!customQuestion.trim()) return;
              onAskAi?.(customQuestion.trim());
              onCustomQuestionChange("");
            }}
          >
            {t("monitor.ai.pushAi")}
          </RhineButton>
        </div>
      </div>
    </RhineCard>
  );
};
