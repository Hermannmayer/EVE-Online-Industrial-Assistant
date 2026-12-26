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
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../../lib/api";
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

export function useStorageData(): StorageData {
  const pushToast = useShellStore((s) => s.pushToast);

  const inventoryTick = useShellStore(
    (s) =>
      (s.eventVersion.inventory_changed || 0) +
      (s.eventVersion.inventory || 0) +
      (s.eventVersion.prices_updated || 0)
  );
  const industryTick = useShellStore(
    (s) => (s.eventVersion.plans_changed || 0) + (s.eventVersion.industry || 0)
  );
  const hangarTick = useShellStore((s) => s.eventVersion.hangar_config_changed || 0);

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
  const [bpSearchInput, setBpSearchInput] = useState("");
  const [bpSearchQuery, setBpSearchQuery] = useState("");

  useEffect(() => {
    const timer = window.setTimeout(() => setBpSearchQuery(bpSearchInput.trim()), 200);
    return () => window.clearTimeout(timer);
  }, [bpSearchInput]);

  const loadHangars = useCallback(async () => {
    try {
      const res = await apiGet<{ items?: HangarOption[] }>("/api/inventory/hangars");
      const list = Array.isArray(res.items) ? res.items : [];
      setHangars(list);
      setHangarId((prev) => {
        if (prev !== null && list.some((h) => h.id === prev)) return prev;
        return list[0]?.id ?? null;
      });
    } catch (err) {
      pushToast("加载机库列表失败", String(err), "error");
    } finally {
      setHangarsLoaded(true);
    }
  }, [pushToast]);

  const loadItems = useCallback(
    async (activeHangar: number | null = hangarId) => {
      if (activeHangar === null) {
        setItems([]);
        setItemTotals({
          item_count: 0,
          sell_total_value: 0,
          unreliable_count: 0,
          unreliable_value: 0,
          book_total_cost: 0,
        });
        return;
      }
      setItemsLoading(true);
      try {
        const res = await apiGet<{
          items?: InventoryItemRow[];
          item_count?: number;
          sell_total_value?: number;
          unreliable_count?: number;
          unreliable_value?: number;
          book_total_cost?: number;
        }>(`/api/inventory/items?hangar_id=${activeHangar}`);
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
        pushToast("加载机库物品失败", String(err), "error");
      } finally {
        setItemsLoading(false);
      }
    },
    [hangarId, pushToast]
  );

  const loadBlueprints = useCallback(
    async (activeHangar: number | null = hangarId) => {
      if (activeHangar === null) {
        setBlueprints([]);
        setBpSummary({ total: 0, bpo: 0, bpc: 0, unused: 0 });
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
        const res = await apiGet<{
          items?: BlueprintRow[];
          summary?: BlueprintSummary;
          categories?: MarketCategory[];
          price_settings?: Partial<PriceSettings>;
        }>(`/api/inventory/blueprints${qs ? `?${qs}` : ""}`);
        setBlueprints(Array.isArray(res.items) ? res.items : []);
        if (res.summary) setBpSummary(res.summary);
        if (Array.isArray(res.categories)) setCategories(res.categories);
        if (res.price_settings) setPriceSettings(normalizePriceSettings(res.price_settings));
      } catch (err) {
        pushToast("加载蓝图库失败", String(err), "error");
      } finally {
        setBpsLoading(false);
      }
    },
    [hangarId, bpTypeFilter, bpTechFilter, bpMarketGroupId, bpSearchQuery, pushToast]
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
    void loadHangars();
  }, [hangarTick, loadHangars]);

  useEffect(() => {
    if (prevInvTick.current === inventoryTick) return;
    prevInvTick.current = inventoryTick;
    void loadItems(hangarId);
    void loadBlueprints(hangarId);
  }, [inventoryTick, hangarId, loadItems, loadBlueprints]);

  useEffect(() => {
    if (prevIndTick.current === industryTick) return;
    prevIndTick.current = industryTick;
    void loadItems(hangarId);
    void loadBlueprints(hangarId);
  }, [industryTick, hangarId, loadItems, loadBlueprints]);

  const currentHangar = useMemo(
    () => (hangarId !== null ? hangars.find((h) => h.id === hangarId) ?? null : null),
    [hangars, hangarId]
  );

  const currentHangarLabel = currentHangar ? getHangarDisplayLabel(currentHangar) : "未配置机库";

  const filteredBlueprints = useMemo(() => {
    return blueprints.filter((bp) => {
      if (bpOnlyUnused && bp.occupied) return false;
      if (bpTechFilter === "faction") {
        const tl = String(bp.tech_level || "");
        if (bp.tech_level_num < 4 && !tl.includes("势力") && !tl.toLowerCase().includes("faction")) {
          return false;
        }
      }
      return true;
    });
  }, [blueprints, bpOnlyUnused, bpTechFilter]);

  const shortageItems = useMemo(
    () => items.filter((r) => Number(r.shortage || 0) > 0),
    [items]
  );

  const handlePriceSettingsChange = useCallback(
    async (patch: Partial<PriceSettings>) => {
      const next = normalizePriceSettings({ ...priceSettings, ...patch });
      setPriceSettings(next);
      try {
        await apiSend("PATCH", "/api/system/settings", { price_settings: next });
        await loadBlueprints(hangarId);
      } catch (err) {
        pushToast("更新价格源设置失败", String(err), "error");
        setPriceSettings(priceSettings);
      }
    },
    [priceSettings, hangarId, loadBlueprints, pushToast]
  );

  const drawerMetrics = useMemo<FAiDrawerMetric[]>(() => {
    if (activeTab === "blueprints") {
      return [
        { label: "蓝图总数", value: fmtNum(bpSummary.total), sub: `当前筛出 ${filteredBlueprints.length}` },
        { label: "原图 (BPO)", value: fmtNum(bpSummary.bpo), tone: "cyan" },
        { label: "拷贝 (BPC)", value: fmtNum(bpSummary.bpc), tone: "default" },
        {
          label: "从未使用",
          value: fmtNum(bpSummary.unused),
          tone: bpSummary.unused > 0 ? "warn" : "good",
          sub: bpSummary.unused > 0 ? "可优先排产或出售" : "全部已使用",
        },
      ];
    }
    return [
      { label: "库存项数", value: fmtNum(itemTotals.item_count), sub: currentHangarLabel },
      { label: "售卖总估值", value: `${fmtIsk(itemTotals.sell_total_value, 1)}`, tone: "cyan" },
      { label: "账面总成本", value: `${fmtIsk(itemTotals.book_total_cost, 1)}` },
      {
        label: "规划缺口项",
        value: fmtNum(shortageItems.length),
        tone: shortageItems.length > 0 ? "bad" : "good",
      },
      {
        label: "不可信市价项",
        value: fmtNum(itemTotals.unreliable_count),
        tone: itemTotals.unreliable_count > 0 ? "warn" : "good",
        sub:
          itemTotals.unreliable_count > 0
            ? `${fmtIsk(itemTotals.unreliable_value, 0)} 未计入`
            : "估值口径正常",
      },
      {
        label: "账面盈亏估测",
        value: fmtIsk(itemTotals.sell_total_value - itemTotals.book_total_cost, 1),
        tone:
          itemTotals.sell_total_value - itemTotals.book_total_cost >= 0 ? "good" : "bad",
      },
    ];
  }, [activeTab, bpSummary, filteredBlueprints.length, itemTotals, currentHangarLabel, shortageItems.length]);

  const drawerSummary = useMemo(() => {
    if (activeTab === "blueprints") {
      return `蓝图 ${bpSummary.total} 张 · 原图 ${bpSummary.bpo} · 拷贝 ${bpSummary.bpc} · 从未使用 ${bpSummary.unused}`;
    }
    const base = `项数 ${itemTotals.item_count} · 卖单估值 ${fmtIsk(itemTotals.sell_total_value, 1)} · 账面成本 ${fmtIsk(
      itemTotals.book_total_cost,
      1
    )} · 缺口 ${shortageItems.length} 项`;
    if (itemTotals.unreliable_count > 0) {
      return `${base} · ⚠ ${itemTotals.unreliable_count} 项市价不可信`;
    }
    return base;
  }, [activeTab, bpSummary, itemTotals, shortageItems.length]);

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
