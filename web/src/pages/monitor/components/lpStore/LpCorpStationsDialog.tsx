/** LP 军团可兑换空间站（LP 兑换在哪里）的居中模态弹窗。 */

import React, { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import { RhineDataTable } from "../../../../components/table/RhineDataTable";
import {
  RhineBadge,
  RhineButton,
  RhineSearchField,
  RhineSelect,
} from "../../../../components/ui/RhineControls";
import { RhineDialog } from "../../../../components/ui/RhineDialog";
import { buildNpcStationColumns } from "../../../../components/commerce/npcStationColumns";
import type { LpCorpStationsResponse, NpcStationItem } from "../../types/lpStore";

const ORIGIN_HUB_OPTIONS = [
  { value: "10000002", labelKey: "monitor.page.hubJita" },
  { value: "10000043", labelKey: "monitor.page.hubAmarr" },
  { value: "10000032", labelKey: "monitor.page.hubDodixie" },
  { value: "10000030", labelKey: "monitor.page.hubRens" },
  { value: "10000042", labelKey: "monitor.page.hubHek" },
];

export interface LpCorpStationsDialogProps {
  open: boolean;
  corpName: string;
  data: LpCorpStationsResponse | null;
  loading: boolean;
  error: string | null;
  originRegionId: number;
  onOriginRegionIdChange: (regionId: number) => void;
  highsecOnly: boolean;
  onToggleHighsecOnly: () => void;
  onCopyStation: (stationName: string) => void;
  onRefresh: () => void;
  onClose: () => void;
}

export const LpCorpStationsDialog: React.FC<LpCorpStationsDialogProps> = ({
  open,
  corpName,
  data,
  loading,
  error,
  originRegionId,
  onOriginRegionIdChange,
  highsecOnly,
  onToggleHighsecOnly,
  onCopyStation,
  onRefresh,
  onClose,
}) => {
  const { t } = useTranslation();
  const [filterText, setFilterText] = useState("");

  const columns = useMemo<ColumnDef<NpcStationItem, unknown>[]>(
    () => buildNpcStationColumns<NpcStationItem>({ showCorpColumn: false, onCopyStation, t }),
    [onCopyStation, t]
  );

  const filteredRows = useMemo(() => {
    const all = data?.stations ?? [];
    const q = filterText.trim().toLowerCase();
    if (!q) return all;
    return all.filter(
      (s) =>
        s.station_name.toLowerCase().includes(q) ||
        s.solar_system_name.toLowerCase().includes(q) ||
        s.region_name.toLowerCase().includes(q)
    );
  }, [data?.stations, filterText]);

  const displayCorp = data?.corp_name || corpName;

  return (
    <RhineDialog
      open={open}
      onOpenChange={(next) => {
        if (!next) {
          setFilterText("");
          onClose();
        }
      }}
      title={t("monitor.lp.corpStationsPanelTitle", { corp: displayCorp })}
      subtitle={
        data
          ? t("monitor.lp.corpStationsSubtitle", {
              system: data.origin_system_name,
              total: data.total_stations,
              highsec: data.highsec_stations,
            })
          : undefined
      }
      sizeKey="lp_corp_stations_dialog"
      width={940}
      height={580}
      error={error ?? undefined}
    >
      <div className="flex flex-col gap-2 h-full min-h-0">
        <div
          className="shrink-0 flex items-center flex-wrap gap-2 px-2 py-1.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          <RhineSearchField
            value={filterText}
            onChange={setFilterText}
            placeholder={t("monitor.lp.stationFilterPlaceholder")}
            className="w-56"
          />
          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <span>{t("monitor.lp.originHubLabel")}</span>
            <RhineSelect
              size="compact"
              value={String(originRegionId)}
              onChange={(val) => onOriginRegionIdChange(Number(val) || 10000002)}
              options={ORIGIN_HUB_OPTIONS.map((o) => ({ value: o.value, label: t(o.labelKey) }))}
              className="min-w-[115px]"
            />
          </label>
          <RhineButton
            size="compact"
            variant={highsecOnly ? "primary" : "default"}
            onClick={onToggleHighsecOnly}
          >
            {t("monitor.lp.highsecOnly")}
          </RhineButton>
          {data && (
            <RhineBadge tone="green">
              {t("monitor.lp.stationCountBadge", {
                total: data.total_stations,
                highsec: data.highsec_stations,
              })}
            </RhineBadge>
          )}
          <div className="ml-auto flex items-center gap-1.5">
            {loading && <RhineBadge tone="cyan">{t("monitor.common.loading")}</RhineBadge>}
            <RhineButton size="compact" onClick={onRefresh}>
              {t("monitor.common.refresh")}
            </RhineButton>
          </div>
        </div>

        <div className="flex-1 min-h-0 border border-[var(--border)] rounded-[2px] overflow-hidden">
          <RhineDataTable
            data={filteredRows}
            columns={columns}
            persistKey="pulse_lp_corp_stations_dialog_table"
            emptyText={loading ? t("monitor.lp.stationsLoading") : t("monitor.lp.stationsEmpty")}
            getRowId={(row) => String(row.station_id)}
          />
        </div>
      </div>
    </RhineDialog>
  );
};
