/**
 * 蹲站做市页面状态与防抖扫描 Hook（AbortController 防止旧请求覆盖新结果）。
 */

import { useCallback, useEffect, useRef, useState } from "react";
import i18n from "../../../i18n";
import { apiGet } from "../../../lib/api";
import { fetchCached, STALE_TIME } from "../../../lib/queryClient";
import type { StationTradingRow, TradeProfile } from "../types";

export interface CharacterOption {
  character_id: number | null;
  character_name: string;
}

export const STATION_HUB_OPTIONS = [
  { id: 10000002, name: "Jita", get label() { return i18n.t("trade.station.hubs.Jita"); }, satellite: "Perimeter" },
  { id: 10000043, name: "Amarr", get label() { return i18n.t("trade.station.hubs.Amarr"); }, satellite: "Ashab" },
  { id: 10000032, name: "Dodixie", get label() { return i18n.t("trade.station.hubs.Dodixie"); }, satellite: "Botane" },
  { id: 10000030, name: "Rens", get label() { return i18n.t("trade.station.hubs.Rens"); }, satellite: null },
  { id: 10000042, name: "Hek", get label() { return i18n.t("trade.station.hubs.Hek"); }, satellite: null },
] as const;

export function useStationTrading() {
  const [regionId, setRegionId] = useState<number>(10000002);
  const [sourceId, setSourceId] = useState<string>("region:10000002");
  const [characters, setCharacters] = useState<CharacterOption[]>([]);
  const [selectedCharName, setSelectedCharName] = useState<string>("");
  const [characterId, setCharacterId] = useState<number | null>(null);
  const [useSatelliteBuy, setUseSatelliteBuy] = useState(false);
  const [satelliteOwnerTaxPct, setSatelliteOwnerTaxPct] = useState(0);
  const [buyRelists, setBuyRelists] = useState(2);
  const [sellRelists, setSellRelists] = useState(2);
  const [maxPositionIsk, setMaxPositionIsk] = useState(100_000_000);
  const [minDailyIsk, setMinDailyIsk] = useState(50_000_000);
  const [minDailyOrders, setMinDailyOrders] = useState(5);
  const [minDailyVolume, setMinDailyVolume] = useState(0);
  const [minBuyPrice, setMinBuyPrice] = useState(0);
  const [maxBuyPrice, setMaxBuyPrice] = useState(0);
  const [minBreakevenRelists, setMinBreakevenRelists] = useState(0);
  const [minNetMarginPct, setMinNetMarginPct] = useState(3.0);
  const [filterAnomalies, setFilterAnomalies] = useState(true);
  const [maxPriceDeviationPct, setMaxPriceDeviationPct] = useState(45);
  const [maxMarginAnomalyPct, setMaxMarginAnomalyPct] = useState(60);
  const [metaGroups, setMetaGroups] = useState<number[]>([]);
  const [selectedGroupId, setSelectedGroupId] = useState<number | null>(null);
  const [selectedGroupName, setSelectedGroupName] = useState<string>("");
  const [balanceFilter, setBalanceFilter] = useState<"" | "balanced" | "easy_buy" | "easy_sell">("");
  const [keyword, setKeyword] = useState("");
  const [sortBy, setSortBy] = useState("daily_net_profit");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");

  const [profile, setProfile] = useState<TradeProfile | null>(null);
  const [rows, setRows] = useState<StationTradingRow[]>([]);
  const [totalMatched, setTotalMatched] = useState(0);
  const [elapsedMs, setElapsedMs] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [selectedRow, setSelectedRow] = useState<StationTradingRow | null>(null);
  const [treeOpen, setTreeOpen] = useState(false);

  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    let cancelled = false;
    void fetchCached(
      ["system", "characters"],
      () =>
        apiGet<{
          names?: string[];
          data?: { current?: string };
          esi_meta?: Record<string, { esi_character_id?: number; esi_name?: string }>;
        }>("/api/system/characters"),
      STALE_TIME.CATALOG
    )
      .then((res) => {
        if (cancelled) return;
        const names = Array.isArray(res.names) ? res.names : [];
        const meta = res.esi_meta || {};
        const list: CharacterOption[] = names.map((displayName) => ({
          character_id: meta[displayName]?.esi_character_id ? Number(meta[displayName].esi_character_id) : null,
          character_name: displayName,
        }));
        setCharacters(list);
        const preferred = res.data?.current && names.includes(res.data.current) ? res.data.current : names[0] || "";
        if (preferred) {
          setSelectedCharName((prev) => prev || preferred);
          setCharacterId((prev) => prev ?? (meta[preferred]?.esi_character_id ? Number(meta[preferred].esi_character_id) : null));
        }
      })
      .catch(() => {
        if (!cancelled) setCharacters([]);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const selectCharacter = (name: string) => {
    setSelectedCharName(name);
    const hit = characters.find((c) => c.character_name === name);
    setCharacterId(hit?.character_id ?? null);
  };

  const currentHub = STATION_HUB_OPTIONS.find((h) => h.id === regionId) || STATION_HUB_OPTIONS[0];

  const loadScan = useCallback(async () => {
    if (abortRef.current) abortRef.current.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setLoading(true);
    setError("");

    const params = new URLSearchParams({
      region_id: String(regionId),
      use_satellite_buy: String(Boolean(useSatelliteBuy && currentHub.satellite)),
      satellite_owner_tax_pct: String(satelliteOwnerTaxPct),
      buy_relists: String(buyRelists),
      sell_relists: String(sellRelists),
      max_position_isk: String(maxPositionIsk),
      min_daily_isk: String(minDailyIsk),
      min_daily_orders: String(minDailyOrders),
      min_daily_volume: String(minDailyVolume),
      min_buy_price: String(minBuyPrice),
      max_buy_price: String(maxBuyPrice),
      min_breakeven_relists: String(minBreakevenRelists),
      min_net_margin_pct: String(minNetMarginPct),
      filter_anomalies: String(filterAnomalies),
      max_price_deviation_pct: String(maxPriceDeviationPct),
      max_margin_anomaly_pct: String(maxMarginAnomalyPct),
      sort_by: sortBy,
      sort_dir: sortDir,
      limit: "500",
    });
    if (characterId) params.set("character_id", String(characterId));
    if (sourceId) params.set("source_id", sourceId);
    if (selectedCharName) params.set("char_name", selectedCharName);
    if (metaGroups.length > 0) params.set("meta_groups", metaGroups.join(","));
    if (selectedGroupId) params.set("group_ids", String(selectedGroupId));
    if (balanceFilter) params.set("balance_filter", balanceFilter);
    if (keyword.trim()) params.set("q", keyword.trim());

    try {
      const res = await apiGet<{
        profile: TradeProfile;
        total_matched: number;
        elapsed_ms: number;
        items: StationTradingRow[];
      }>(`/api/commerce/station-trading/scan?${params.toString()}`, { signal: ctrl.signal });
      if (ctrl.signal.aborted) return;
      setProfile(res.profile);
      setRows(res.items || []);
      setTotalMatched(res.total_matched || 0);
      setElapsedMs(res.elapsed_ms || 0);
    } catch (err) {
      if (!ctrl.signal.aborted) setError(String(err));
    } finally {
      if (!ctrl.signal.aborted) setLoading(false);
    }
  }, [
    regionId,
    sourceId,
    characterId,
    selectedCharName,
    useSatelliteBuy,
    currentHub.satellite,
    satelliteOwnerTaxPct,
    buyRelists,
    sellRelists,
    maxPositionIsk,
    minDailyIsk,
    minDailyOrders,
    minDailyVolume,
    minBuyPrice,
    maxBuyPrice,
    minBreakevenRelists,
    minNetMarginPct,
    filterAnomalies,
    maxPriceDeviationPct,
    maxMarginAnomalyPct,
    metaGroups,
    selectedGroupId,
    balanceFilter,
    keyword,
    sortBy,
    sortDir,
  ]);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadScan(), 200);
    return () => window.clearTimeout(timer);
  }, [loadScan]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const toggleSort = (col: string) => {
    if (sortBy === col) {
      setSortDir((d) => (d === "desc" ? "asc" : "desc"));
    } else {
      setSortBy(col);
      setSortDir("desc");
    }
  };

  const resetFilters = () => {
    setMetaGroups([]);
    setSelectedGroupId(null);
    setSelectedGroupName("");
    setBalanceFilter("");
    setMinNetMarginPct(3.0);
    setMinDailyIsk(50_000_000);
    setMinDailyOrders(5);
    setMinDailyVolume(0);
    setMinBuyPrice(0);
    setMaxBuyPrice(0);
    setMinBreakevenRelists(0);
    setMaxPositionIsk(100_000_000);
    setFilterAnomalies(true);
    setMaxPriceDeviationPct(45);
    setMaxMarginAnomalyPct(60);
    setKeyword("");
  };

  return {
    regionId,
    setRegionId,
    sourceId,
    setSourceId,
    currentHub,
    characters,
    selectedCharName,
    selectCharacter,
    characterId,
    setCharacterId,
    useSatelliteBuy,
    setUseSatelliteBuy,
    satelliteOwnerTaxPct,
    setSatelliteOwnerTaxPct,
    buyRelists,
    setBuyRelists,
    sellRelists,
    setSellRelists,
    maxPositionIsk,
    setMaxPositionIsk,
    minDailyIsk,
    setMinDailyIsk,
    minDailyOrders,
    setMinDailyOrders,
    minDailyVolume,
    setMinDailyVolume,
    minBuyPrice,
    setMinBuyPrice,
    maxBuyPrice,
    setMaxBuyPrice,
    minBreakevenRelists,
    setMinBreakevenRelists,
    minNetMarginPct,
    setMinNetMarginPct,
    resetFilters,
    filterAnomalies,
    setFilterAnomalies,
    maxPriceDeviationPct,
    setMaxPriceDeviationPct,
    maxMarginAnomalyPct,
    setMaxMarginAnomalyPct,
    metaGroups,
    setMetaGroups,
    selectedGroupId,
    setSelectedGroupId,
    selectedGroupName,
    setSelectedGroupName,
    balanceFilter,
    setBalanceFilter,
    keyword,
    setKeyword,
    sortBy,
    setSortBy,
    sortDir,
    toggleSort,
    profile,
    rows,
    totalMatched,
    elapsedMs,
    loading,
    error,
    selectedRow,
    setSelectedRow,
    treeOpen,
    setTreeOpen,
    reload: loadScan,
  };
}
