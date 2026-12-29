/** 市场脉搏交易信号表与生产计划成本影响表的状态和数据行为。 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend } from "../../../lib/api";
import { fetchCached, invalidateQueriesForPath, STALE_TIME } from "../../../lib/queryClient";
import { copyToClipboard } from "../../../lib/desktop";
import type { TableContextItem } from "../../../components/table/RhineDataTable";
import { useShellStore } from "../../../stores/useShellStore";
import type {
  AffectedAlertRow,
  MoverRow,
  PlanImpactRow,
  PulseMoverTablesProps,
} from "../types/pulse";
import {
  buildAlertColumns,
  buildMoverColumns,
  buildPlanColumns,
} from "../components/pulse/pulseMoverColumns";
import { formatMultibuyClean, numOrNull } from "../components/pulse/pulseFormat";

/** 提供关注列表、交易信号、计划成本影响数据及对应表格交互。 */
export const usePulseMoverTables = ({
  regionId,
  refreshToken,
  isActive = true,
  onSelectItem,
}: Required<Pick<PulseMoverTablesProps, "regionId" | "refreshToken" | "onSelectItem">> & { isActive?: boolean }) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const storeAskAi = useShellStore((s) => s.askAi);

  const [signalTab, setSignalTab] = useState<"pullback" | "volume" | "spread">("pullback");
  const [minDailyIsk, setMinDailyIsk] = useState<number>(500_000_000);
  const [watchedIds, setWatchedIds] = useState<Set<number>>(new Set());
  const [loading, setLoading] = useState(false);
  const [signals, setSignals] = useState<{
    pullback_materials: MoverRow[];
    volume_spikes: MoverRow[];
    net_spread_ops: MoverRow[];
  }>({ pullback_materials: [], volume_spikes: [], net_spread_ops: [] });
  const [planImpacts, setPlanImpacts] = useState<PlanImpactRow[]>([]);
  const [affectedAlerts, setAffectedAlerts] = useState<AffectedAlertRow[]>([]);
  const [taxInfo, setTaxInfo] = useState<{ salesTax: number | null; brokerFee: number | null }>({
    salesTax: null,
    brokerFee: null,
  });

  useEffect(() => {
    if (!isActive) return;
    let cancelled = false;
    void fetchCached(
      ["pulse", "watchlist", "all"],
      () => apiGet<{ items?: Array<{ type_id?: number }> }>("/api/pulse/watchlist"),
      STALE_TIME.PLANS,
      false
    )
      .then((res) => {
        if (cancelled) return;
        const ids = new Set<number>();
        for (const it of res.items ?? []) {
          const tid = Number(it.type_id ?? 0);
          if (tid > 0) ids.add(tid);
        }
        setWatchedIds(ids);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [refreshToken, isActive]);

  const handleToggleWatch = useCallback(
    async (typeId: number, name: string) => {
      if (!typeId) return;
      const exists = watchedIds.has(typeId);
      try {
        if (exists) {
          await apiSend("DELETE", `/api/pulse/watchlist/${typeId}`);
          setWatchedIds((prev) => {
            const next = new Set(prev);
            next.delete(typeId);
            return next;
          });
          pushToast(t("monitor.common.watchlist"), t("monitor.common.unfollowed", { name }), "info");
        } else {
          await apiSend("POST", "/api/pulse/watchlist", {
            type_id: typeId,
            region_id: regionId,
          });
          setWatchedIds((prev) => new Set(prev).add(typeId));
          pushToast(t("monitor.common.watchlist"), t("monitor.common.followed", { name }), "success");
        }
        invalidateQueriesForPath("/api/pulse/watchlist");
      } catch (err) {
        pushToast(
          t("monitor.common.watchlist"),
          t("monitor.common.actionFailed", { error: String(err) }),
          "error"
        );
      }
    },
    [watchedIds, regionId, pushToast, t]
  );

  useEffect(() => {
    if (!isActive) return;
    let cancelled = false;
    setLoading(true);
    void apiGet<{
      signals?: {
        pullback_materials?: MoverRow[];
        volume_spikes?: MoverRow[];
        net_spread_ops?: MoverRow[];
      };
      pullback_materials?: MoverRow[];
      volume_spikes?: MoverRow[];
      net_spread_ops?: MoverRow[];
      plan_cost_impacts?: PlanImpactRow[];
      affected_alerts?: AffectedAlertRow[];
      sales_tax_pct?: number;
      broker_fee_pct?: number;
    }>(`/api/pulse/movers?region_id=${regionId}&min_daily_isk=${minDailyIsk}`)
      .then((res) => {
        if (cancelled) return;
        setSignals({
          pullback_materials: res.signals?.pullback_materials || res.pullback_materials || [],
          volume_spikes: res.signals?.volume_spikes || res.volume_spikes || [],
          net_spread_ops: res.signals?.net_spread_ops || res.net_spread_ops || [],
        });
        setPlanImpacts(res.plan_cost_impacts || []);
        setAffectedAlerts(res.affected_alerts || []);
        setTaxInfo({
          salesTax: numOrNull(res.sales_tax_pct),
          brokerFee: numOrNull(res.broker_fee_pct),
        });
      })
      .catch(() => {
        if (!cancelled) {
          setSignals({ pullback_materials: [], volume_spikes: [], net_spread_ops: [] });
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [regionId, minDailyIsk, refreshToken, isActive]);

  const activeSignalRows = useMemo(() => {
    if (signalTab === "pullback") return signals.pullback_materials;
    if (signalTab === "volume") return signals.volume_spikes;
    return signals.net_spread_ops;
  }, [signalTab, signals]);

  const signalExplain =
    signalTab === "pullback"
      ? t("monitor.pulse.signalExplainPullback")
      : signalTab === "volume"
      ? t("monitor.pulse.signalExplainVolume")
      : t("monitor.pulse.signalExplainSpread");

  const moverColumns = useMemo<ColumnDef<MoverRow, unknown>[]>(
    () =>
      buildMoverColumns({
        signalTab,
        watchedIds,
        onToggleWatch: handleToggleWatch,
        onSelectItem,
        onAskAi: storeAskAi,
        t,
      }),
    [signalTab, watchedIds, handleToggleWatch, onSelectItem, storeAskAi, t]
  );

  const planColumns = useMemo<ColumnDef<PlanImpactRow, unknown>[]>(
    () => buildPlanColumns({ onSelectItem, t }),
    [onSelectItem, t]
  );

  const alertColumns = useMemo<ColumnDef<AffectedAlertRow, unknown>[]>(
    () => buildAlertColumns(t),
    [t]
  );

  const handleMoverRowClick = (row: MoverRow) => onSelectItem(row.type_id, row.name);
  const handlePlanRowClick = (row: PlanImpactRow) => onSelectItem(row.product_type_id, row.plan_name);
  const handleAlertRowClick = (row: AffectedAlertRow) => onSelectItem(row.type_id, row.name);

  const handleAddToPlan = (row: MoverRow) => {
    void apiSend("POST", "/api/industry/plans", {
      product_type_id: row.type_id,
      product_name: row.name,
      runs: 1,
      parallels: 1,
    })
      .then(() => pushToast(t("monitor.common.addedToIndustryList"), row.name, "success"))
      .catch((err) => pushToast(t("monitor.common.addToIndustryListFailed"), String(err), "error"));
  };

  const handleCopyMultibuy = (row: MoverRow) => {
    const line = formatMultibuyClean(row.name, 1);
    if (line) {
      void copyToClipboard(line);
      pushToast(t("monitor.common.copiedMultibuy"), line, "success");
    }
  };

  const getMoverContextMenu = (row: MoverRow): TableContextItem<MoverRow>[] => [
    {
      label: t("monitor.common.openDetailDrawer"),
      onClick: () => onSelectItem(row.type_id, row.name),
    },
    {
      label: t("monitor.common.addToIndustryList"),
      onClick: () => handleAddToPlan(row),
    },
    {
      label: t("monitor.common.copyMultibuy"),
      onClick: () => handleCopyMultibuy(row),
    },
  ];

  return {
    signalTab,
    setSignalTab,
    minDailyIsk,
    setMinDailyIsk,
    loading,
    signals,
    planImpacts,
    affectedAlerts,
    taxInfo,
    activeSignalRows,
    signalExplain,
    moverColumns,
    planColumns,
    alertColumns,
    handleMoverRowClick,
    handlePlanRowClick,
    handleAlertRowClick,
    getMoverContextMenu,
  };
};
