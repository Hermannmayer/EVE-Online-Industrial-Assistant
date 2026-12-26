/** 经典 MER 面板的状态、数据加载、派生数据与交互逻辑。 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import type * as echarts from "echarts";
import { apiGet } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import type { ChartRangeSelection } from "../../../components/chart/RhineEChart";
import type { TableContextItem } from "../../../components/table/RhineDataTable";
import { useShellStore } from "../../../stores/useShellStore";
import {
  type MerMemberRow,
  type MerMoverRow,
  type MerPinnedRow,
  type MerRangeStatRow,
  type MerResponse,
  type TableViewTab,
} from "../types/legacyMer";
import { buildLegacyMerChartOption } from "../components/legacyMer/legacyMerChartOptions";
import { buildLegacyMerMemberColumns, buildLegacyMerMoverColumns } from "../components/legacyMer/legacyMerColumns";
import { cleanItemName, rowTid } from "../components/legacyMer/legacyMerFormat";

export function useLegacyMer(
  regionId: number,
  refreshToken: number,
  onSelectItem?: (typeId: number, name: string) => void
) {
  const { t, i18n } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);

  const [days, setDays] = useState<number>(180);
  const [selectedKey, setSelectedKey] = useState<string>("cpi");
  const [showMa7, setShowMa7] = useState<boolean>(false);
  const [tableTab, setTableTab] = useState<TableViewTab>("members");
  const [loading, setLoading] = useState<boolean>(false);
  const [data, setData] = useState<MerResponse | null>(null);
  const [pinnedDateIdx, setPinnedDateIdx] = useState<number | null>(null);
  const [rangeSel, setRangeSel] = useState<ChartRangeSelection | null>(null);

  const loadMer = useCallback(async () => {
    setLoading(true);
    try {
      const qs = new URLSearchParams({
        region_id: String(regionId || 10000002),
        days: String(days),
        key: selectedKey,
        show_ma7: String(showMa7),
      });
      const res = await apiGet<MerResponse>(`/api/pulse/mer?${qs.toString()}`);
      setData(res);
      setPinnedDateIdx(null);
      setRangeSel(null);
    } catch (err) {
      pushToast(
        i18n.t("monitor.mer.toastTitle"),
        i18n.t("monitor.common.loadFailed", { error: String(err) }),
        "error"
      );
    } finally {
      setLoading(false);
    }
  }, [regionId, days, selectedKey, showMa7, pushToast]);

  useEffect(() => {
    void loadMer();
  }, [loadMer, refreshToken]);

  const seriesList = data?.series ?? [];
  const activeSeries = useMemo(() => {
    if (!seriesList.length) return null;
    return seriesList.find((s) => s.key.toLowerCase() === selectedKey.toLowerCase()) ?? seriesList[0];
  }, [seriesList, selectedKey]);

  const allDates = useMemo(() => {
    if (activeSeries?.points?.length) return activeSeries.points.map((p) => p.date);
    return seriesList[0]?.points?.map((p) => p.date) ?? [];
  }, [activeSeries, seriesList]);

  const chartOption = useMemo<echarts.EChartsOption>(
    () => buildLegacyMerChartOption({ seriesList, activeSeries, selectedKey, showMa7, allDates }),
    [seriesList, activeSeries, selectedKey, showMa7, allDates]
  );

  const pinnedRows = useMemo<MerPinnedRow[]>(() => {
    if (pinnedDateIdx === null || !allDates[pinnedDateIdx]) return [];
    const targetDate = allDates[pinnedDateIdx];
    return seriesList.map((s) => {
      const pt = s.points.find((p) => p.date === targetDate);
      return { key: s.key, label: s.label, color: s.color, pt };
    });
  }, [pinnedDateIdx, allDates, seriesList]);

  const rangeStatsRows = useMemo<MerRangeStatRow[]>(() => {
    if (!rangeSel) return [];
    const from = Math.min(rangeSel.fromIdx, rangeSel.toIdx);
    const to = Math.max(rangeSel.fromIdx, rangeSel.toIdx);
    return seriesList.map((s) => {
      const slice = s.points.slice(from, to + 1);
      const start = slice[0]?.value ?? null;
      const end = slice[slice.length - 1]?.value ?? null;
      const chg = start && start > 0 && end !== null ? ((end - start) / start) * 100 : null;
      return { key: s.key, label: s.label, color: s.color, start, end, chg };
    });
  }, [rangeSel, seriesList]);

  const copyMultibuy = useCallback(
    (name: string) => {
      const clean = cleanItemName(name);
      if (!clean) return;
      void copyToClipboard(clean);
      pushToast(t("monitor.common.copiedMultibuy"), clean, "success");
    },
    [pushToast, t]
  );

  const memberColumns = useMemo<ColumnDef<MerMemberRow, unknown>[]>(
    () => buildLegacyMerMemberColumns(t, onSelectItem),
    [onSelectItem, t]
  );

  const moverColumns = useMemo<ColumnDef<MerMoverRow, unknown>[]>(
    () => buildLegacyMerMoverColumns(t, onSelectItem),
    [onSelectItem, t]
  );

  const memberContextMenu = useCallback(
    (row: MerMemberRow): TableContextItem<MerMemberRow>[] => {
      const tid = rowTid(row);
      const nm = String(row.name || tid);
      return [
        { label: t("monitor.common.viewKlineDetail"), disabled: tid <= 0, onClick: () => onSelectItem?.(tid, nm) },
        { label: t("monitor.common.copyMultibuy"), onClick: () => copyMultibuy(nm) },
      ];
    },
    [onSelectItem, copyMultibuy, t]
  );

  const moverContextMenu = useCallback(
    (row: MerMoverRow): TableContextItem<MerMoverRow>[] => {
      const tid = rowTid(row);
      const nm = String(row.name || tid);
      return [
        { label: t("monitor.common.viewKlineDetail"), disabled: tid <= 0, onClick: () => onSelectItem?.(tid, nm) },
        { label: t("monitor.common.copyMultibuy"), onClick: () => copyMultibuy(nm) },
      ];
    },
    [onSelectItem, copyMultibuy, t]
  );

  const clearSelection = useCallback(() => {
    setPinnedDateIdx(null);
    setRangeSel(null);
  }, []);

  const handlePointClick = useCallback((params: unknown) => {
    const p = params as { dataIndex?: number };
    if (typeof p?.dataIndex === "number") {
      setPinnedDateIdx((cur) => (cur === p.dataIndex ? null : p.dataIndex!));
    }
  }, []);

  const handleRangeSelect = useCallback((r: ChartRangeSelection) => setRangeSel(r), []);

  const selectRowByItem = useCallback(
    (row: { typeId?: number; type_id?: number; name?: string }) => {
      const tid = rowTid(row);
      if (tid > 0) onSelectItem?.(tid, String(row.name || tid));
    },
    [onSelectItem]
  );

  const cards = data?.cards ?? [];
  const diagnosis = data?.diagnosis ?? [];
  const breadth = data?.breadth;
  const members = data?.tables?.members ?? [];
  const qualifiedMovers = data?.tables?.qualified_movers ?? [];
  const marketMovers = data?.tables?.market_movers ?? [];
  const hubs = data?.hubs ?? [];

  return {
    days,
    setDays,
    selectedKey,
    setSelectedKey,
    showMa7,
    setShowMa7,
    tableTab,
    setTableTab,
    loading,
    loadMer,
    activeSeries,
    allDates,
    chartOption,
    pinnedDateIdx,
    pinnedRows,
    rangeSel,
    rangeStatsRows,
    clearSelection,
    handlePointClick,
    handleRangeSelect,
    memberColumns,
    moverColumns,
    memberContextMenu,
    moverContextMenu,
    cards,
    diagnosis,
    breadth,
    members,
    qualifiedMovers,
    marketMovers,
    hubs,
    selectRowByItem,
  };
}
