/** 关注列表面板的数据加载、选择状态与预警轮询 Hook。 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../../../lib/api";
import { fetchCached, STALE_TIME } from "../../../lib/queryClient";
import { useShellStore } from "../../../stores/useShellStore";
import type { AlertPayload, HubOption, PushToast, WatchDetailPayload, WatchItem } from "../types/watchlist";
import { ALERT_POLL_MS, DEFAULT_HUBS } from "../components/watchlist/watchlistFormat";

export interface UseWatchlistDataArgs {
  pushToast: PushToast;
  sseVersion: number;
}

export function useWatchlistData({ pushToast, sseVersion }: UseWatchlistDataArgs) {
  const { i18n } = useTranslation();
  const isActive = useShellStore((s) => s.activeNav === "watchlist");
  const [items, setItems] = useState<WatchItem[]>([]);
  const [hubs, setHubs] = useState<HubOption[]>(DEFAULT_HUBS);
  const [loading, setLoading] = useState(false);
  const [filterRegion, setFilterRegion] = useState<string>("all");
  const [sortKey, setSortKey] = useState<string>("updated");
  const [selectedId, setSelectedId] = useState<number | null>(null);

  const [alertState, setAlertState] = useState<AlertPayload>({
    count: 0,
    threshold_count: 0,
    alerts: [],
    summary: "",
  });
  const [checkingAlerts, setCheckingAlerts] = useState(false);

  const [detail, setDetail] = useState<WatchDetailPayload | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [klineDays, setKlineDays] = useState<number>(90);
  const [showMaterials, setShowMaterials] = useState<boolean>(true);

  const prevSseRef = useRef(sseVersion);

  const loadList = useCallback(
    async (keepSelection = true, forceFresh = false) => {
      setLoading(true);
      try {
        const params = new URLSearchParams({ sort: sortKey });
        if (filterRegion !== "all") params.set("region", filterRegion);
        const res = await fetchCached(
          ["pulse", "watchlist", filterRegion, sortKey],
          () =>
            apiGet<{ items: WatchItem[]; hubs?: HubOption[]; total: number }>(
              `/api/pulse/watchlist?${params.toString()}`
            ),
          STALE_TIME.MARKET,
          forceFresh
        );
        const nextItems = res.items || [];
        setItems(nextItems);
        if (res.hubs && res.hubs.length > 0) setHubs(res.hubs);
        setSelectedId((prev) => {
          if (keepSelection && prev !== null && nextItems.some((it) => it.id === prev)) return prev;
          return nextItems.length > 0 ? nextItems[0].id : null;
        });
      } catch (err) {
        pushToast(
          i18n.t("monitor.common.watchlist"),
          i18n.t("monitor.common.loadFailed", { error: String(err) }),
          "error"
        );
      } finally {
        setLoading(false);
      }
    },
    [filterRegion, sortKey, pushToast]
  );

  const checkAlerts = useCallback(
    async (manual = false) => {
      if (manual) setCheckingAlerts(true);
      try {
        const res = await fetchCached(
          ["pulse", "watchlist", "alerts"],
          () => apiGet<AlertPayload>("/api/pulse/watchlist/alerts?cooldown_minutes=0"),
          STALE_TIME.PLANS,
          manual
        );
        setAlertState(res);
        if (manual) {
          const hit = res.threshold_count > 0 || res.count > 0;
          pushToast(
            i18n.t("monitor.watchlist.alerts.done"),
            hit
              ? res.summary ||
                  i18n.t("monitor.watchlist.alerts.triggered", {
                    count: res.threshold_count || res.count,
                  })
              : i18n.t("monitor.watchlist.alerts.none"),
            hit ? "warning" : "info"
          );
        }
      } catch {
        if (manual) {
          pushToast(
            i18n.t("monitor.watchlist.alerts.title"),
            i18n.t("monitor.watchlist.alerts.requestFailed"),
            "error"
          );
        }
      } finally {
        if (manual) setCheckingAlerts(false);
      }
    },
    [pushToast]
  );

  const loadDetail = useCallback(
    async (itemId: number | null, days: number, includeMaterials: boolean, forceFresh = false) => {
      if (itemId === null) {
        setDetail(null);
        return;
      }
      setDetailLoading(true);
      try {
        const res = await fetchCached(
          ["pulse", "watchlist", "detail", itemId, days, includeMaterials],
          () =>
            apiGet<WatchDetailPayload>(
              `/api/pulse/watchlist/${itemId}/detail?days=${days}&include_materials=${includeMaterials ? "true" : "false"}`
            ),
          STALE_TIME.MARKET,
          forceFresh
        );
        setDetail(res);
      } catch (err) {
        setDetail(null);
        pushToast(
          i18n.t("monitor.watchlist.detail.title"),
          i18n.t("monitor.watchlist.detail.loadFailed", { error: String(err) }),
          "error"
        );
      } finally {
        setDetailLoading(false);
      }
    },
    [pushToast]
  );

  useEffect(() => {
    const isSseBump = prevSseRef.current !== sseVersion;
    prevSseRef.current = sseVersion;
    void loadList(true, isSseBump);
  }, [loadList, sseVersion]);

  useEffect(() => {
    void checkAlerts(false);
    if (!isActive) return;
    const timer = window.setInterval(() => {
      if (!document.hidden) void checkAlerts(false);
    }, ALERT_POLL_MS);
    return () => window.clearInterval(timer);
  }, [isActive, checkAlerts]);

  useEffect(() => {
    void loadDetail(selectedId, klineDays, showMaterials);
  }, [selectedId, klineDays, showMaterials, loadDetail]);

  const activeItem = useMemo(
    () => items.find((it) => it.id === selectedId) ?? detail?.item ?? null,
    [items, selectedId, detail]
  );

  const triggeredCount = alertState.threshold_count > 0 ? alertState.threshold_count : alertState.count;

  return {
    items,
    setItems,
    hubs,
    loading,
    filterRegion,
    setFilterRegion,
    sortKey,
    setSortKey,
    selectedId,
    setSelectedId,
    alertState,
    checkingAlerts,
    detail,
    setDetail,
    detailLoading,
    klineDays,
    setKlineDays,
    showMaterials,
    setShowMaterials,
    activeItem,
    triggeredCount,
    loadList,
    checkAlerts,
    loadDetail,
  };
}
