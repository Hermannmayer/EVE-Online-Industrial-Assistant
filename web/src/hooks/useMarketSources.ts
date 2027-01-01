/**
 * 统一多空间市场源（MarketSource）前端缓存 Hook 与安等/同步时间辅助函数。
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { apiGet, apiSend } from "../lib/api";
import { appQueryClient, fetchCached, STALE_TIME } from "../lib/queryClient";
import type { RhineSelectDot } from "../components/ui/RhineSelect";

export interface MarketSourceItem {
  source_id: string;
  kind: "region" | "npc_station" | "structure";
  short_label: string;
  full_name: string;
  region_id: number;
  solar_system_id: number;
  security_status: number | null;
  location_id: number;
  character_id: number | null;
  group_tag: string;
  custom_broker_fee_pct: number | null;
  is_builtin: boolean;
  is_benchmark: boolean;
  auto_sync: boolean;
  enabled: boolean;
  etag: string;
  expires_at: string;
  last_sync_at: string;
  status: "ok" | "idle" | "stale" | "auth_error" | "not_found";
  last_error: string;
}

export interface CreateMarketSourcePayload {
  kind: "region" | "npc_station" | "structure";
  region_id?: number;
  location_id?: number;
  solar_system_id?: number;
  security_status?: number | null;
  short_label?: string;
  full_name?: string;
  character_id?: number | null;
  group_tag?: string;
  custom_broker_fee_pct?: number | null;
  auto_sync?: boolean;
}

export const MARKET_SOURCES_QUERY_KEY = ["market", "sources"] as const;

export function securityToDot(sec: number | null | undefined): RhineSelectDot {
  if (sec === null || sec === undefined) return "highsec";
  if (sec >= 0.45) return "highsec";
  if (sec > 0) return "lowsec";
  return "nullsec";
}

export function formatSourceSyncAge(lastSyncAt: string): string {
  if (!lastSyncAt) return "";
  const ms = Date.parse(lastSyncAt);
  if (!Number.isFinite(ms)) return "";
  const mins = Math.max(0, Math.floor((Date.now() - ms) / 60000));
  if (mins < 1) return "<1m";
  if (mins < 60) return `${mins}m`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h`;
  return `${Math.floor(hours / 24)}d`;
}

export function toLegacyHubOrSourceId(src: MarketSourceItem): string {
  if (src.is_builtin && src.kind === "region") return src.short_label;
  return src.source_id;
}

export function useMarketSources() {
  const [sources, setSources] = useState<MarketSourceItem[]>([]);
  const [defaultSource, setDefaultSourceState] = useState<string>("Jita");
  const [loading, setLoading] = useState(false);

  const load = useCallback(async (force = false) => {
    setLoading(true);
    try {
      if (force) {
        appQueryClient.removeQueries({ queryKey: [...MARKET_SOURCES_QUERY_KEY] });
      }
      const res = await fetchCached(
        [...MARKET_SOURCES_QUERY_KEY],
        () => apiGet<{ items?: MarketSourceItem[]; default_source?: string }>("/api/market-sources"),
        STALE_TIME.CATALOG
      );
      setSources(Array.isArray(res.items) ? res.items : []);
      if (typeof res.default_source === "string" && res.default_source.trim()) {
        setDefaultSourceState(res.default_source.trim());
      }
    } catch {
      setSources((prev) => prev);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(false);
  }, [load]);

  const enabledSources = useMemo(() => sources.filter((s) => s.enabled), [sources]);
  const hasCustomSources = useMemo(() => sources.some((s) => !s.is_builtin), [sources]);

  const refreshSources = useCallback(async () => {
    await load(true);
  }, [load]);

  const createSource = useCallback(
    async (payload: CreateMarketSourcePayload) => {
      const res = await apiSend<{ ok: boolean; item: MarketSourceItem }>("POST", "/api/market-sources", payload);
      await load(true);
      return res.item;
    },
    [load]
  );

  const updateSource = useCallback(
    async (sourceId: string, patch: Partial<MarketSourceItem>) => {
      const res = await apiSend<{ ok: boolean; item: MarketSourceItem }>(
        "PATCH",
        `/api/market-sources/${encodeURIComponent(sourceId)}`,
        patch
      );
      await load(true);
      return res.item;
    },
    [load]
  );

  const deleteSource = useCallback(
    async (sourceId: string) => {
      await apiSend("DELETE", `/api/market-sources/${encodeURIComponent(sourceId)}`);
      await load(true);
    },
    [load]
  );

  const syncSource = useCallback(
    async (sourceId: string) => {
      const res = await apiSend<{ ok: boolean; status?: string; error?: string; rows?: number; not_modified?: boolean }>(
        "POST",
        `/api/market-sources/${encodeURIComponent(sourceId)}/sync?force=true`
      );
      await load(true);
      return res;
    },
    [load]
  );

  const setDefaultSource = useCallback(
    async (sourceId: string) => {
      const res = await apiSend<{ ok: boolean; default_source: string }>(
        "PATCH",
        "/api/market-sources/default",
        { source_id: sourceId }
      );
      const next = res.default_source || sourceId;
      setDefaultSourceState(next);
      appQueryClient.removeQueries({ queryKey: [...MARKET_SOURCES_QUERY_KEY] });
      return next;
    },
    []
  );

  return {
    sources,
    enabledSources,
    hasCustomSources,
    defaultSource,
    loading,
    refreshSources,
    setDefaultSource,
    createSource,
    updateSource,
    deleteSource,
    syncSource,
  };
}
