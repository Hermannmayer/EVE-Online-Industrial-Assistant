/** BPC 缺口原料拆解面板的展示组件。 */

import React from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import { fmtIsk, fmtNum } from "../../../../lib/api";
import { RhineDataTable } from "../../../../components/table/RhineDataTable";
import { RhineBadge, RhineButton, RhineCard, RhineInput } from "../../../../components/ui/RhineControls";
import type { BpcGapsResponse, BpcMaterialRow, HangarOption, LpRow } from "../../types/lpStore";

export interface LpBpcPanelProps {
  selectedOffer: LpRow;
  hangars: HangarOption[];
  bpcHangarId: string;
  onBpcHangarIdChange: (value: string) => void;
  bpcRuns: number;
  onBpcRunsChange: (value: number) => void;
  bpcMe: number;
  onBpcMeChange: (value: number) => void;
  bpcGaps: BpcGapsResponse | null;
  bpcLoading: boolean;
  cleanMultibuy: string;
  onCopyMultibuy: () => void;
  onCollapse: () => void;
  bpcColumns: ColumnDef<BpcMaterialRow, unknown>[];
}

export const LpBpcPanel: React.FC<LpBpcPanelProps> = ({
  selectedOffer,
  hangars,
  bpcHangarId,
  onBpcHangarIdChange,
  bpcRuns,
  onBpcRunsChange,
  bpcMe,
  onBpcMeChange,
  bpcGaps,
  bpcLoading,
  cleanMultibuy,
  onCopyMultibuy,
  onCollapse,
  bpcColumns,
}) => {
  const { t } = useTranslation();
  return (
    <RhineCard
      title={t("monitor.lp.bpcPanelTitle", { product: bpcGaps?.product_name || selectedOffer.name })}
      className="shrink-0 h-[250px]"
      extra={
        <div className="flex items-center flex-wrap gap-2" style={{ fontSize: "var(--fs-sm)" }}>
          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <span>{t("monitor.lp.hangar")}</span>
            <select
              value={bpcHangarId}
              onChange={(e) => onBpcHangarIdChange(e.target.value)}
              className="bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)] outline-none max-w-[140px]"
            >
              <option value="">{t("monitor.lp.allHangars")}</option>
              {hangars.map((h) => (
                <option key={h.id} value={String(h.id)}>
                  {h.name || t("monitor.lp.hangarFallback", { id: h.id })}
                </option>
              ))}
            </select>
          </label>

          <RhineInput
            label={t("monitor.lp.runs")}
            type="number"
            min={1}
            max={1000}
            value={bpcRuns}
            onChange={(e) => onBpcRunsChange(Math.max(1, Math.min(1000, parseInt(e.target.value, 10) || 1)))}
            className="w-16 py-0.5 tabular-nums"
          />

          <RhineInput
            label="ME"
            type="number"
            min={0}
            max={10}
            value={bpcMe}
            onChange={(e) => onBpcMeChange(Math.max(0, Math.min(10, parseInt(e.target.value, 10) || 0)))}
            className="w-14 py-0.5 tabular-nums"
          />

          <span className="text-[var(--accent-orange)] font-semibold tabular-nums">
            {t("monitor.lp.missingValue", { value: fmtIsk(bpcGaps?.total_missing_cost ?? 0) })}
          </span>

          {bpcGaps && bpcGaps.output_qty > 0 && (
            <RhineBadge tone="neutral">
              {t("monitor.lp.outputQty", { qty: fmtNum(bpcGaps.output_qty) })}
            </RhineBadge>
          )}

          <RhineButton
            size="compact"
            variant="primary"
            disabled={!cleanMultibuy || bpcLoading}
            onClick={onCopyMultibuy}
          >
            {t("monitor.lp.copyMissingMultibuy")}
          </RhineButton>

          <RhineButton size="compact" onClick={onCollapse}>
            {t("monitor.common.collapse")}
          </RhineButton>
        </div>
      }
    >
      <RhineDataTable
        data={bpcGaps?.materials ?? []}
        columns={bpcColumns}
        persistKey="pulse_lp_bpc_gaps_table"
        initialSorting={[{ id: "missing_cost", desc: true }]}
        emptyText={
          bpcLoading ? t("monitor.lp.bpcCalculating") : t("monitor.lp.bpcEmpty")
        }
        getRowId={(row) => String(row.type_id)}
      />
    </RhineCard>
  );
};
