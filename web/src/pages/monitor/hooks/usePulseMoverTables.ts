/** 市场脉搏交易信号表与生产计划成本影响表的状态和数据行为。 */

import { useCallback, useEffect, useMemo, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend } from "../../../lib/api";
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
  onSelectItem,
}: Required<Pick<PulseMoverTablesProps, "regionId" | "refreshToken" | "onSelectItem">>) => {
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
    let cancelled = false;
    void apiGet<{ items?: Array<{ type_id?: number }> }>("/api/pulse/watchlist")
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
  }, [refreshToken]);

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
          pushToast("关注列表", `已取消关注「${name}」`, "info");
        } else {
          await apiSend("POST", "/api/pulse/watchlist", {
            type_id: typeId,
            region_id: regionId,
          });
          setWatchedIds((prev) => new Set(prev).add(typeId));
          pushToast("关注列表", `已加入关注「${name}」`, "success");
        }
      } catch (err) {
        pushToast("关注列表", `操作失败：${String(err)}`, "error");
      }
    },
    [watchedIds, regionId, pushToast]
  );

  useEffect(() => {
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
  }, [regionId, minDailyIsk, refreshToken]);

  const activeSignalRows = useMemo(() => {
    if (signalTab === "pullback") return signals.pullback_materials;
    if (signalTab === "volume") return signals.volume_spikes;
    return signals.net_spread_ops;
  }, [signalTab, signals]);

  const signalExplain =
    signalTab === "pullback"
      ? "近 7 日明显回调且流动性充足的常用原料，适合分批挂买单抄底备料"
      : signalTab === "volume"
      ? "近 3 日成交显著放量且价格异动的高流动商品，留意补货或出货窗口"
      : "当前买一卖一扣税后仍具可观净价差的活跃商品，适合挂单做市套利";

  const moverColumns = useMemo<ColumnDef<MoverRow, unknown>[]>(
    () =>
      buildMoverColumns({
        signalTab,
        watchedIds,
        onToggleWatch: handleToggleWatch,
        onSelectItem,
        onAskAi: storeAskAi,
      }),
    [signalTab, watchedIds, handleToggleWatch, onSelectItem, storeAskAi]
  );

  const planColumns = useMemo<ColumnDef<PlanImpactRow, unknown>[]>(
    () => buildPlanColumns({ onSelectItem }),
    [onSelectItem]
  );

  const alertColumns = useMemo<ColumnDef<AffectedAlertRow, unknown>[]>(() => buildAlertColumns(), []);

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
      .then(() => pushToast("已加入制造列表", row.name, "success"))
      .catch((err) => pushToast("加入制造列表失败", String(err), "error"));
  };

  const handleCopyMultibuy = (row: MoverRow) => {
    const line = formatMultibuyClean(row.name, 1);
    if (line) {
      void copyToClipboard(line);
      pushToast("已复制 Multibuy", line, "success");
    }
  };

  const getMoverContextMenu = (row: MoverRow): TableContextItem<MoverRow>[] => [
    {
      label: "打开详情抽屉",
      onClick: () => onSelectItem(row.type_id, row.name),
    },
    {
      label: "加入制造列表",
      onClick: () => handleAddToPlan(row),
    },
    {
      label: "复制 Multibuy",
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
