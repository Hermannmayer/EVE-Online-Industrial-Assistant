/**
 * 底部可折叠 AI 盘点抽屉：按当前 Tab 展示摘要、指标与推入 AI 分析入口。
 */

import React from "react";
import { FAiDrawer, type FAiDrawerMetric } from "../../../components/ui/FAiDrawer";
import { RhineButton } from "../../../components/ui/RhineControls";
import type { StorageTab } from "../types";

export interface StorageDrawerProps {
  activeTab: StorageTab;
  summary: string;
  expanded: boolean;
  busy: boolean;
  metrics: FAiDrawerMetric[];
  onToggle: () => void;
  onRefresh: () => void;
  onPushToAi: () => void;
}

export const StorageDrawer: React.FC<StorageDrawerProps> = ({
  activeTab,
  summary,
  expanded,
  busy,
  metrics,
  onToggle,
  onRefresh,
  onPushToAi,
}) => {
  return (
    <FAiDrawer
      title={activeTab === "items" ? "AI 盘点" : "蓝图组合"}
      summary={summary}
      expanded={expanded}
      busy={busy}
      metrics={metrics}
      onToggle={onToggle}
      onRefresh={onRefresh}
      extra={
        <RhineButton
          size="compact"
          variant="primary"
          title="将当前机库/蓝图摘要推入 AI 助手上下文并打开对话抽屉"
          onClick={onPushToAi}
        >
          推入 AI 分析
        </RhineButton>
      }
    />
  );
};
