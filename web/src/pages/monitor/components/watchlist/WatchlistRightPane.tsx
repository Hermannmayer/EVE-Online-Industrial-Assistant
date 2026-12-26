/** 关注列表面板右侧详情栏：空态与各详情卡片的组合。 */

import React from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import type * as echarts from "echarts";
import { RhineCard } from "../../../../components/ui/RhineControls";
import type { BomRow, FullscreenChart, WatchDetailPayload, WatchItem } from "../../types/watchlist";
import { WatchlistComparisonCard } from "./WatchlistComparisonCard";
import { WatchlistDetailHeader } from "./WatchlistDetailHeader";
import { WatchlistKlineCard } from "./WatchlistKlineCard";
import { WatchlistMaterialsCard } from "./WatchlistMaterialsCard";

export interface WatchlistRightPaneProps {
  activeItem: WatchItem | null;
  detail: WatchDetailPayload | null;
  detailLoading: boolean;
  noteDraft: string;
  savingNote: boolean;
  klineDays: number;
  showMaterials: boolean;
  fullscreenChart: FullscreenChart | null;
  klineOption: echarts.EChartsOption;
  bomChartOption: echarts.EChartsOption;
  bomColumns: ColumnDef<BomRow, unknown>[];
  onNoteDraftChange: (value: string) => void;
  onSaveNote: () => Promise<void>;
  onOpenThreshold: (item: WatchItem, kind: "buy" | "sell") => void;
  onCopyMultibuy: (item: { name: string }, qty?: number) => Promise<void>;
  onOpenItemDetail?: (typeId: number, name: string, regionId?: number) => void;
  onAskWithRefLines: () => void;
  onKlineDaysChange: (days: number) => void;
  onShowMaterialsChange: (checked: boolean) => void;
  onFullscreenChange: (value: FullscreenChart | null) => void;
}

export const WatchlistRightPane: React.FC<WatchlistRightPaneProps> = ({
  activeItem,
  detail,
  detailLoading,
  noteDraft,
  savingNote,
  klineDays,
  showMaterials,
  fullscreenChart,
  klineOption,
  bomChartOption,
  bomColumns,
  onNoteDraftChange,
  onSaveNote,
  onOpenThreshold,
  onCopyMultibuy,
  onOpenItemDetail,
  onAskWithRefLines,
  onKlineDaysChange,
  onShowMaterialsChange,
  onFullscreenChange,
}) => {
  const { t } = useTranslation();
  return (
  <div className="h-full flex flex-col gap-2 overflow-auto pr-0.5 min-w-0 min-h-0">
    {!activeItem ? (
      <RhineCard className="h-full flex items-center justify-center">
        <div className="p-8 text-center text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-base)" }}>
          {t("monitor.watchlist.selectHint")}
        </div>
      </RhineCard>
    ) : (
      <>
        <WatchlistDetailHeader
          activeItem={activeItem}
          detail={detail}
          noteDraft={noteDraft}
          savingNote={savingNote}
          onNoteDraftChange={onNoteDraftChange}
          onSaveNote={onSaveNote}
          onOpenThreshold={onOpenThreshold}
          onCopyMultibuy={onCopyMultibuy}
          onOpenItemDetail={onOpenItemDetail}
          onAskWithRefLines={onAskWithRefLines}
        />
        <WatchlistKlineCard
          detail={detail}
          detailLoading={detailLoading}
          klineDays={klineDays}
          fullscreenChart={fullscreenChart}
          klineOption={klineOption}
          onKlineDaysChange={onKlineDaysChange}
          onFullscreenChange={onFullscreenChange}
        />
        <WatchlistComparisonCard detail={detail} detailLoading={detailLoading} />
        <WatchlistMaterialsCard
          detail={detail}
          detailLoading={detailLoading}
          regionId={activeItem.region_id}
          showMaterials={showMaterials}
          fullscreenChart={fullscreenChart}
          bomChartOption={bomChartOption}
          bomColumns={bomColumns}
          onShowMaterialsChange={onShowMaterialsChange}
          onFullscreenChange={onFullscreenChange}
          onCopyMultibuy={onCopyMultibuy}
          onOpenItemDetail={onOpenItemDetail}
        />
      </>
    )}
  </div>
  );
};
