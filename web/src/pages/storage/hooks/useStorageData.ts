/**
 * 仓库管理页数据 Hook：机库、库存、蓝图加载与筛选、价格源设置及派生指标。
 */

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type Dispatch,
  type SetStateAction,
} from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../../lib/api";
import { fetchCached, STALE_TIME } from "../../../lib/queryClient";
import { useActiveSignal } from "../../../hooks/useActiveSignal";
import { useShellStore } from "../../../stores/useShellStore";
import { getHangarDisplayLabel, type HangarOption } from "../../../components/dialogs/StorageDialogs";
import type { FAiDrawerMetric } from "../../../components/ui/FAiDrawer";
import {
  DEFAULT_PRICE_SETTINGS,
  normalizePriceSettings,
  type BlueprintRow,
  type BlueprintSummary,
  type InventoryItemRow,
  type InventoryTotals,
  type MarketCategory,
  type PriceSettings,
  type StorageTab,
} from "../types";

export interface StorageData {
  activeTab: StorageTab;
  setActiveTab: Dispatch<SetStateAction<StorageTab>>;
  hangars: HangarOption[];
  hangarId: number | null;
  setHangarId: Dispatch<SetStateAction<number | null>>;
  hangarsLoaded: boolean;
  items: InventoryItemRow[];
  itemTotals: InventoryTotals;
  itemsLoading: boolean;
  blueprints: BlueprintRow[];
  bpSummary: BlueprintSummary;
  categories: MarketCategory[];
  priceSettings: PriceSettings;
  bpsLoading: boolean;
  bpTypeFilter: string;
  setBpTypeFilter: Dispatch<SetStateAction<string>>;
  bpTechFilter: string;
  setBpTechFilter: Dispatch<SetStateAction<string>>;
  bpMarketGroupId: number | null;
  setBpMarketGroupId: Dispatch<SetStateAction<number | null>>;
  bpOnlyUnused: boolean;
  setBpOnlyUnused: Dispatch<SetStateAction<boolean>>;
  bpOnlyProfitable: boolean;
  setBpOnlyProfitable: Dispatch<SetStateAction<boolean>>;
  bpOnlyReady: boolean;
  setBpOnlyReady: Dispatch<SetStateAction<boolean>>;
  bpSearchInput: string;
  setBpSearchInput: Dispatch<SetStateAction<string>>;
  loadHangars: () => Promise<void>;
  loadItems: (activeHangar?: number | null) => Promise<void>;
  loadBlueprints: (activeHangar?: number | null) => Promise<void>;
  handlePriceSettingsChange: (patch: Partial<PriceSettings>) => Promise<void>;
  currentHangarLabel: string;
  filteredBlueprints: BlueprintRow[];
  shortageItems: InventoryItemRow[];
  otherHangarsForPick: HangarOption[];
  drawerMetrics: FAiDrawerMetric[];
  drawerSummary: string;
}

