/** 详情页右下区域，展示制造数量、ME、价格中心与平铺材料表。 */

import React, { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { RhineCard } from "../../../components/ui/RhineControls";
import { RhineDataTable } from "../../../components/table/RhineDataTable";
import { TRADE_HUBS } from "../../../theme/tokens";
import type { MaterialsResp } from "../types";
import { matCols } from "./columns";

export interface MaterialsPanelProps {
  matQty: number;
  matMe: number;
  matHub: string;
  matData: MaterialsResp | null;
  onMatQtyChange: (raw: string) => void;
  onMatMeChange: (raw: string) => void;
  onMatHubChange: (value: string) => void;
}

export const MaterialsPanel: React.FC<MaterialsPanelProps> = ({
  matQty,
  matMe,
  matHub,
  matData,
  onMatQtyChange,
  onMatMeChange,
  onMatHubChange,
}) => {
  const { t } = useTranslation();
  const columns = useMemo(() => matCols(t), [t]);

  return (
    <RhineCard title={t("query.materials.title")} className="h-full ml-1 mt-1">
      <div className="flex flex-col h-full p-2 gap-1.5 min-h-0">
        <div className="flex items-center gap-2 text-[11px] shrink-0 flex-wrap">
          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            {t("query.materials.qty")}
            <input
              type="number"
              min={1}
              max={1000000}
              value={matQty}
              onChange={(e) => onMatQtyChange(e.target.value)}
              className="w-20 bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)] tabular-nums"
            />
          </label>
          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            ME
            <input
              type="number"
              min={0}
              max={10}
              value={matMe}
              onChange={(e) => onMatMeChange(e.target.value)}
              className="w-12 bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)] tabular-nums"
            />
          </label>
          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            {t("query.materials.priceHub")}
            <select
              value={matHub}
              onChange={(e) => onMatHubChange(e.target.value)}
              title={matHub}
              className="w-[88px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)]"
            >
              {TRADE_HUBS.map((h) => (
                <option key={h.name} value={h.name}>
                  {h.name}
                </option>
              ))}
            </select>
          </label>
        </div>

        <div className="flex-1 min-h-0">
          <RhineDataTable
            data={matData?.materials ?? []}
            columns={columns}
            rowHeight={26}
            getRowId={(r) => String(r.type_id)}
            emptyText={t("query.materials.empty")}
          />
        </div>

        <div
          className="border-t border-[var(--border)] pt-1 text-[11px] text-right text-[var(--text-primary)] tabular-nums shrink-0 truncate"
          title={matData?.summary || undefined}
        >
          {matData?.summary || ""}
        </div>
      </div>
    </RhineCard>
  );
};
