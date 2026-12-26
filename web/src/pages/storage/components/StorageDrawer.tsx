/**
 * 底部可折叠 AI 盘点抽屉：按当前 Tab 展示摘要、指标与推入 AI 分析入口。
 */

import React from "react";
import { useTranslation } from "react-i18next";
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
  const { t } = useTranslation();

  return (
    <FAiDrawer
      title={
        activeTab === "items"
          ? t("storage.drawer.titleItems")
          : t("storage.drawer.titleBlueprints")
      }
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
          title={t("storage.drawer.pushTip")}
          onClick={onPushToAi}
        >
          {t("storage.drawer.push")}
        </RhineButton>
      }
    />
  );
};
