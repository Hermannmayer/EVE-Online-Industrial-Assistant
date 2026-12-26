/** 关注列表面板右侧的制造材料走势与 BOM 成本表卡片。 */

import React from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import type * as echarts from "echarts";
import { RhineCard } from "../../../../components/ui/RhineControls";
import { RhineChartStage, RhineEChart } from "../../../../components/chart/RhineEChart";
import { RhineDataTable } from "../../../../components/table/RhineDataTable";
import type { BomRow, FullscreenChart, WatchDetailPayload } from "../../types/watchlist";

export interface WatchlistMaterialsCardProps {
  detail: WatchDetailPayload | null;
  detailLoading: boolean;
  regionId: number;
  showMaterials: boolean;
  fullscreenChart: FullscreenChart | null;
  bomChartOption: echarts.EChartsOption;
  bomColumns: ColumnDef<BomRow, unknown>[];
  onShowMaterialsChange: (checked: boolean) => void;
  onFullscreenChange: (value: FullscreenChart | null) => void;
  onCopyMultibuy: (item: { name: string }, qty?: number) => Promise<void>;
  onOpenItemDetail?: (typeId: number, name: string, regionId?: number) => void;
}

export const WatchlistMaterialsCard: React.FC<WatchlistMaterialsCardProps> = ({
  detail,
  detailLoading,
  regionId,
  showMaterials,
  fullscreenChart,
  bomChartOption,
  bomColumns,
  onShowMaterialsChange,
  onFullscreenChange,
  onCopyMultibuy,
  onOpenItemDetail,
}) => {
  const { t } = useTranslation();
  return (
  <RhineCard
    title={t("monitor.watchlist.materials.cardTitle")}
    extra={
      <label className="inline-flex items-center gap-1.5 text-[var(--text-secondary)] cursor-pointer select-none" style={{ fontSize: "var(--fs-sm)" }}>
        <input
          type="checkbox"
          checked={showMaterials}
          onChange={(e) => onShowMaterialsChange(e.target.checked)}
          className="accent-[var(--primary)]"
        />
        {t("monitor.watchlist.materials.show")}
      </label>
    }
  >
    {showMaterials && (
      <div className="p-2 flex flex-col gap-2">
        {detail?.bom_hint && (
          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            {detail.bom_hint}
          </div>
        )}

        {(detail?.bom_series?.length || 0) > 0 && (
          <RhineChartStage
            title={t("monitor.watchlist.materials.shortTitle")}
            initialHeight={220}
            minHeight={160}
            persistKey="watchlist_bom"
            expanded={fullscreenChart === "bom"}
            onExpandedChange={(exp) => onFullscreenChange(exp ? "bom" : null)}
          >
            <RhineEChart option={bomChartOption} height="100%" />
          </RhineChartStage>
        )}

        <div className="h-[240px] border border-[var(--border)]/70 rounded-[2px]">
          <RhineDataTable
            data={detail?.bom_rows || []}
            columns={bomColumns}
            persistKey="watchlist_bom_table"
            emptyText={
              detailLoading
                ? t("monitor.watchlist.materials.loading")
                : t("monitor.watchlist.materials.empty")
            }
            onRowDoubleClick={(row) =>
              onOpenItemDetail?.(row.type_id, row.name, regionId)
            }
            getContextMenu={(row) => [
              {
                label: t("monitor.watchlist.materials.viewDetail"),
                onClick: () =>
                  onOpenItemDetail?.(row.type_id, row.name, regionId),
              },
              {
                label: t("monitor.common.copyMultibuy"),
                onClick: () => void onCopyMultibuy(row, Math.ceil(row.qty || 1)),
              },
            ]}
          />
        </div>
      </div>
    )}
  </RhineCard>
  );
};
