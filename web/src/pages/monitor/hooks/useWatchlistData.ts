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
  active?: boolean;
}

export function useWatchlistData({ pushToast, sseVersion, active = true }: UseWatchlistDataArgs) {
  const { i18n } = useTranslation();
  const isActive = useShellStore((s) => s.activeNav === "watchlist") && active;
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
  const pushToastRef = useRef(pushToast);
  pushToastRef.current = pushToast;
  const i18nRef = useRef(i18n);
  i18nRef.current = i18n;
  const listReqIdRef = useRef(0);
  const detailReqIdRef = useRef(0);
  const alertReqIdRef = useRef(0);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      listReqIdRef.current += 1;
      detailReqIdRef.current += 1;
      alertReqIdRef.current += 1;
    };
  }, []);

  const loadList = useCallback(
    async (keepSelection = true, forceFresh = false) => {
      const reqId = ++listReqIdRef.current;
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
        if (!mountedRef.current || reqId !== listReqIdRef.current) return;
        const nextItems = res.items || [];
        setItems(nextItems);
        if (res.hubs && res.hubs.length > 0) setHubs(res.hubs);
        setSelectedId((prev) => {
          if (keepSelection && prev !== null && nextItems.some((it) => it.id === prev)) return prev;
          return nextItems.length > 0 ? nextItems[0].id : null;
        });
      } catch (err) {
        if (!mountedRef.current || reqId !== listReqIdRef.current) return;
        pushToastRef.current(
          i18nRef.current.t("monitor.common.watchlist"),
          i18nRef.current.t("monitor.common.loadFailed", { error: String(err) }),
          "error"
        );
      } finally {
        if (mountedRef.current && reqId === listReqIdRef.current) setLoading(false);
      }
    },
    [filterRegion, sortKey]
  );

  const checkAlerts = useCallback(
    async (manual = false) => {
      const reqId = ++alertReqIdRef.current;
      if (manual) setCheckingAlerts(true);
      try {
        const res = await fetchCached(
          ["pulse", "watchlist", "alerts"],
          () => apiGet<AlertPayload>(`/api/pulse/watchlist/alerts?cooldown_minutes=${manual ? 0 : 60}`),
          STALE_TIME.PLANS,
          manual
        );
        if (!mountedRef.current || reqId !== alertReqIdRef.current) return;
        setAlertState(res);
        if (manual) {
          const hit = res.threshold_count > 0;
          pushToastRef.current(
            i18nRef.current.t("monitor.watchlist.alerts.done"),
            hit
              ? res.summary ||
                  i18nRef.current.t("monitor.watchlist.alerts.triggered", {
                    count: res.threshold_count,
                  })
              : i18nRef.current.t("monitor.watchlist.alerts.none"),
            hit ? "warning" : "info"
          );
        }
      } catch {
        if (manual && mountedRef.current && reqId === alertReqIdRef.current) {
          pushToastRef.current(
            i18nRef.current.t("monitor.watchlist.alerts.title"),
            i18nRef.current.t("monitor.watchlist.alerts.requestFailed"),
            "error"
          );
        }
      } finally {
        if (manual && mountedRef.current && reqId === alertReqIdRef.current) setCheckingAlerts(false);
      }
    },
    []
  );

  const loadDetail = useCallback(
    async (itemId: number | null, days: number, includeMaterials: boolean, forceFresh = false) => {
      const reqId = ++detailReqIdRef.current;
      if (itemId === null) {
        setDetail(null);
        setDetailLoading(false);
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
        if (!mountedRef.current || reqId !== detailReqIdRef.current) return;
        setDetail(res);
      } catch (err) {
        if (!mountedRef.current || reqId !== detailReqIdRef.current) return;
        setDetail(null);
        pushToastRef.current(
          i18nRef.current.t("monitor.watchlist.detail.title"),
          i18nRef.current.t("monitor.watchlist.detail.loadFailed", { error: String(err) }),
          "error"
        );
      } finally {
        if (mountedRef.current && reqId === detailReqIdRef.current) setDetailLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    const isSseBump = prevSseRef.current !== sseVersion;
    prevSseRef.current = sseVersion;
    void loadList(true, isSseBump);
  }, [loadList, sseVersion]);

  useEffect(() => {
    if (!isActive) return;
    void checkAlerts(false);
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

  const triggeredCount = alertState.threshold_count;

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
