/** AI 投资简报面板的 0-Token 告警横幅、生成提示条与作用域预览条展示组件。 */

import React from "react";
import { RhineBadge, RhineButton } from "../../../../components/ui/RhineControls";
import type { AlertsResponse, PreviewResponse } from "../../types/aiInvestment";

export const AiInvestmentAlertsBanner: React.FC<{
  alerts: AlertsResponse;
  generating: boolean;
  onGenerate: () => Promise<void>;
}> = ({ alerts, generating, onGenerate }) => (
  <div className="shrink-0 bg-[var(--bg-surface-light)] border border-[var(--accent-red)] rounded-[2px] px-3 py-2 flex flex-col gap-1.5">
    <div className="flex items-center justify-between gap-2 flex-wrap">
      <div className="flex items-center gap-2 min-w-0">
        <span className="inline-block w-2 h-2 rounded-full bg-[var(--accent-red)] shrink-0" />
        <RhineBadge tone="red">0-Token 告警 · {alerts.count}</RhineBadge>
        <span className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-sm)" }}>
          {alerts.summary || `检测到 ${alerts.count} 条触发信号，可立即生成研判分析`}
        </span>
      </div>
      <RhineButton
        size="compact"
        variant="primary"
        disabled={generating}
        onClick={() => void onGenerate()}
      >
        立即生成研判
      </RhineButton>
    </div>
    {alerts.triggers.length > 0 && (
      <div className="flex flex-wrap gap-1.5">
        {alerts.triggers.map((t, i) => (
          <RhineBadge key={i} tone={t.severity === "high" ? "red" : "yellow"}>
            {t.title || t.detail || t.kind}
          </RhineBadge>
        ))}
      </div>
    )}
  </div>
);

export const AiInvestmentErrorBanner: React.FC<{
  message: string;
  generating: boolean;
  onGenerate: () => Promise<void>;
  onClose: () => void;
}> = ({ message, generating, onGenerate, onClose }) => (
  <div
    className="shrink-0 bg-[var(--bg-surface-light)] border border-[var(--accent-red)] rounded-[2px] px-3 py-1.5 flex items-center justify-between gap-2"
    style={{ fontSize: "var(--fs-sm)" }}
  >
    <span className="text-[var(--accent-red)]">研判生成提示：{message}</span>
    <div className="flex items-center gap-1 shrink-0">
      <RhineButton size="compact" variant="primary" disabled={generating} onClick={() => void onGenerate()}>
        重试
      </RhineButton>
      <RhineButton size="compact" onClick={onClose}>
        关闭
      </RhineButton>
    </div>
  </div>
);

export const AiInvestmentPreviewBar: React.FC<{
  preview: PreviewResponse | null;
  scopeLabel: string;
}> = ({ preview, scopeLabel }) => (
  <div
    className="shrink-0 bg-[var(--bg-surface-light)] border border-[var(--primary)]/70 rounded-[2px] px-3 py-1.5 flex items-center justify-between gap-2 flex-wrap"
    style={{ fontSize: "var(--fs-sm)" }}
  >
    <span className="text-[var(--text-primary)]">
      {preview?.summary || `范围：${scopeLabel}`}
    </span>
    <span className="text-[var(--text-secondary)]">研判基于本地快照生成，仅供参考。</span>
  </div>
);