export function useStorageData(active = true): StorageData {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);

  const rawInventoryTick = useShellStore(
    (s) =>
      (s.eventVersion.inventory_changed || 0) +
      (s.eventVersion.inventory || 0) +
      (s.eventVersion.prices_updated || 0)
  );
  const rawIndustryTick = useShellStore(
    (s) => (s.eventVersion.plans_changed || 0) + (s.eventVersion.industry || 0)
  );
  const rawHangarTick = useShellStore((s) => s.eventVersion.hangar_config_changed || 0);
  const inventoryTick = useActiveSignal(rawInventoryTick, active);
  const industryTick = useActiveSignal(rawIndustryTick, active);
  const hangarTick = useActiveSignal(rawHangarTick, active);

  const prevInvTick = useRef(inventoryTick);
  const prevIndTick = useRef(industryTick);
  const prevHangarTick = useRef(hangarTick);

  const [activeTab, setActiveTab] = useState<StorageTab>("items");
  const [hangars, setHangars] = useState<HangarOption[]>([]);
  const [hangarId, setHangarId] = useState<number | null>(null);
  const [hangarsLoaded, setHangarsLoaded] = useState(false);

  const [items, setItems] = useState<InventoryItemRow[]>([]);
  const [itemTotals, setItemTotals] = useState<InventoryTotals>({
    item_count: 0,
    sell_total_value: 0,
    unreliable_count: 0,
    unreliable_value: 0,
    book_total_cost: 0,
  });
  const [itemsLoading, setItemsLoading] = useState(false);

  const [blueprints, setBlueprints] = useState<BlueprintRow[]>([]);
  const [bpSummary, setBpSummary] = useState<BlueprintSummary>({ total: 0, bpo: 0, bpc: 0, unused: 0 });
  const [categories, setCategories] = useState<MarketCategory[]>([]);
  const [priceSettings, setPriceSettings] = useState<PriceSettings>(DEFAULT_PRICE_SETTINGS);
  const [bpsLoading, setBpsLoading] = useState(false);

  const [bpTypeFilter, setBpTypeFilter] = useState<string>("all");
  const [bpTechFilter, setBpTechFilter] = useState<string>("all");
  const [bpMarketGroupId, setBpMarketGroupId] = useState<number | null>(null);
  const [bpOnlyUnused, setBpOnlyUnused] = useState(false);
  const [bpOnlyProfitable, setBpOnlyProfitable] = useState(false);
  const [bpOnlyReady, setBpOnlyReady] = useState(false);
  const [bpSearchInput, setBpSearchInput] = useState("");
  const [bpSearchQuery, setBpSearchQuery] = useState("");

  useEffect(() => {
    const timer = window.setTimeout(() => setBpSearchQuery(bpSearchInput.trim()), 200);
    return () => window.clearTimeout(timer);
  }, [bpSearchInput]);

  const loadHangars = useCallback(async (forceFresh = false) => {
    try {
      const res = await fetchCached(
        ["inventory", "hangars"],
        () => apiGet<{ items?: HangarOption[] }>("/api/inventory/hangars"),
        STALE_TIME.CATALOG,
        forceFresh
      );
      const list = Array.isArray(res.items) ? res.items : [];
      setHangars(list);
      setHangarId((prev) => {
        if (prev !== null && list.some((h) => h.id === prev)) return prev;
        return list[0]?.id ?? null;
      });
    } catch (err) {
      pushToast(t("storage.toasts.loadHangarsFailed"), String(err), "error");
    } finally {
      setHangarsLoaded(true);
    }
  }, [pushToast, t]);

  const itemsReqRef = useRef(0);
  const bpsReqRef = useRef(0);
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const loadItems = useCallback(
    async (activeHangar: number | null = hangarId, forceFresh = false) => {
      const reqId = ++itemsReqRef.current;
      if (activeHangar === null) {
        setItems([]);
        setItemTotals({
          item_count: 0,
          sell_total_value: 0,
          unreliable_count: 0,
          unreliable_value: 0,
          book_total_cost: 0,
        });
        setItemsLoading(false);
        return;
      }
      setItemsLoading(true);
      try {
        const res = await fetchCached(
          ["inventory", "items", activeHangar],
          () =>
            apiGet<{
              items?: InventoryItemRow[];
              item_count?: number;
              sell_total_value?: number;
              unreliable_count?: number;
              unreliable_value?: number;
              book_total_cost?: number;
            }>(`/api/inventory/items?hangar_id=${activeHangar}`),
          STALE_TIME.PLANS,
          forceFresh
        );
        if (!mountedRef.current || reqId !== itemsReqRef.current) return;
        const rows = Array.isArray(res.items) ? res.items : [];
        setItems(rows);
        setItemTotals({
          item_count: Number(res.item_count ?? rows.length),
          sell_total_value: Number(res.sell_total_value ?? 0),
          unreliable_count: Number(res.unreliable_count ?? 0),
          unreliable_value: Number(res.unreliable_value ?? 0),
          book_total_cost: Number(res.book_total_cost ?? 0),
        });
      } catch (err) {
        if (mountedRef.current && reqId === itemsReqRef.current) {
          pushToast(t("storage.toasts.loadItemsFailed"), String(err), "error");
        }
      } finally {
        if (mountedRef.current && reqId === itemsReqRef.current) setItemsLoading(false);
      }
    },
    [hangarId, pushToast, t]
  );

  const loadBlueprints = useCallback(
    async (activeHangar: number | null = hangarId, forceFresh = false) => {
      const reqId = ++bpsReqRef.current;
      if (activeHangar === null) {
        setBlueprints([]);
        setBpSummary({ total: 0, bpo: 0, bpc: 0, unused: 0 });
        setBpsLoading(false);
        return;
      }
      setBpsLoading(true);
      try {
        const params = new URLSearchParams();
        params.set("hangar_id", String(activeHangar));
        if (bpTypeFilter && bpTypeFilter !== "all") params.set("type_filter", bpTypeFilter);
        if (bpTechFilter && bpTechFilter !== "all" && bpTechFilter !== "faction") {
          params.set("tech_level", bpTechFilter);
        }
        if (bpMarketGroupId !== null) params.set("market_group_id", String(bpMarketGroupId));
        if (bpSearchQuery) params.set("q", bpSearchQuery);
        const qs = params.toString();
        const res = await fetchCached(
          ["inventory", "blueprints", qs],
          () =>
            apiGet<{
              items?: BlueprintRow[];
              summary?: BlueprintSummary;
              categories?: MarketCategory[];
              price_settings?: Partial<PriceSettings>;
            }>(`/api/inventory/blueprints${qs ? `?${qs}` : ""}`),
          STALE_TIME.PLANS,
          forceFresh
        );
        if (!mountedRef.current || reqId !== bpsReqRef.current) return;
        setBlueprints(Array.isArray(res.items) ? res.items : []);
        if (res.summary) setBpSummary(res.summary);
        if (Array.isArray(res.categories)) setCategories(res.categories);
        if (res.price_settings) setPriceSettings(normalizePriceSettings(res.price_settings));
      } catch (err) {
        if (mountedRef.current && reqId === bpsReqRef.current) {
          pushToast(t("storage.toasts.loadBlueprintsFailed"), String(err), "error");
        }
      } finally {
        if (mountedRef.current && reqId === bpsReqRef.current) setBpsLoading(false);
      }
    },
    [hangarId, bpTypeFilter, bpTechFilter, bpMarketGroupId, bpSearchQuery, pushToast, t]
  );

  useEffect(() => {
    void loadHangars();
  }, [loadHangars]);

  useEffect(() => {
    if (!hangarsLoaded) return;
    void loadItems(hangarId);
  }, [hangarsLoaded, hangarId, loadItems]);

  useEffect(() => {
    if (!hangarsLoaded) return;
    void loadBlueprints(hangarId);
  }, [hangarsLoaded, hangarId, bpTypeFilter, bpTechFilter, bpMarketGroupId, bpSearchQuery, loadBlueprints]);

  useEffect(() => {
    if (prevHangarTick.current === hangarTick) return;
    prevHangarTick.current = hangarTick;
    void loadHangars(true);
  }, [hangarTick, loadHangars]);

  useEffect(() => {
    if (prevInvTick.current === inventoryTick) return;
    prevInvTick.current = inventoryTick;
    void loadItems(hangarId, true);
    void loadBlueprints(hangarId, true);
  }, [inventoryTick, hangarId, loadItems, loadBlueprints]);

  useEffect(() => {
    if (prevIndTick.current === industryTick) return;
    prevIndTick.current = industryTick;
    void loadItems(hangarId, true);
    void loadBlueprints(hangarId, true);
  }, [industryTick, hangarId, loadItems, loadBlueprints]);

  const currentHangar = useMemo(
    () => (hangarId !== null ? hangars.find((h) => h.id === hangarId) ?? null : null),
    [hangars, hangarId]
  );

  const currentHangarLabel = currentHangar
    ? getHangarDisplayLabel(currentHangar)
    : t("storage.header.unconfiguredHangar");

  const filteredBlueprints = useMemo(() => {
    return blueprints.filter((bp) => {
      if (bpOnlyUnused && bp.occupied) return false;
      if (bpOnlyProfitable && (bp.profit_per_run == null || bp.profit_per_run <= 0)) return false;
      if (bpOnlyReady && (bp.occupied || (!bp.is_bpo && bp.runs <= 0))) return false;
      if (bpTechFilter === "faction") {
        if (bp.tech_level_num < 4) {
          return false;
        }
      }
      return true;
    });
  }, [blueprints, bpOnlyUnused, bpOnlyProfitable, bpOnlyReady, bpTechFilter]);

  const shortageItems = useMemo(
    () => items.filter((r) => Number(r.shortage || 0) > 0),
    [items]
  );

  const priceSettingsReqRef = useRef(0);
  const priceSettingsRef = useRef(priceSettings);
  priceSettingsRef.current = priceSettings;

  const handlePriceSettingsChange = useCallback(
    async (patch: Partial<PriceSettings>) => {
      const reqId = ++priceSettingsReqRef.current;
      const prevSnapshot = priceSettingsRef.current;
      const next = normalizePriceSettings({ ...prevSnapshot, ...patch });
      setPriceSettings(next);
      try {
        await apiSend("PATCH", "/api/system/settings", { price_settings: next });
        if (reqId === priceSettingsReqRef.current) {
          await loadBlueprints(hangarId);
        }
      } catch (err) {
        if (reqId === priceSettingsReqRef.current) {
          setPriceSettings(prevSnapshot);
        }
        pushToast(t("storage.toasts.priceSettingsFailed"), String(err), "error");
      }
    },
    [hangarId, loadBlueprints, pushToast, t]
  );

  const drawerMetrics = useMemo<FAiDrawerMetric[]>(() => {
    if (activeTab === "blueprints") {
      return [
        {
          label: t("storage.drawer.metrics.blueprintTotal"),
          value: fmtNum(bpSummary.total),
          sub: t("storage.drawer.metrics.blueprintFiltered", {
            count: filteredBlueprints.length,
          }),
        },
        {
          label: t("storage.drawer.metrics.originals"),
          value: fmtNum(bpSummary.bpo),
          tone: "cyan",
        },
        {
          label: t("storage.drawer.metrics.copies"),
          value: fmtNum(bpSummary.bpc),
          tone: "default",
        },
        {
          label: t("storage.drawer.metrics.neverUsed"),
          value: fmtNum(bpSummary.unused),
          tone: bpSummary.unused > 0 ? "warn" : "good",
          sub:
            bpSummary.unused > 0
              ? t("storage.drawer.metrics.unusedPriority")
              : t("storage.drawer.metrics.allUsed"),
        },
      ];
    }
    return [
      {
        label: t("storage.drawer.metrics.inventoryItems"),
        value: fmtNum(itemTotals.item_count),
        sub: currentHangarLabel,
      },
      {
        label: t("storage.drawer.metrics.sellValue"),
        value: `${fmtIsk(itemTotals.sell_total_value, 1)}`,
        tone: "cyan",
      },
      {
        label: t("storage.drawer.metrics.bookCost"),
        value: `${fmtIsk(itemTotals.book_total_cost, 1)}`,
      },
      {
        label: t("storage.drawer.metrics.plannedShortages"),
        value: fmtNum(shortageItems.length),
        tone: shortageItems.length > 0 ? "bad" : "good",
      },
      {
        label: t("storage.drawer.metrics.unreliablePrices"),
        value: fmtNum(itemTotals.unreliable_count),
        tone: itemTotals.unreliable_count > 0 ? "warn" : "good",
        sub:
          itemTotals.unreliable_count > 0
            ? t("storage.drawer.metrics.excluded", {
                value: fmtIsk(itemTotals.unreliable_value, 0),
              })
            : t("storage.drawer.metrics.valuationNormal"),
      },
      {
        label: t("storage.drawer.metrics.estimatedPl"),
        value: fmtIsk(itemTotals.sell_total_value - itemTotals.book_total_cost, 1),
        tone:
          itemTotals.sell_total_value - itemTotals.book_total_cost >= 0 ? "good" : "bad",
      },
    ];
  }, [
    activeTab,
    bpSummary,
    filteredBlueprints.length,
    itemTotals,
    currentHangarLabel,
    shortageItems.length,
    t,
  ]);

  const drawerSummary = useMemo(() => {
    if (activeTab === "blueprints") {
      return t("storage.drawer.summaryBlueprints", {
        total: bpSummary.total,
        bpo: bpSummary.bpo,
        bpc: bpSummary.bpc,
        unused: bpSummary.unused,
      });
    }
    const base = t("storage.drawer.summaryItems", {
      items: itemTotals.item_count,
      sellValue: fmtIsk(itemTotals.sell_total_value, 1),
      bookCost: fmtIsk(itemTotals.book_total_cost, 1),
      shortage: shortageItems.length,
    });
    if (itemTotals.unreliable_count > 0) {
      return t("storage.drawer.summaryUnreliable", {
        base,
        count: itemTotals.unreliable_count,
      });
    }
    return base;
  }, [activeTab, bpSummary, itemTotals, shortageItems.length, t]);

  const otherHangarsForPick = useMemo(
    () => hangars.filter((h) => h.id !== hangarId),
    [hangars, hangarId]
  );

  return {
    activeTab,
    setActiveTab,
    hangars,
    hangarId,
    setHangarId,
    hangarsLoaded,
    items,
    itemTotals,
    itemsLoading,
    blueprints,
    bpSummary,
    categories,
    priceSettings,
    bpsLoading,
    bpTypeFilter,
    setBpTypeFilter,
    bpTechFilter,
    setBpTechFilter,
    bpMarketGroupId,
    setBpMarketGroupId,
    bpOnlyUnused,
    setBpOnlyUnused,
    bpOnlyProfitable,
    setBpOnlyProfitable,
    bpOnlyReady,
    setBpOnlyReady,
    bpSearchInput,
    setBpSearchInput,
    loadHangars,
    loadItems,
    loadBlueprints,
    handlePriceSettingsChange,
    currentHangarLabel,
    filteredBlueprints,
    shortageItems,
    otherHangarsForPick,
    drawerMetrics,
    drawerSummary,
  };
}
