/** 管理全物品浏览器的区域状态、数据加载、市场树展开与窗口置顶。 */

import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../../../lib/api";
import { fetchCached, STALE_TIME } from "../../../lib/queryClient";
import { copyToClipboard, getToolOnTop, setToolOnTop, subscribeDesktopReady } from "../../../lib/desktop";
import { useShellStore } from "../../../stores/useShellStore";
import { filterVisibleTreeNodes } from "../format";
import type { AllItemRow, AllItemsBrowserProps, CategoryOption, MarketTreeNode } from "../types";

export function useAllItemsBrowser({
  standalone = false,
  region: regionProp,
  onRegionChange,
  onSelectItem,
  onStatusChange,
}: AllItemsBrowserProps) {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const [innerRegion, setInnerRegion] = useState(regionProp || "Jita");
  const region = regionProp ?? innerRegion;
  const setRegion = (r: string) => {
    setInnerRegion(r);
    onRegionChange?.(r);
  };

  const [onTop, setOnTop] = useState(false);

  useEffect(() => {
    if (!standalone) return;
    let active = true;
    const syncOnTop = () => {
      void getToolOnTop("all-items").then((val) => {
        if (active && typeof val === "boolean") setOnTop(val);
      });
    };
    syncOnTop();
    const unsub = subscribeDesktopReady(syncOnTop);
    return () => {
      active = false;
      unsub();
    };
  }, [standalone]);

  const [treeNodes, setTreeNodes] = useState<MarketTreeNode[]>([]);
  const [treeExpanded, setTreeExpanded] = useState<Set<number>>(new Set());
  const [selectedGroupId, setSelectedGroupId] = useState<number | null>(null);
  const [prodCategories, setProdCategories] = useState<CategoryOption[]>([]);
  const [selectedCategory, setSelectedCategory] = useState("all");
  const [allSearch, setAllSearch] = useState("");
  const [allSearchDebounced, setAllSearchDebounced] = useState("");
  const [allItems, setAllItems] = useState<AllItemRow[]>([]);
  const [busy, setBusy] = useState(false);

  const visibleTree = useMemo(() => filterVisibleTreeNodes(treeNodes, treeExpanded), [treeNodes, treeExpanded]);

  useEffect(() => {
    let cancelled = false;
    void fetchCached(
      ["query", "market-tree", "all"],
      () =>
        apiGet<{ nodes: MarketTreeNode[]; categories: CategoryOption[] }>(
          "/api/query/market-tree?manufacturable_only=false"
        ),
      STALE_TIME.CATALOG
    )
      .then((res) => {
        if (cancelled) return;
        setTreeNodes(res.nodes || []);
        setProdCategories(res.categories || []);
      })
      .catch((err) => {
        if (!cancelled) console.warn("Failed to load market tree:", err);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => setAllSearchDebounced(allSearch), 200);
    return () => window.clearTimeout(timer);
  }, [allSearch]);

  useEffect(() => {
    let cancelled = false;
    const qs = new URLSearchParams({
      q: allSearchDebounced,
      category: selectedCategory,
      region,
      limit: "500",
    });
    if (selectedGroupId !== null) qs.set("group_id", String(selectedGroupId));
    setBusy(true);
    void fetchCached(
      ["query", "all-items", qs.toString()],
      () =>
        apiGet<{ items: AllItemRow[]; production_categories?: CategoryOption[] }>(
          `/api/query/all-items?${qs.toString()}`
        ),
      STALE_TIME.MARKET
    )
      .then((res) => {
        if (cancelled) return;
        const list = res.items || [];
        setAllItems(list);
        if (Array.isArray(res.production_categories) && res.production_categories.length > 0) {
          setProdCategories(res.production_categories);
        }
        onStatusChange?.(t("query.allItems.status", { count: list.length, region }));
      })
      .catch((err) => {
        if (!cancelled) console.warn("Failed to load all-items:", err);
      })
      .finally(() => {
        if (!cancelled) setBusy(false);
      });
    return () => {
      cancelled = true;
    };
  }, [allSearchDebounced, selectedCategory, selectedGroupId, region, onStatusChange, t]);

  const toggleTop = async () => {
    const next = !onTop;
    setOnTop(next);
    const ok = await setToolOnTop("all-items", next);
    if (!ok) pushToast(t("query.toasts.pinTitle"), t("query.toasts.pinUnsupported"), "info");
  };

  const handleRowClick = (row: AllItemRow) => {
    if (onSelectItem) {
      onSelectItem({ type_id: row.type_id, zh_name: row.zh_name, en_name: row.en_name });
    } else {
      const name = row.zh_name || row.en_name || `#${row.type_id}`;
      void copyToClipboard(name);
      pushToast(t("query.toasts.itemNameCopied"), name, "success");
    }
  };

  return {
    region,
    setRegion,
    onTop,
    toggleTop,
    treeExpanded,
    setTreeExpanded,
    selectedGroupId,
    setSelectedGroupId,
    prodCategories,
    selectedCategory,
    setSelectedCategory,
    allSearch,
    setAllSearch,
    allItems,
    busy,
    visibleTree,
    handleRowClick,
  };
}
