/**
 * 合同市场星域加载、预设星域切换、模糊搜索与 localStorage 持久化 Hook。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../../../lib/api";
import {
  DEFAULT_SAVED_REGIONS,
  HUB_REGION_IDS,
  type RegionSuggestItem,
  type SavedRegion,
} from "../types";
import {
  SAVED_REGIONS_STORAGE_KEY,
  SELECTED_REGIONS_STORAGE_KEY,
  type ContractRegionsState,
} from "./contractDataTypes";

function loadSavedRegionsFromStorage(): SavedRegion[] {
  try {
    const raw = window.localStorage.getItem(SAVED_REGIONS_STORAGE_KEY);
    if (!raw) return DEFAULT_SAVED_REGIONS;
    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed) || parsed.length === 0) return DEFAULT_SAVED_REGIONS;
    const defaultIds = new Set(DEFAULT_SAVED_REGIONS.map((r) => r.region_id));
    const cleaned: SavedRegion[] = [];
    const seen = new Set<number>();
    for (const item of parsed) {
      if (!item || typeof item !== "object") continue;
      const obj = item as Partial<SavedRegion>;
      const id = Number(obj.region_id ?? 0);
      if (!Number.isFinite(id) || id <= 0 || seen.has(id)) continue;
      seen.add(id);
      cleaned.push({
        region_id: id,
        name: String(obj.name || id),
        en_name: obj.en_name ? String(obj.en_name) : undefined,
        isDefault: Boolean(obj.isDefault || defaultIds.has(id)),
      });
    }
    return cleaned.length > 0 ? cleaned : DEFAULT_SAVED_REGIONS;
  } catch {
    return DEFAULT_SAVED_REGIONS;
  }
}

function loadSelectedRegionIdsFromStorage(): number[] {
  try {
    const raw = window.localStorage.getItem(SELECTED_REGIONS_STORAGE_KEY);
    if (!raw) return [HUB_REGION_IDS.Jita];
    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed)) return [HUB_REGION_IDS.Jita];
    return Array.from(
      new Set(parsed.map((v) => Number(v)).filter((n) => Number.isFinite(n) && n > 0))
    );
  } catch {
    return [HUB_REGION_IDS.Jita];
  }
}

/**
 * 管理合同市场星域列表、选中状态、搜索建议及本地持久化。
 * @param defaultLabel 星域标签的初始默认文案
 * @returns 星域状态与操作方法集合
 */
