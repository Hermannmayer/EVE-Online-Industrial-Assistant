/** 物品详情页顶栏联动弹窗：查看当前蓝图（或成品对应蓝图）的 NPC 官价与售卖空间站。 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, fmtIsk } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import type { components } from "../../../lib/api-types.generated";
import { useShellStore } from "../../../stores/useShellStore";
import { RhineDataTable } from "../../../components/table/RhineDataTable";
import {
  RhineBadge,
  RhineButton,
  RhineSelect,
} from "../../../components/ui/RhineControls";
import { RhineDialog } from "../../../components/ui/RhineDialog";
import { buildNpcStationColumns } from "../../../components/commerce/npcStationColumns";

type BpoNpcSellersResponse = components["schemas"]["BpoNpcSellersResponse"];
type BpoNpcStationItem = components["schemas"]["BpoNpcStationItem"];

const HUB_OPTIONS = [
  { value: "10000002", labelKey: "monitor.page.hubJita" },
  { value: "10000043", labelKey: "monitor.page.hubAmarr" },
  { value: "10000032", labelKey: "monitor.page.hubDodixie" },
  { value: "10000030", labelKey: "monitor.page.hubRens" },
  { value: "10000042", labelKey: "monitor.page.hubHek" },
];

export interface BpoNpcQuickButtonProps {
  typeId: number;
}

export const BpoNpcQuickButton: React.FC<BpoNpcQuickButtonProps> = ({ typeId }) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);

  const [open, setOpen] = useState(false);
  const [regionId, setRegionId] = useState<number>(10000002);
  const [highsecOnly, setHighsecOnly] = useState(false);
  const [data, setData] = useState<BpoNpcSellersResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const reqRef = useRef(0);
  const prevTypeIdRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      reqRef.current += 1;
    };
  }, []);

  const load = useCallback(
    async (tid: number, reg: number, hs: boolean, preserveOnError: boolean) => {
      const reqId = ++reqRef.current;
      setLoading(true);
      if (preserveOnError) setError(null);
      try {
        const params = new URLSearchParams({
          type_id: String(tid),
          region_id: String(reg),
          highsec_only: String(hs),
          limit: "5",
        });
        const res = await apiGet<BpoNpcSellersResponse>(
          `/api/query/bpo-npc-sellers?${params.toString()}`
        );
        if (reqId !== reqRef.current) return;
        setData(res);
        setError(null);
      } catch (err) {
        if (reqId !== reqRef.current) return;
        if (preserveOnError) {
          setError(t("monitor.common.loadFailed", { error: String(err) }));
        } else {
          setData(null);
        }
      } finally {
        if (reqId === reqRef.current) setLoading(false);
      }
    },
    [t]
  );

  useEffect(() => {
    if (typeId !== prevTypeIdRef.current) {
      prevTypeIdRef.current = typeId;
      setData(null);
      setOpen(false);
      setError(null);
      if (typeId > 0) {
        void load(typeId, regionId, highsecOnly, false);
      }
      return;
    }
    if (!open || typeId <= 0) return;
    void load(typeId, regionId, highsecOnly, true);
  }, [typeId, open, regionId, highsecOnly, load]);

  const handleCopyStation = useCallback(
    (stationName: string) => {
      void copyToClipboard(stationName);
      pushToast(t("monitor.lp.copiedStationTitle"), stationName, "success");
    },
    [pushToast, t]
  );

  const columns = useMemo<ColumnDef<BpoNpcStationItem, unknown>[]>(
    () => buildNpcStationColumns<BpoNpcStationItem>({ showCorpColumn: true, onCopyStation: handleCopyStation, t }),
    [handleCopyStation, t]
  );

  const selected = data?.selected ?? null;
  if (!selected) return null;

  return (
    <>
      <RhineButton
        size="compact"
        onClick={() => setOpen(true)}
        title={t("query.detail.bpoNpcTip", { name: selected.name })}
      >
        {t("query.detail.bpoNpcBtn", { price: fmtIsk(selected.base_price) })}
      </RhineButton>

      <RhineDialog
        open={open}
        onOpenChange={setOpen}
        title={t("storage.bpoNpc.stationsTitle", { name: selected.name })}
        subtitle={
          data
            ? t("monitor.lp.corpStationsSubtitle", {
                system: data.origin_system_name,
                total: selected.total_stations,
                highsec: selected.highsec_stations,
              })
            : undefined
        }
        sizeKey="query_bpo_npc_modal"
        width={940}
        height={560}
      >
        <div className="flex flex-col gap-2 h-full min-h-0">
          <div
            className="shrink-0 flex items-center flex-wrap gap-2 px-2 py-1.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            <RhineBadge tone="yellow">
              {t("storage.bpoNpc.npcPriceBadge", { price: fmtIsk(selected.base_price) })}
            </RhineBadge>
            <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
              <span>{t("monitor.lp.originHubLabel")}</span>
              <RhineSelect
                size="compact"
                value={String(regionId)}
                onChange={(val) => setRegionId(Number(val) || 10000002)}
                options={HUB_OPTIONS.map((o) => ({ value: o.value, label: t(o.labelKey) }))}
                className="min-w-[115px]"
              />
            </label>
            <RhineButton
              size="compact"
              variant={highsecOnly ? "primary" : "default"}
              onClick={() => setHighsecOnly((v) => !v)}
            >
              {t("monitor.lp.highsecOnly")}
            </RhineButton>
            {loading && <RhineBadge tone="cyan">{t("monitor.common.loading")}</RhineBadge>}
          </div>

          {error && (
            <div
              role="alert"
              className="shrink-0 px-2.5 py-1.5 rounded-[2px] border border-[var(--accent-red)]/50 bg-[var(--accent-red)]/10 text-[var(--accent-red)]"
              style={{ fontSize: "var(--fs-xs)" }}
            >
              {error}
            </div>
          )}

          <div className="flex-1 min-h-0 border border-[var(--border)] rounded-[2px] overflow-hidden">
            <RhineDataTable
              data={selected.stations}
              columns={columns}
              persistKey="query_bpo_npc_modal_table"
              emptyText={loading ? t("monitor.lp.stationsLoading") : t("monitor.lp.stationsEmpty")}
              getRowId={(row) => String(row.station_id)}
            />
          </div>
        </div>
      </RhineDialog>
    </>
  );
};
