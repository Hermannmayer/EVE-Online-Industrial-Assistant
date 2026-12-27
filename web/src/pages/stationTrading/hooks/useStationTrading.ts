/**
 * 蹲站做市页面状态与防抖扫描 Hook（AbortController 防止旧请求覆盖新结果）。
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { apiGet } from "../../../lib/api";
import type { StationTradingRow, TradeProfile } from "../types";

export interface CharacterOption {
  character_id: number;
  character_name: string;
}

export const STATION_HUB_OPTIONS = [
  { id: 10000002, name: "Jita", label: "吉他 (Jita)", satellite: "Perimeter" },
  { id: 10000043, name: "Amarr", label: "艾玛 (Amarr)", satellite: "Ashab" },
  { id: 10000032, name: "Dodixie", label: "多迪谢 (Dodixie)", satellite: "Botane" },
  { id: 10000030, name: "Rens", label: "伦斯 (Rens)", satellite: null },
  { id: 10000028, name: "Hek", label: "赫克 (Hek)", satellite: null },
] as const;

export function useStationTrading() {
  const [regionId, setRegionId] = useState<number>(10000002);
  const [characters, setCharacters] = useState<CharacterOption[]>([]);
  const [characterId, setCharacterId] = useState<number | null>(null);
  const [useSatelliteBuy, setUseSatelliteBuy] = useState(false);
  const [satelliteOwnerTaxPct, setSatelliteOwnerTaxPct] = useState(0);
  const [buyRelists, setBuyRelists] = useState(2);
  const [sellRelists, setSellRelists] = useState(2);
  const [maxPositionIsk, setMaxPositionIsk] = useState(100_000_000);
  const [minDailyIsk, setMinDailyIsk] = useState(50_000_000);
  const [minNetMarginPct, setMinNetMarginPct] = useState(3.0);
  const [metaGroups, setMetaGroups] = useState<number[]>([]);
  const [selectedGroupId, setSelectedGroupId] = useState<number | null>(null);
  const [balanceFilter, setBalanceFilter] = useState<"" | "balanced">("");
  const [keyword, setKeyword] = useState("");
  const [sortBy, setSortBy] = useState("daily_net_profit");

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
    void apiGet<{ characters?: CharacterOption[] }>("/api/system/characters")
      .then((res) => {
        const list = res.characters || [];
        setCharacters(list);
        if (list.length > 0) setCharacterId((prev) => prev ?? list[0]!.character_id);
      })
      .catch(() => {
        setCharacters([]);
      });
  }, []);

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
      min_net_margin_pct: String(minNetMarginPct),
      sort_by: sortBy,
      limit: "500",
    });
    if (characterId) params.set("character_id", String(characterId));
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
      }>(`/api/commerce/station-trading/scan?${params.toString()}`);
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
    characterId,
    useSatelliteBuy,
    currentHub.satellite,
    satelliteOwnerTaxPct,
    buyRelists,
    sellRelists,
    maxPositionIsk,
    minDailyIsk,
    minNetMarginPct,
    metaGroups,
    selectedGroupId,
    balanceFilter,
    keyword,
    sortBy,
  ]);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadScan(), 200);
    return () => window.clearTimeout(timer);
  }, [loadScan]);

  return {
    regionId,
    setRegionId,
    currentHub,
    characters,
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
    minNetMarginPct,
    setMinNetMarginPct,
    metaGroups,
    setMetaGroups,
    selectedGroupId,
    setSelectedGroupId,
    balanceFilter,
    setBalanceFilter,
    keyword,
    setKeyword,
    sortBy,
    setSortBy,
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