export function useContractRegions(defaultLabel: string): ContractRegionsState {
  const { t, i18n } = useTranslation();
  const isEn = i18n.resolvedLanguage === "en-US";
  const regionBoxRef = useRef<HTMLDivElement>(null);
  const regionSuggestReqRef = useRef(0);

  const [savedRegions, setSavedRegions] = useState<SavedRegion[]>(loadSavedRegionsFromStorage);
  const [selectedRegionIds, setSelectedRegionIds] = useState<number[]>(
    loadSelectedRegionIdsFromStorage
  );
  const [regionId, setRegionId] = useState<number>(() => {
    const ids = loadSelectedRegionIdsFromStorage();
    return ids.length === 1 ? ids[0]! : 0;
  });
  const [regionLabel, setRegionLabel] = useState(defaultLabel);
  const [regionQuery, setRegionQuery] = useState("");
  const [regionSuggests, setRegionSuggests] = useState<RegionSuggestItem[]>([]);
  const [suggestOpen, setSuggestOpen] = useState(false);

  useEffect(() => {
    try {
      window.localStorage.setItem(SAVED_REGIONS_STORAGE_KEY, JSON.stringify(savedRegions));
    } catch {
      // ignore storage quota errors
    }
  }, [savedRegions]);

  useEffect(() => {
    try {
      window.localStorage.setItem(SELECTED_REGIONS_STORAGE_KEY, JSON.stringify(selectedRegionIds));
    } catch {
      // ignore storage quota errors
    }
    setRegionId(selectedRegionIds.length === 1 ? selectedRegionIds[0]! : 0);
  }, [selectedRegionIds]);

  useEffect(() => {
    if (selectedRegionIds.length === 0) {
      setRegionLabel(t("contract.region.allUniverse"));
      return;
    }
    if (selectedRegionIds.length === 1) {
      const found = savedRegions.find((r) => r.region_id === selectedRegionIds[0]);
      if (found) {
        setRegionLabel(
          isEn
            ? found.en_name || found.name
            : found.en_name
              ? `${found.name} (${found.en_name})`
              : found.name
        );
      }
      return;
    }
    setRegionLabel(t("contract.region.selectedCount", { count: selectedRegionIds.length }));
  }, [selectedRegionIds, savedRegions, t, isEn]);

  useEffect(() => {
    const q = regionQuery.trim();
    const reqId = ++regionSuggestReqRef.current;
    if (!q) {
      setRegionSuggests([]);
      return;
    }
    const timer = window.setTimeout(() => {
      void apiGet<{ items?: RegionSuggestItem[] }>(
        `/api/commerce/contracts/regions?q=${encodeURIComponent(q)}&limit=30`
      )
        .then((res) => {
          if (reqId !== regionSuggestReqRef.current) return;
          const list = Array.isArray(res.items) ? res.items : [];
          setRegionSuggests(list);
          setSuggestOpen(list.length > 0);
        })
        .catch(() => {
          if (reqId === regionSuggestReqRef.current) setRegionSuggests([]);
        });
    }, 120);
    return () => window.clearTimeout(timer);
  }, [regionQuery]);

  useEffect(() => {
    return () => {
      regionSuggestReqRef.current += 1;
    };
  }, []);

  const addSavedRegion = useCallback((item: RegionSuggestItem, switchOnly = false) => {
    const rid = Number(item.region_id);
    if (!Number.isFinite(rid) || rid <= 0) return;
    setSavedRegions((prev) => {
      if (prev.some((r) => r.region_id === rid)) return prev;
      return [...prev, { region_id: rid, name: item.name, en_name: item.en_name, isDefault: false }];
    });
    if (switchOnly) {
      setSelectedRegionIds([rid]);
    } else {
      setSelectedRegionIds((prev) => (prev.includes(rid) ? prev : [...prev, rid]));
    }
  }, []);

  const removeSavedRegion = useCallback((id: number) => {
    setSavedRegions((prev) => prev.filter((r) => r.region_id !== id || r.isDefault));
    setSelectedRegionIds((prev) => prev.filter((rid) => rid !== id));
  }, []);

  const toggleSelectRegion = useCallback((id: number) => {
    setSelectedRegionIds((prev) =>
      prev.includes(id) ? prev.filter((rid) => rid !== id) : [...prev, id]
    );
  }, []);

  const selectOnlyRegion = useCallback((id: number) => {
    setSelectedRegionIds([id]);
  }, []);

  const selectAllSavedRegions = useCallback(() => {
    setSelectedRegionIds(savedRegions.map((r) => r.region_id));
  }, [savedRegions]);

  const selectUniverseAll = useCallback(() => {
    setSelectedRegionIds([]);
  }, []);

  const currentHubName = useMemo(() => {
    const entry = Object.entries(HUB_REGION_IDS).find(([, id]) => id === regionId);
    return entry ? entry[0] : "";
  }, [regionId]);

  return {
    savedRegions,
    selectedRegionIds,
    regionId,
    setRegionId,
    regionLabel,
    setRegionLabel,
    regionQuery,
    setRegionQuery,
    regionSuggests,
    setRegionSuggests,
    suggestOpen,
    setSuggestOpen,
    addSavedRegion,
    removeSavedRegion,
    toggleSelectRegion,
    selectOnlyRegion,
    selectAllSavedRegions,
    selectUniverseAll,
    regionBoxRef,
    currentHubName,
  };
}
