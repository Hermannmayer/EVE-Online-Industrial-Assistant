/** 物品详情视图，组合详情头部、90 日趋势与四个详情面板。 */

import React from "react";
import { useTranslation } from "react-i18next";
import type { EChartsOption } from "echarts";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { RhineBadge, RhineButton, RhineCard, RhineSplitView } from "../../../components/ui/RhineControls";
import { RhineEChart } from "../../../components/chart/RhineEChart";
import { fmtExact } from "../format";
import type { DashboardResp, ItemDetailResp } from "../types";
import { HubPricePanel } from "./HubPricePanel";
import { LiveOrdersPanel, type LiveOrdersPanelProps } from "./LiveOrdersPanel";
import { MaterialsPanel, type MaterialsPanelProps } from "./MaterialsPanel";
import { RefinePanel, type RefinePanelProps } from "./RefinePanel";
import { BpoNpcQuickButton } from "./BpoNpcSellerModal";

interface DetailViewProps {
  selectedId: number;
  detail: ItemDetailResp | null;
  showHistoryChart: boolean;
  onToggleHistoryChart: () => void;
  onBackToBoard: () => void;
  onOpenMarketInGame?: () => void;
  dashboard: DashboardResp | null;
  historyChartOption: EChartsOption;
  refine: RefinePanelProps;
  liveOrders: LiveOrdersPanelProps;
  materials: MaterialsPanelProps;
}

export const DetailView: React.FC<DetailViewProps> = ({
  selectedId,
  detail,
  showHistoryChart,
  onToggleHistoryChart,
  onBackToBoard,
  onOpenMarketInGame,
  dashboard,
  historyChartOption,
  refine,
  liveOrders: liveOrdersPanel,
  materials,
}) => {
  const { t } = useTranslation();
  const itemName = detail?.item.zh_name || detail?.item.en_name || `#${selectedId}`;

  return (
    <div className="flex flex-col h-full gap-1.5 min-h-0">
      <div className="shrink-0 flex items-center justify-between gap-2 px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] flex-wrap">
        <div className="flex items-center gap-2 min-w-0">
          <ItemIcon typeId={selectedId} url={detail?.item.icon_url} size={24} />
          <span className="font-semibold text-[13px] text-[var(--text-bright)] truncate" title={itemName}>
            {itemName}
          </span>
          <span className="text-[11px] font-mono text-[var(--text-secondary)]">#{selectedId}</span>
          {detail?.item.volume !== undefined && (
            <RhineBadge tone="cyan">
              {t("query.detail.volume", { value: fmtExact(detail.item.volume) })}
            </RhineBadge>
          )}
          {detail?.hub_summary && (
            <span
              className="text-[11px] text-[var(--text-secondary)] truncate hidden md:inline"
              title={detail.hub_summary}
            >
              {detail.hub_summary}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          <BpoNpcQuickButton typeId={selectedId} />
          {onOpenMarketInGame && (
            <RhineButton
              size="compact"
              onClick={onOpenMarketInGame}
              title={t("query.detail.openMarketInGameTip")}
            >
              {t("query.detail.openMarketInGame")}
            </RhineButton>
          )}
          <RhineButton
            size="compact"
            variant={showHistoryChart ? "primary" : "default"}
            onClick={onToggleHistoryChart}
            title={showHistoryChart ? t("query.detail.hideHistory") : t("query.detail.showHistory")}
          >
            {showHistoryChart ? t("query.detail.hideHistory") : t("query.detail.showHistory")}
          </RhineButton>
          <RhineButton
            size="compact"
            onClick={onBackToBoard}
            title={t("query.detail.backToDashboard")}
          >
            {t("query.detail.backToDashboard")}
          </RhineButton>
        </div>
      </div>

      {showHistoryChart && (
        <RhineCard
          title={t("query.detail.historyTitle", {
            engine: dashboard?.parquet_ready ? "DuckDB Parquet" : "SQLite",
          })}
          className="h-[190px] shrink-0"
        >
          <RhineEChart option={historyChartOption} height="100%" />
        </RhineCard>
      )}

      <div className="flex-1 min-h-0">
        <RhineSplitView
          direction="horizontal"
          initialRatio={0.32}
          persistKey="query_detail.left"
          first={
            <RhineSplitView
              direction="vertical"
              initialRatio={0.52}
              persistKey="query_detail.left_top"
              first={<HubPricePanel detail={detail} />}
              second={<RefinePanel {...refine} />}
            />
          }
          second={
            <RhineSplitView
              direction="vertical"
              initialRatio={0.54}
              persistKey="query_detail.right_top"
              first={<LiveOrdersPanel {...liveOrdersPanel} />}
              second={<MaterialsPanel {...materials} />}
            />
          }
        />
      </div>
    </div>
  );
};
