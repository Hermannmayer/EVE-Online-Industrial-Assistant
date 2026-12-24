/**
 * 物品查询页 QueryPage：对照 ui_qml/qml/pages/QueryPage.qml 及 query/*.qml、AllItemsDialog.qml 1:1 复刻，
 * 完整覆盖 Dashboard（产线槽位/5线资产图/排名挂单）、Detail 四象限（5枢纽/10档实时挂单/精炼/BOM）与 AllItems（市场树+7大分类+7列表）。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend } from "../../lib/api";
import { copyToClipboard, getToolOnTop, isDesktopEnv, openToolWindow, readFromClipboard, setToolOnTop, subscribeDesktopReady } from "../../lib/desktop";
import { TRADE_HUBS } from "../../theme/tokens";
import { RhineBadge, RhineButton, RhineCard, RhineSearchField, RhineSplitView, WindowPinButton } from "../../components/ui/RhineControls";
import { ItemIcon } from "../../components/ui/RhineIcon";
import { RhineDataTable } from "../../components/table/RhineDataTable";
import { RhineEChart } from "../../components/chart/RhineEChart";
import { useShellStore } from "../../stores/useShellStore";
import { CompareItemsDialog } from "../../components/dialogs/AdvancedDialogs";
import { MarketAdviceDialog } from "../../components/dialogs/ExtendedDialogs";
import { ItemSearchDialog, OrderChangeDialog } from "../../components/dialogs/QueryDialogs";

interface SuggestItem {
  type_id: number;
  zh_name: string;
  en_name: string;
  name?: string;
  text?: string;
  query?: string;
  volume?: number;
  icon_url?: string;
}

interface HubPriceRow {
  region_id: number;
  region_name: string;
  hub: string;
  empire: string;
  empire_token: string;
  sell_price: number;
  buy_price: number;
  avg_price: number;
  buy_volume: number;
  sell_volume: number;
  fetch_time: string;
  buy_pos: number;
  sell_pos: number;
  best_buy: boolean;
  best_sell: boolean;
}

interface HistoryRow {
  date: string;
  average: number;
  highest: number;
  lowest: number;
  volume: number;
}

interface ItemDetailResp {
  item: {
    type_id: number;
    zh_name?: string;
    en_name?: string;
    volume?: number;
    zh_group_name?: string;
    zh_category_name?: string;
    icon_url?: string;
  };
  region: string;
  hub_prices: HubPriceRow[];
  hub_summary?: string;
  history: HistoryRow[];
  price_snapshot: Record<string, number | null>;
}

interface LiveOrderRow {
  rank: number;
  order_id: number;
  price: number;
  volume_remain: number;
  volume_total: number;
  location_id: number;
  location_name: string;
  issued: string;
  duration: number;
}

interface LiveOrdersResp {
  ok: boolean;
  type_id: number;
  region: string;
  source: string;
  cached: boolean;
  status: string;
  error: string;
  fetched_at: string;
  best_buy: number;
  best_sell: number;
  buy_orders: LiveOrderRow[];
  sell_orders: LiveOrderRow[];
}

interface RefineOutputRow {
  type_id: number;
  name: string;
  qty: number;
  price: number;
  total: number;
  icon_url?: string;
}

interface RefineResp {
  type_id: number;
  region: string;
  char_name: string;
  char_names: string[];
  qty: number;
  facility: boolean;
  refinable: boolean;
  yield_rate: number;
  yield_pct: number;
  input_value: number;
  total_output_value: number;
  total_profit: number;
  margin_pct: number;
  ore_is_ore: boolean;
  ore_skill_name: string;
  ore_skill_level: number;
  ore_note: string;
  outputs: RefineOutputRow[];
  summary: string;
}

interface FlatMaterialRow {
  type_id: number;
  name: string;
  total_qty: number;
  buy_price: number;
  sell_price: number;
  buy_total: number;
  sell_total: number;
  icon_url?: string;
}

interface MaterialsResp {
  type_id: number;
  region: string;
  qty: number;
  bp_me: number;
  has_recipe: boolean;
  materials: FlatMaterialRow[];
  sell_total: number;
  buy_total: number;
  summary: string;
}

interface LineSlot {
  index: number;
  state: "ready" | "active" | "free" | "overflow" | "unusable";
}

interface OccupancyLine {
  key: string;
  line: string;
  label: string;
  color_token: string;
  active: number;
  max: number;
  cap: number;
  readyN: number;
  readyText: string;
  freeN: number;
  detailText: string;
  slots: LineSlot[];
}

interface OccupancyCharBlock {
  name: string;
  statusText: string;
  statusToken: string;
  slotTotal: number;
  lines: OccupancyLine[];
}

interface AssetSummaryRow {
  key: string;
  label: string;
  color_token: string;
  latest: number | null;
  value_text: string;
  base: number | null;
  delta: number | null;
  delta_pct: number | null;
  delta_text: string;
  delta_pos: boolean;
}

interface AssetSeriesMeta {
  key: string;
  label: string;
  color_token: string;
}

interface OpenOrderRow {
  order_id: number;
  type_id: number;
  name: string;
  is_buy: boolean;
  price: number;
  volume_remain: number;
  volume_total: number;
  location_name: string;
  char_name: string;
  icon_url?: string;
  position_status: "first" | "tied_first" | "not_first" | "unknown";
  position_text: string;
  position_detail: string;
  position_token: string;
  market_best_price: number | null;
  market_time: string;
  is_not_first: boolean;
}

interface DashboardResp {
  range_key: string;
  include_corp_wallet: boolean;
  corp_wallet_setting: boolean;
  wallet_balance: number;
  parquet_ready: boolean;
  asset_history: Record<string, unknown>[];
  asset_baseline_date: string;
  asset_series_meta: AssetSeriesMeta[];
  asset_summary: AssetSummaryRow[];
  occupancy: {
    summary: string;
    slot_total: number;
    rows: OccupancyCharBlock[];
    by_char: OccupancyCharBlock[];
  };
  buy_orders: OpenOrderRow[];
  sell_orders: OpenOrderRow[];
  open_order_summary: {
    total_count: number;
    buy_count: number;
    sell_count: number;
    total_value: number;
    last_import_at: string;
    esi_orders_synced_at: string;
    text: string;
  };
}

interface MarketTreeNode {
  id: number;
  name: string;
  depth: number;
  parent: number | null;
  hasChildren: boolean;
}

interface CategoryOption {
  key: string;
  label: string;
}

interface AllItemRow {
  type_id: number;
  icon_url: string;
  market_group_id: number | null;
  zh_name: string;
  en_name: string;
  buy_price: number;
  sell_price: number;
  avg_price: number;
  buy_volume: number;
  sell_volume: number;
  volume: number;
  group_name: string;
  category: string;
  category_name: string;
}

const HISTORY_STORAGE_KEY = "eve_query_search_history_v2";
const PENDING_QUERY_KEY = "eve_pending_query_item";

function fmtExact(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  return Number(value).toLocaleString("zh-CN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function fmtInt(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  return Math.round(Number(value)).toLocaleString("zh-CN");
}

function tokenToCssColor(token: string | undefined): string {
  switch (token) {
    case "ACCENT_RED":
      return "var(--accent-red)";
    case "ACCENT_GREEN":
      return "var(--accent-green)";
    case "ACCENT_YELLOW":
      return "var(--accent-yellow)";
    case "ACCENT_ORANGE":
      return "var(--accent-orange)";
    case "ACCENT_CYAN":
      return "var(--accent-cyan)";
    case "ACCENT_PURPLE":
      return "var(--accent-purple)";
    case "PRIMARY":
      return "var(--primary)";
    case "TEXT_SECONDARY":
      return "var(--text-secondary)";
    default:
      return "var(--text-primary)";
  }
}

function tokenToHex(token: string | undefined): string {
  switch (token) {
    case "ACCENT_RED":
      return "#ff4d5a";
    case "ACCENT_GREEN":
      return "#34d399";
    case "ACCENT_YELLOW":
      return "#f5b82e";
    case "ACCENT_ORANGE":
      return "#fb923c";
    case "ACCENT_CYAN":
      return "#22d3ee";
    case "ACCENT_PURPLE":
      return "#a78bfa";
    case "PRIMARY":
      return "#ff6b2b";
    default:
      return "#cbd5e1";
  }
}

function formatAxisMoney(val: number): string {
  const abs = Math.abs(val);
  if (abs >= 1e9) return `${(val / 1e9).toFixed(1)}B`;
  if (abs >= 1e6) return `${(val / 1e6).toFixed(1)}M`;
  if (abs >= 1e3) return `${(val / 1e3).toFixed(0)}K`;
  return String(Math.round(val));
}

function filterVisibleTreeNodes(nodes: MarketTreeNode[], expanded: Set<number>): (MarketTreeNode & { expanded: boolean })[] {
  const out: (MarketTreeNode & { expanded: boolean })[] = [];
  let collapsedAt: number | null = null;
  for (const node of nodes) {
    if (collapsedAt !== null && node.depth > collapsedAt) continue;
    collapsedAt = null;
    const isExpanded = expanded.has(node.id);
    out.push({ ...node, expanded: isExpanded });
    if (node.hasChildren && !isExpanded) collapsedAt = node.depth;
  }
  return out;
}

function formatWalletDisplay(raw: number | string | null | undefined): string {
  if (raw === null || raw === undefined) return "";
  const cleaned = typeof raw === "string" ? raw.replace(/,/g, "").trim() : String(raw);
  if (!cleaned) return "";
  const n = Number(cleaned);
  if (!Number.isFinite(n)) return typeof raw === "string" ? raw : "";
  return n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

interface AllItemsBrowserProps {
  standalone?: boolean;
  region?: string;
  onRegionChange?: (region: string) => void;
  onSelectItem?: (item: SuggestItem) => void;
  onStatusChange?: (text: string) => void;
}

export const AllItemsBrowser: React.FC<AllItemsBrowserProps> = ({
  standalone = false,
  region: regionProp,
  onRegionChange,
  onSelectItem,
  onStatusChange,
}) => {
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
    void apiGet<{ nodes: MarketTreeNode[]; categories: CategoryOption[] }>("/api/query/market-tree?manufacturable_only=false")
      .then((res) => {
        setTreeNodes(res.nodes || []);
        setProdCategories(res.categories || []);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    const t = window.setTimeout(() => setAllSearchDebounced(allSearch), 200);
    return () => window.clearTimeout(t);
  }, [allSearch]);

  useEffect(() => {
    const qs = new URLSearchParams({
      q: allSearchDebounced,
      category: selectedCategory,
      region,
      limit: "500",
    });
    if (selectedGroupId !== null) qs.set("group_id", String(selectedGroupId));
    setBusy(true);
    void apiGet<{ items: AllItemRow[]; production_categories?: CategoryOption[] }>(`/api/query/all-items?${qs.toString()}`)
      .then((res) => {
        const list = res.items || [];
        setAllItems(list);
        if (Array.isArray(res.production_categories) && res.production_categories.length > 0) {
          setProdCategories(res.production_categories);
        }
        onStatusChange?.(`共 ${list.length} 条物品 · ${region}`);
      })
      .catch(() => {})
      .finally(() => setBusy(false));
  }, [allSearchDebounced, selectedCategory, selectedGroupId, region, onStatusChange]);

  const toggleTop = async () => {
    const next = !onTop;
    setOnTop(next);
    const ok = await setToolOnTop("all-items", next);
    if (!ok) pushToast("置顶切换", "当前浏览器模式不支持 OS 级置顶", "info");
  };

  const allCols = useMemo<ColumnDef<AllItemRow, unknown>[]>(
    () => [
      {
        id: "icon",
        header: "图标",
        size: 38,
        enableSorting: false,
        meta: { align: "center" },
        cell: (c) => {
          const r = c.row.original;
          return <ItemIcon typeId={r.type_id} url={r.icon_url} size={20} className="mx-auto" />;
        },
      },
      {
        id: "zh_name",
        header: "中文名",
        accessorKey: "zh_name",
        size: 170,
        meta: { stretch: true, tooltip: (r) => r.zh_name || r.en_name },
        cell: (c) => <span className="truncate block">{c.row.original.zh_name || c.row.original.en_name}</span>,
      },
      {
        id: "en_name",
        header: "English",
        accessorKey: "en_name",
        size: 180,
        meta: { tooltip: (r) => r.en_name },
      },
      {
        id: "buy_price",
        header: "买价",
        accessorKey: "buy_price",
        size: 105,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const v = Number(c.getValue() || 0);
          return <span className="tabular-nums text-[var(--accent-green)]">{v > 0 ? fmtExact(v) : "—"}</span>;
        },
      },
      {
        id: "sell_price",
        header: "卖价",
        accessorKey: "sell_price",
        size: 105,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const v = Number(c.getValue() || 0);
          return <span className="tabular-nums text-[var(--accent-red)]">{v > 0 ? fmtExact(v) : "—"}</span>;
        },
      },
      {
        id: "avg_price",
        header: "均价",
        accessorKey: "avg_price",
        size: 98,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const v = Number(c.getValue() || 0);
          return <span className="tabular-nums">{v > 0 ? fmtExact(v) : "—"}</span>;
        },
      },
      {
        id: "volume",
        header: "体积",
        accessorKey: "volume",
        size: 80,
        meta: { align: "right", numeric: true },
        cell: (c) => <span className="tabular-nums">{fmtExact(c.getValue() as number)}</span>,
      },
    ],
    []
  );

  return (
    <div className={`flex flex-col h-full gap-1.5 min-h-0 ${standalone ? "p-2.5 bg-[var(--bg-dark)] text-[var(--text-primary)]" : ""}`}>
      {standalone && (
        <div className="flex items-center justify-between gap-2 pb-1.5 border-b border-[var(--border)] shrink-0">
          <div className="flex items-center gap-2">
            <img src="/assets/app.png" alt="" className="w-4 h-4 object-contain shrink-0" draggable={false} />
            <h1 className="text-[14px] font-semibold">全物品浏览器</h1>
            {onTop && (
              <span className="px-1 rounded-[2px] font-mono font-bold text-[10px] bg-[var(--primary)]/20 text-[var(--primary)] border border-[var(--primary)]/50">
                PIN
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            <label className="inline-flex items-center gap-1.5 text-[12px] text-[var(--text-secondary)]">
              <span>区域:</span>
              <select
                value={region}
                onChange={(e) => setRegion(e.target.value)}
                className="w-[100px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[12px]"
              >
                {TRADE_HUBS.map((h) => (
                  <option key={h.name} value={h.name}>
                    {h.name}
                  </option>
                ))}
              </select>
            </label>
            <WindowPinButton pinned={onTop} onToggle={() => void toggleTop()} />
          </div>
        </div>
      )}

      <div className="flex items-center gap-2 shrink-0 flex-wrap">
        <span className="text-[11px] text-[var(--text-secondary)]">搜索:</span>
        <RhineSearchField
          value={allSearch}
          onChange={setAllSearch}
          placeholder="名称/ID..."
          className="w-64"
        />
        <span className="text-[11px] text-[var(--text-secondary)] ml-1">类别:</span>
        <select
          value={selectedCategory}
          onChange={(e) => setSelectedCategory(e.target.value)}
          className="w-[190px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
        >
          {prodCategories.length === 0 ? (
            <option value="all">全部</option>
          ) : (
            prodCategories.map((c) => (
              <option key={c.key} value={c.key}>
                {c.label}
              </option>
            ))
          )}
        </select>
        {selectedGroupId !== null && (
          <RhineButton size="compact" onClick={() => setSelectedGroupId(null)}>
            清除节点筛选
          </RhineButton>
        )}
        <div className="flex-1" />
        <span className="text-[11px] text-[var(--text-secondary)] tabular-nums">
          {busy ? "加载中..." : `共 ${allItems.length} 条`}
        </span>
      </div>

      <div className="flex-1 min-h-0 flex gap-1">
        <div className="w-[180px] min-w-[130px] max-w-[260px] shrink-0 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] overflow-auto">
          <button
            type="button"
            onClick={() => setSelectedGroupId(null)}
            className={`w-full text-left px-2 py-1 text-[11px] cursor-pointer hover:bg-[var(--bg-hover)] ${
              selectedGroupId === null ? "bg-[var(--primary)]/15 text-[var(--primary)] font-medium" : "text-[var(--text-primary)]"
            }`}
          >
            全部市场分类
          </button>
          {visibleTree.map((node) => {
            const active = selectedGroupId === node.id;
            return (
              <div
                key={node.id}
                className={`flex items-center text-[11px] h-[22px] pr-1.5 cursor-pointer hover:bg-[var(--bg-hover)] ${
                  active ? "bg-[var(--primary)]/15 text-[var(--primary)] font-medium" : "text-[var(--text-primary)]"
                }`}
              >
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    if (!node.hasChildren) return;
                    setTreeExpanded((prev) => {
                      const next = new Set(prev);
                      if (next.has(node.id)) next.delete(node.id);
                      else next.add(node.id);
                      return next;
                    });
                  }}
                  className="w-4 h-full flex items-center justify-center text-[var(--text-secondary)] shrink-0 cursor-pointer"
                >
                  {node.hasChildren ? (node.expanded ? "▾" : "▸") : ""}
                </button>
                <button
                  type="button"
                  onClick={() => setSelectedGroupId(node.id)}
                  style={{ paddingLeft: `${node.depth * 10}px` }}
                  className="flex-1 min-w-0 text-left truncate cursor-pointer"
                  title={node.name}
                >
                  {node.name}
                </button>
              </div>
            );
          })}
        </div>

        <RhineCard className="flex-1 min-w-0 min-h-0" rhineFrame>
          <RhineDataTable
            data={allItems}
            columns={allCols}
            persistKey="query_all_items_v2"
            rowHeight={28}
            getRowId={(r) => String(r.type_id)}
            emptyText="没有数据"
            onRowClick={(row) => {
              if (onSelectItem) {
                onSelectItem({ type_id: row.type_id, zh_name: row.zh_name, en_name: row.en_name });
              } else {
                const name = row.zh_name || row.en_name || `#${row.type_id}`;
                void copyToClipboard(name);
                pushToast("已复制物品名称", name, "success");
              }
            }}
          />
        </RhineCard>
      </div>
    </div>
  );
};

export const QueryPage: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);
  const askAi = useShellStore((s) => s.askAi);
  const activeNav = useShellStore((s) => s.activeNav);
  const activeJobs = useShellStore((s) => s.activeJobs);
  const isSyncBusy = Object.values(activeJobs).some((j) => j.status === "running" && j.kind === "data_sync");
  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const suppressSuggestValueRef = useRef<string | null>(null);

  const queryEventTick = useShellStore(
    (s) =>
      (s.eventVersion.prices_updated || 0) +
      (s.eventVersion.plans_changed || 0) +
      (s.eventVersion.inventory_changed || 0) +
      (s.eventVersion.hangar_config_changed || 0) +
      (s.eventVersion.char_config_changed || 0) +
      (s.eventVersion.query_orders_updated || 0)
  );
  const pricesTick = useShellStore((s) => s.eventVersion.prices_updated || 0);
  const prevQueryTick = useRef(queryEventTick);
  const prevPricesTick = useRef(pricesTick);

  const [queryText, setQueryText] = useState("");
  const [region, setRegion] = useState("Jita");
  const [suggestions, setSuggestions] = useState<SuggestItem[]>([]);
  const [showHistoryDropdown, setShowHistoryDropdown] = useState(false);
  const [searchHistory, setSearchHistory] = useState<SuggestItem[]>(() => {
    try {
      const raw = localStorage.getItem(HISTORY_STORAGE_KEY);
      return raw ? (JSON.parse(raw) as SuggestItem[]) : [];
    } catch {
      return [];
    }
  });

  const [showAllItems, setShowAllItems] = useState(false);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [statusText, setStatusText] = useState("");

  const [compareOpen, setCompareOpen] = useState(false);
  const [adviceOpen, setAdviceOpen] = useState(false);
  const [searchDialogOpen, setSearchDialogOpen] = useState(false);
  const [orderChangeOpen, setOrderChangeOpen] = useState(false);

  const [rangeKey, setRangeKey] = useState<"7d" | "month" | "year" | "all">("month");
  const [dashboard, setDashboard] = useState<DashboardResp | null>(null);
  const [hiddenSeries, setHiddenSeries] = useState<Record<string, boolean>>({});
  const [walletInput, setWalletInput] = useState("");
  const [orderStatusMsg, setOrderStatusMsg] = useState("");
  const [esiSyncBusy, setEsiSyncBusy] = useState(false);

  const [detail, setDetail] = useState<ItemDetailResp | null>(null);
  const [showHistoryChart, setShowHistoryChart] = useState(false);
  const [liveOrders, setLiveOrders] = useState<LiveOrdersResp | null>(null);
  const [liveOrdersBusy, setLiveOrdersBusy] = useState(false);

  const [refineChar, setRefineChar] = useState("");
  const [refineQty, setRefineQty] = useState(1);
  const [refineFacility, setRefineFacility] = useState(false);
  const [refineEffInput, setRefineEffInput] = useState("");
  const [refineData, setRefineData] = useState<RefineResp | null>(null);

  const [matQty, setMatQty] = useState(1);
  const [matMe, setMatMe] = useState(0);
  const [matHub, setMatHub] = useState("Jita");
  const [matData, setMatData] = useState<MaterialsResp | null>(null);

  const loadDashboard = useCallback(
    async (rk: string = rangeKey) => {
      try {
        const res = await apiGet<DashboardResp>(`/api/query/dashboard?range_key=${encodeURIComponent(rk)}`);
        setDashboard(res);
        setWalletInput(res.wallet_balance ? formatWalletDisplay(res.wallet_balance) : "");
      } catch (err) {
        setStatusText(`仪表盘加载失败：${String(err)}`);
      }
    },
    [rangeKey]
  );

  const loadItemDetail = useCallback(
    async (tid: number, hub: string) => {
      setBusy(true);
      try {
        const res = await apiGet<ItemDetailResp>(`/api/query/item/${tid}?region=${encodeURIComponent(hub)}`);
        setDetail(res);
        setStatusText(`${res.item.zh_name || res.item.en_name || tid} · ${hub}`);
      } catch (err) {
        pushToast("查询失败", String(err), "error");
        setStatusText(`查询失败：${String(err)}`);
      } finally {
        setBusy(false);
      }
    },
    [pushToast]
  );

  const loadLiveOrders = useCallback(async (tid: number, hub: string, force = false) => {
    setLiveOrdersBusy(true);
    try {
      const res = await apiGet<LiveOrdersResp>(
        `/api/query/item/${tid}/orders?region=${encodeURIComponent(hub)}&force=${force ? "true" : "false"}`
      );
      setLiveOrders(res);
    } catch (err) {
      setLiveOrders({
        ok: false,
        type_id: tid,
        region: hub,
        source: "error",
        cached: false,
        status: `获取订单失败（已降级）：${String(err)}`,
        error: String(err),
        fetched_at: "",
        best_buy: 0,
        best_sell: 0,
        buy_orders: [],
        sell_orders: [],
      });
    } finally {
      setLiveOrdersBusy(false);
    }
  }, []);

  const loadRefine = useCallback(
    async (tid: number, hub: string, charName: string, qty: number, facility: boolean, effText: string) => {
      const qs = new URLSearchParams({
        region: hub,
        char_name: charName,
        qty: String(Math.max(1, qty)),
        facility: facility ? "true" : "false",
      });
      const effNum = Number(effText.trim());
      if (effText.trim() !== "" && Number.isFinite(effNum) && effNum > 0) {
        qs.set("station_eff", String(effNum));
      }
      try {
        const res = await apiGet<RefineResp>(`/api/query/item/${tid}/refine?${qs.toString()}`);
        setRefineData(res);
        if (!charName && res.char_name) setRefineChar(res.char_name);
      } catch {
        setRefineData(null);
      }
    },
    []
  );

  const loadMaterials = useCallback(async (tid: number, hub: string, qty: number, bpMe: number) => {
    const qs = new URLSearchParams({
      region: hub,
      qty: String(Math.max(1, qty)),
      bp_me: String(Math.max(0, Math.min(10, bpMe))),
    });
    try {
      const res = await apiGet<MaterialsResp>(`/api/query/item/${tid}/materials?${qs.toString()}`);
      setMatData(res);
    } catch {
      setMatData(null);
    }
  }, []);

  const selectItem = useCallback(
    (item: SuggestItem) => {
      const display = item.zh_name || item.name || item.en_name || `#${item.type_id}`;
      suppressSuggestValueRef.current = display;
      setSelectedId(item.type_id);
      setShowAllItems(false);
      setQueryText(display);
      setSuggestions([]);
      setShowHistoryDropdown(false);
      searchInputRef.current?.blur();
      setRefineQty(1);
      setMatQty(1);
      setMatMe(0);
      setMatHub(region);
      setSearchHistory((prev) => {
        const next = [item, ...prev.filter((x) => x.type_id !== item.type_id)].slice(0, 12);
        try {
          localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(next));
        } catch {
          // ignore
        }
        return next;
      });
    },
    [region]
  );

  useEffect(() => {
    if (activeNav !== "query") return;
    try {
      const raw = sessionStorage.getItem(PENDING_QUERY_KEY);
      if (!raw) return;
      sessionStorage.removeItem(PENDING_QUERY_KEY);
      const tid = Number(raw);
      if (Number.isFinite(tid) && tid > 0) {
        selectItem({ type_id: tid, zh_name: "", en_name: "" });
      }
    } catch {
      // ignore
    }
  }, [activeNav, selectItem]);

  useEffect(() => {
    if (selectedId || showAllItems) return;
    void loadDashboard(rangeKey);
    const timer = window.setInterval(() => {
      void loadDashboard(rangeKey);
    }, 60000);
    return () => window.clearInterval(timer);
  }, [selectedId, showAllItems, rangeKey, loadDashboard]);

  useEffect(() => {
    if (prevQueryTick.current === queryEventTick) return;
    prevQueryTick.current = queryEventTick;
    if (!selectedId && !showAllItems) {
      void loadDashboard(rangeKey);
    }
  }, [queryEventTick, selectedId, showAllItems, rangeKey, loadDashboard]);

  useEffect(() => {
    if (prevPricesTick.current === pricesTick) return;
    prevPricesTick.current = pricesTick;
    if (!selectedId) return;
    void loadItemDetail(selectedId, region);
    void loadMaterials(selectedId, matHub, matQty, matMe);
    void loadRefine(selectedId, region, refineChar, refineQty, refineFacility, refineEffInput);
  }, [pricesTick, selectedId, region, matHub, matQty, matMe, refineChar, refineQty, refineFacility, refineEffInput, loadItemDetail, loadMaterials, loadRefine]);

  useEffect(() => {
    if (!selectedId) return;
    void loadItemDetail(selectedId, region);
    void loadLiveOrders(selectedId, region, false);
  }, [selectedId, region, loadItemDetail, loadLiveOrders]);

  useEffect(() => {
    if (!selectedId) return;
    void loadRefine(selectedId, region, refineChar, refineQty, refineFacility, refineEffInput);
  }, [selectedId, region, refineChar, refineQty, refineFacility, refineEffInput, loadRefine]);

  useEffect(() => {
    if (!selectedId) return;
    void loadMaterials(selectedId, matHub, matQty, matMe);
  }, [selectedId, matHub, matQty, matMe, loadMaterials]);

  const handleToggleCorpWallet = async (checked: boolean) => {
    try {
      await apiSend("POST", `/api/query/dashboard/corp-wallet?enabled=${checked ? "true" : "false"}`);
      setOrderStatusMsg(checked ? "已开启军团钱包统计（下次同步生效）" : "已关闭军团钱包统计");
      await loadDashboard(rangeKey);
    } catch (err) {
      pushToast("切换失败", String(err), "error");
    }
  };

  const handleRecordWallet = async () => {
    if (!walletInput.trim()) return;
    try {
      const res = await apiSend<{ ok: boolean; error?: string; wallet_text?: string }>(
        "POST",
        "/api/query/orders/wallet-paste",
        { amount_text: walletInput.trim(), apply: true }
      );
      if (!res.ok) {
        pushToast("记录失败", res.error || "金额格式无效", "warning");
        return;
      }
      setOrderStatusMsg(`已记录钱包余额 ${res.wallet_text} ISK`);
      setWalletInput(formatWalletDisplay(res.wallet_text ?? walletInput));
      pushToast("已记录钱包", `${res.wallet_text} ISK`, "success");
      await loadDashboard(rangeKey);
    } catch (err) {
      pushToast("记录失败", String(err), "error");
    }
  };

  const handlePasteWalletJournal = async () => {
    const raw = await readFromClipboard();
    if (!raw.trim()) {
      pushToast("剪贴板为空", "请在游戏「钱包 → 交易记录」Ctrl+A/C 后重试", "warning");
      return;
    }
    try {
      const res = await apiSend<{ ok: boolean; error?: string; wallet_text?: string; latest_time?: string }>(
        "POST",
        "/api/query/orders/wallet-paste",
        { raw_text: raw, apply: true }
      );
      if (!res.ok) {
        pushToast("识别失败", res.error || "未能解析剪贴板交易记录", "warning");
        return;
      }
      setOrderStatusMsg(`剪贴板识别最新余额 ${res.wallet_text} ISK (${res.latest_time || ""})`);
      pushToast("剪贴板余额已更新", `${res.wallet_text} ISK`, "success");
      await loadDashboard(rangeKey);
    } catch (err) {
      pushToast("导入失败", String(err), "error");
    }
  };

  const handleAddToWatchlist = async () => {
    if (!selectedId) return;
    try {
      await apiSend("POST", "/api/pulse/watchlist", {
        type_id: selectedId,
        region,
        note: "来自物品查询页",
      });
      pushToast("已加入关注", `${detail?.item.zh_name || selectedId} (${region})`, "success");
    } catch (err) {
      pushToast("加入关注失败", String(err), "error");
    }
  };

  const assetChartOption = useMemo(() => {
    const rows = dashboard?.asset_history ?? [];
    const dates = rows.map((r) => String(r.date ?? r.snap_date ?? ""));
    const meta = dashboard?.asset_series_meta?.length
      ? dashboard.asset_series_meta
      : [
          { key: "total", label: "总计资产", color_token: "PRIMARY" },
          { key: "orders", label: "挂单金额", color_token: "ACCENT_GREEN" },
          { key: "inventory", label: "库存材料", color_token: "ACCENT_CYAN" },
          { key: "line_value", label: "产线价值", color_token: "ACCENT_PURPLE" },
          { key: "wallet", label: "钱包余额", color_token: "ACCENT_YELLOW" },
        ];
    const activeSeries = meta.filter((m) => !hiddenSeries[m.key]);
    return {
      tooltip: { trigger: "axis" as const },
      grid: { left: 56, right: 14, top: 12, bottom: 24 },
      xAxis: { type: "category" as const, data: dates, boundaryGap: false },
      yAxis: {
        type: "value" as const,
        scale: true,
        axisLabel: { formatter: (v: number) => formatAxisMoney(v) },
      },
      series: activeSeries.map((m, idx) => ({
        name: m.label,
        type: "line" as const,
        data: rows.map((r) => Number(r[m.key] ?? 0)),
        smooth: true,
        showSymbol: rows.length <= 2,
        z: activeSeries.length - idx,
        lineStyle: { width: m.key === "total" ? 2.2 : 1.7, color: tokenToHex(m.color_token) },
        itemStyle: { color: tokenToHex(m.color_token) },
      })),
    };
  }, [dashboard, hiddenSeries]);

  const historyChartOption = useMemo(() => {
    const rows = detail?.history ?? [];
    return {
      tooltip: { trigger: "axis" as const },
      grid: [
        { left: 60, right: 16, top: 16, height: "58%" },
        { left: 60, right: 16, top: "78%", height: "16%" },
      ],
      xAxis: [
        { type: "category" as const, data: rows.map((r) => r.date), gridIndex: 0 },
        { type: "category" as const, data: rows.map((r) => r.date), gridIndex: 1, axisLabel: { show: false } },
      ],
      yAxis: [
        { type: "value" as const, scale: true, gridIndex: 0, axisLabel: { formatter: (v: number) => formatAxisMoney(v) } },
        { type: "value" as const, gridIndex: 1, splitNumber: 2, axisLabel: { show: false } },
      ],
      series: [
        {
          name: "均价",
          type: "line" as const,
          data: rows.map((r) => r.average),
          smooth: true,
          showSymbol: false,
          lineStyle: { color: "#ff6b2b", width: 2 },
          xAxisIndex: 0,
          yAxisIndex: 0,
        },
        {
          name: "成交量",
          type: "bar" as const,
          data: rows.map((r) => r.volume),
          itemStyle: { color: "rgba(34, 211, 238, 0.45)" },
          xAxisIndex: 1,
          yAxisIndex: 1,
        },
      ],
    };
  }, [detail]);

  const openOrderCols = useMemo<ColumnDef<OpenOrderRow, unknown>[]>(
    () => [
      {
        id: "name",
        header: "物品",
        accessorKey: "name",
        size: 110,
        meta: {
          stretch: true,
          tooltip: (r) => `${r.name} · ${r.position_detail}`,
        },
        cell: (c) => {
          const r = c.row.original;
          return (
            <div className={`flex items-center gap-1 min-w-0 ${r.is_not_first ? "text-[var(--accent-red)] font-medium" : ""}`}>
              {r.is_not_first && <span className="inline-block w-1 h-3.5 bg-[var(--accent-red)] shrink-0" />}
              <span className="truncate">{r.name}</span>
            </div>
          );
        },
      },
      {
        id: "position",
        header: "位次",
        accessorKey: "position_text",
        size: 72,
        meta: {
          align: "center",
          tooltip: (r) =>
            r.market_best_price !== null
              ? `${r.position_detail}（市场最优 ${fmtExact(r.market_best_price)}）`
              : r.position_detail,
        },
        cell: (c) => {
          const r = c.row.original;
          return (
            <span
              className={
                r.is_not_first
                  ? "text-[var(--accent-red)] font-semibold"
                  : r.position_status === "unknown"
                  ? "text-[var(--text-secondary)]"
                  : "text-[var(--text-primary)]"
              }
            >
              {r.position_text}
            </span>
          );
        },
      },
      {
        id: "price",
        header: "价格",
        accessorKey: "price",
        size: 96,
        meta: { align: "right", numeric: true },
        cell: (c) => (
          <span className={`tabular-nums ${c.row.original.is_not_first ? "text-[var(--accent-red)]" : ""}`}>
            {fmtExact(c.getValue() as number)}
          </span>
        ),
      },
      {
        id: "vol",
        header: "剩余/总量",
        size: 80,
        meta: { align: "right" },
        cell: (c) => {
          const r = c.row.original;
          return (
            <span className={`tabular-nums ${r.is_not_first ? "text-[var(--accent-red)]" : ""}`}>
              {fmtInt(r.volume_remain)}/{fmtInt(r.volume_total)}
            </span>
          );
        },
      },
      {
        id: "location_name",
        header: "位置",
        accessorKey: "location_name",
        size: 100,
        meta: { tooltip: (r) => r.location_name },
        cell: (c) => (
          <span className={`truncate block ${c.row.original.is_not_first ? "text-[var(--accent-red)]" : ""}`}>
            {String(c.getValue() ?? "—")}
          </span>
        ),
      },
      {
        id: "char_name",
        header: "角色",
        accessorKey: "char_name",
        size: 86,
        cell: (c) => (
          <span className={`truncate block ${c.row.original.is_not_first ? "text-[var(--accent-red)]" : ""}`}>
            {String(c.getValue() ?? "—")}
          </span>
        ),
      },
    ],
    []
  );

  const liveOrderCols = useMemo<ColumnDef<LiveOrderRow, unknown>[]>(
    () => [
      { id: "rank", header: "#", accessorKey: "rank", size: 34, meta: { align: "center", numeric: true } },
      {
        id: "price",
        header: "价格",
        accessorKey: "price",
        size: 108,
        meta: { align: "right", numeric: true },
        cell: (c) => <span className="tabular-nums">{fmtExact(c.getValue() as number)}</span>,
      },
      {
        id: "volume_remain",
        header: "数量",
        accessorKey: "volume_remain",
        size: 74,
        meta: { align: "right", numeric: true },
        cell: (c) => <span className="tabular-nums">{fmtInt(c.getValue() as number)}</span>,
      },
      {
        id: "location_name",
        header: "空间站",
        accessorKey: "location_name",
        size: 120,
        meta: { stretch: true, tooltip: (r) => r.location_name },
      },
    ],
    []
  );

  const refineCols = useMemo<ColumnDef<RefineOutputRow, unknown>[]>(
    () => [
      { id: "name", header: "产出材料", accessorKey: "name", size: 110, meta: { stretch: true } },
      {
        id: "qty",
        header: "数量",
        accessorKey: "qty",
        size: 70,
        meta: { align: "right", numeric: true },
        cell: (c) => <span className="tabular-nums">{fmtExact(c.getValue() as number, 2)}</span>,
      },
      {
        id: "yield_pct",
        header: "产率",
        size: 62,
        meta: { align: "right" },
        cell: () => (
          <span className="tabular-nums text-[var(--text-secondary)]">
            {refineData ? `${refineData.yield_pct.toFixed(1)}%` : "—"}
          </span>
        ),
      },
      {
        id: "total",
        header: "价值 (ISK)",
        accessorKey: "total",
        size: 102,
        meta: { align: "right", numeric: true },
        cell: (c) => <span className="tabular-nums">{fmtExact(c.getValue() as number)}</span>,
      },
    ],
    [refineData]
  );

  const matCols = useMemo<ColumnDef<FlatMaterialRow, unknown>[]>(
    () => [
      { id: "name", header: "材料", accessorKey: "name", size: 140, meta: { stretch: true } },
      {
        id: "total_qty",
        header: "数量",
        accessorKey: "total_qty",
        size: 78,
        meta: { align: "right", numeric: true },
        cell: (c) => <span className="tabular-nums">{fmtInt(c.getValue() as number)}</span>,
      },
      {
        id: "buy_price",
        header: "买单价",
        accessorKey: "buy_price",
        size: 98,
        meta: { align: "right", numeric: true },
        cell: (c) => <span className="tabular-nums text-[var(--accent-green)]">{fmtExact(c.getValue() as number)}</span>,
      },
      {
        id: "sell_price",
        header: "卖单价",
        accessorKey: "sell_price",
        size: 98,
        meta: { align: "right", numeric: true },
        cell: (c) => <span className="tabular-nums text-[var(--accent-red)]">{fmtExact(c.getValue() as number)}</span>,
      },
      {
        id: "sell_total",
        header: "合计 (卖价)",
        accessorKey: "sell_total",
        size: 112,
        meta: { align: "right", numeric: true },
        cell: (c) => <span className="tabular-nums">{fmtExact(c.getValue() as number)}</span>,
      },
    ],
    []
  );

  const dropdownList = suggestions.length > 0 ? suggestions : showHistoryDropdown && !queryText.trim() ? searchHistory : [];
  const occBlocks = dashboard?.occupancy?.by_char ?? [];
  const summaryRows = dashboard?.asset_summary ?? [];
  const seriesMeta = dashboard?.asset_series_meta ?? [];
  const sellOrders = dashboard?.sell_orders ?? [];
  const buyOrders = dashboard?.buy_orders ?? [];

  return (
    <div className="flex flex-col w-full h-full p-2.5 gap-1.5 min-h-0">
      {/* ── 1. 工具栏（1:1 对齐 QueryPage.qml）── */}
      <div className="flex items-center gap-2 shrink-0 flex-wrap">
        <RhineButton
          variant={showAllItems ? "primary" : "default"}
          onClick={() => {
            if (isDesktopEnv()) {
              void openToolWindow("all-items", "/window/all-items", "全物品浏览器", 1180, 720, true);
              return;
            }
            setShowAllItems((v) => !v);
            setQueryText("");
            setSuggestions([]);
          }}
        >
          {showAllItems ? "返回" : "全物品"}
        </RhineButton>

        {!showAllItems && (
          <div className="relative flex-1 min-w-[220px] max-w-[520px]">
            <div
              onFocus={() => setShowHistoryDropdown(true)}
              onBlur={() => window.setTimeout(() => setShowHistoryDropdown(false), 180)}
            >
              <RhineSearchField
                inputRef={searchInputRef}
                value={queryText}
                onChange={(v) => {
                  if (suppressSuggestValueRef.current !== null && v !== suppressSuggestValueRef.current) {
                    suppressSuggestValueRef.current = null;
                  }
                  setQueryText(v);
                }}
                debounceMs={120}
                onDebouncedChange={async (q) => {
                  if (suppressSuggestValueRef.current !== null && q === suppressSuggestValueRef.current) {
                    return;
                  }
                  if (!q.trim()) {
                    setSuggestions((prev) => (prev.length === 0 ? prev : []));
                    return;
                  }
                  const list = await apiGet<SuggestItem[]>(`/api/query/suggest?q=${encodeURIComponent(q)}&limit=30`);
                  setSuggestions(list || []);
                }}
                onSubmit={() => {
                  if (suggestions.length > 0) selectItem(suggestions[0]);
                }}
                placeholder="输入物品名称或 ID..."
                className="w-full"
              />
            </div>

            {dropdownList.length > 0 && (
              <div className="absolute left-0 top-full mt-1 z-40 w-full min-w-[280px] max-h-72 overflow-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl">
                {suggestions.length === 0 && (
                  <div className="px-2.5 py-1 text-[10px] text-[var(--text-secondary)] border-b border-[var(--border)]">
                    最近查询
                  </div>
                )}
                {dropdownList.map((s) => (
                  <button
                    key={s.type_id}
                    type="button"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => selectItem(s)}
                    className="w-full text-left px-2.5 py-1.5 text-[12px] hover:bg-[var(--bg-hover)] flex items-center gap-2 cursor-pointer border-b border-[var(--border)]/25 last:border-b-0"
                  >
                    <ItemIcon typeId={s.type_id} url={s.icon_url} size={16} />
                    <span className="truncate flex-1">{s.zh_name || s.name || s.en_name}</span>
                    <span className="text-[10px] text-[var(--text-secondary)] font-mono shrink-0">#{s.type_id}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        <RhineButton
          size="compact"
          onClick={() => {
            if (showAllItems) {
              setShowAllItems(false);
            } else {
              setQueryText("");
              setSuggestions([]);
              setSelectedId(null);
              setDetail(null);
              setLiveOrders(null);
              setRefineData(null);
              setMatData(null);
            }
          }}
        >
          清空
        </RhineButton>

        <RhineButton size="compact" onClick={() => setSearchDialogOpen(true)}>
          快速搜索
        </RhineButton>

        <div className="flex-1" />

        <RhineButton
          size="compact"
          onClick={() => {
            if (isDesktopEnv()) {
              void openToolWindow(
                "compare",
                `/window/compare?items=${selectedId || ""}&mode=manufacturing&hub=${encodeURIComponent(region)}`,
                "批量对比",
                1000,
                620,
                false
              );
            } else {
              setCompareOpen(true);
            }
          }}
        >
          加入对比
        </RhineButton>

        {selectedId && !showAllItems && (
          <>
            <RhineButton
              size="compact"
              onClick={() => {
                if (isDesktopEnv()) {
                  const itemName = detail?.item.zh_name || detail?.item.en_name || "";
                  void openToolWindow(
                    `market-advice:${selectedId || "search"}`,
                    `/window/market-advice?typeId=${selectedId || ""}&itemName=${encodeURIComponent(itemName)}&region=${encodeURIComponent(region)}`,
                    `挂单建议 — ${itemName || "选择物品"}`,
                    560,
                    460,
                    false
                  );
                } else {
                  setAdviceOpen(true);
                }
              }}
            >
              1-tick 市场建议
            </RhineButton>
            <RhineButton size="compact" onClick={() => void handleAddToWatchlist()}>
              关注
            </RhineButton>
            <RhineButton
              size="compact"
              icon="star"
              onClick={() => {
                const itemName = detail?.item.zh_name || detail?.item.en_name || String(selectedId ?? "");
                if (selectedId) {
                  addAiContextPill({
                    id: `item:${selectedId}:${region}`,
                    label: `${itemName} (${region})`,
                    type: "item",
                    data: {
                      type_id: selectedId,
                      region,
                      name: itemName,
                    },
                  });
                }
                askAi(
                  `请分析物品 ${itemName} (type_id=${selectedId}) 在 ${region} 的买卖价差、历史趋势与制造机会`
                );
              }}
            >
              问 AI
            </RhineButton>
          </>
        )}

        <label className="inline-flex items-center gap-1.5 text-[12px] text-[var(--text-primary)]">
          <span>区域:</span>
          <select
            value={region}
            onChange={(e) => {
              setRegion(e.target.value);
              if (!selectedId) setMatHub(e.target.value);
            }}
            className="w-[104px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] outline-none focus:border-[var(--primary)]"
          >
            {TRADE_HUBS.map((h) => (
              <option key={h.name} value={h.name}>
                {h.name}
              </option>
            ))}
          </select>
        </label>
      </div>

      {/* ── 2. 进度条（3px）与状态行 ── */}
      <div className="h-[3px] w-full bg-[var(--bg-surface-light)] overflow-hidden shrink-0">
        {busy && <div className="h-full w-1/3 bg-[var(--primary)] animate-pulse" />}
      </div>
      {statusText && (
        <div className="text-[11px] text-[var(--text-secondary)] text-right truncate shrink-0 px-1">
          {statusText}
        </div>
      )}

      {/* ── 3. 主工作区三态 ── */}
      <div className="flex-1 min-h-0">
        {showAllItems ? (
          /* 态 3：全物品浏览器（市场树 + 7 大生产分类 + 精确 7 列表） */
          <AllItemsBrowser
            region={region}
            onRegionChange={(r) => setRegion(r)}
            onSelectItem={(item) => selectItem(item)}
            onStatusChange={(text) => setStatusText(text)}
          />
        ) : selectedId ? (
          /* 态 2：Detail 四象限 2×2 布局（1:1 对齐 QueryDetailPane.qml + 可展开 90 日历史行情图） */
          <div className="flex flex-col h-full gap-1.5 min-h-0">
            <div className="shrink-0 flex items-center justify-between gap-2 px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] flex-wrap">
              <div className="flex items-center gap-2 min-w-0">
                <ItemIcon typeId={selectedId} url={detail?.item.icon_url} size={24} />
                <span className="font-semibold text-[13px] text-[var(--text-bright)] truncate">
                  {detail?.item.zh_name || detail?.item.en_name || `#${selectedId}`}
                </span>
                <span className="text-[11px] font-mono text-[var(--text-secondary)]">#{selectedId}</span>
                {detail?.item.volume !== undefined && (
                  <RhineBadge tone="cyan">体积 {fmtExact(detail.item.volume)} m³</RhineBadge>
                )}
                {detail?.hub_summary && (
                  <span className="text-[11px] text-[var(--text-secondary)] truncate hidden md:inline">
                    {detail.hub_summary}
                  </span>
                )}
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                <RhineButton
                  size="compact"
                  variant={showHistoryChart ? "primary" : "default"}
                  onClick={() => setShowHistoryChart((v) => !v)}
                >
                  {showHistoryChart ? "隐藏90日趋势" : "90日趋势图"}
                </RhineButton>
                <RhineButton
                  size="compact"
                  onClick={() => {
                    setSelectedId(null);
                    setDetail(null);
                    setLiveOrders(null);
                  }}
                >
                  回到看板
                </RhineButton>
              </div>
            </div>

            {showHistoryChart && (
              <RhineCard
                title={`90 日历史行情（${dashboard?.parquet_ready ? "DuckDB Parquet" : "SQLite"}）`}
                className="h-[190px] shrink-0"
              >
                <RhineEChart option={historyChartOption} height="100%" />
              </RhineCard>
            )}

            <div className="flex-1 min-h-0">
              <RhineSplitView
                direction="horizontal"
                initialRatio={0.32}
                persistKey="query_detail.left"
                first={
                  <RhineSplitView
                    direction="vertical"
                    initialRatio={0.52}
                    persistKey="query_detail.left_top"
                    first={
                      /* 左上：HubPricePanel（5 个默认贸易中心的价格，卖红买绿，最优高亮） */
                      <RhineCard title="5 个默认贸易中心的价格" className="h-full mr-1 mb-1" rhineFrame>
                        <div className="flex flex-col h-full text-[12px]">
                          <div className="grid grid-cols-[68px_1fr_1fr] px-2 h-6 items-center border-b border-[var(--border)] text-[11px] text-[var(--text-secondary)] shrink-0">
                            <span>中心</span>
                            <span className="text-right">卖单 ↑</span>
                            <span className="text-right">买单 ↓</span>
                          </div>
                          <div className="flex-1 min-h-0 overflow-auto divide-y divide-[var(--border)]/30">
                            {(detail?.hub_prices ?? []).map((row) => (
                              <div
                                key={row.hub}
                                title={`${row.hub} · ${row.empire} · 卖量 ${fmtInt(row.sell_volume)} / 买量 ${fmtInt(row.buy_volume)}${row.fetch_time ? ` · 更新 ${row.fetch_time}` : ""}`}
                                className="grid grid-cols-[68px_1fr_1fr] px-2 h-11 items-center gap-1"
                              >
                                <div className="flex items-center gap-1.5 min-w-0">
                                  <span
                                    className="w-2 h-2 rounded-full shrink-0"
                                    style={{ background: tokenToCssColor(row.empire_token) }}
                                  />
                                  <span
                                    className={`truncate ${
                                      row.best_sell
                                        ? "text-[var(--accent-green)] font-bold"
                                        : row.best_buy
                                        ? "font-bold text-[var(--text-bright)]"
                                        : "text-[var(--text-primary)]"
                                    }`}
                                  >
                                    {row.hub}
                                  </span>
                                </div>

                                <div className="relative h-7 flex items-center justify-end pr-1.5 overflow-hidden">
                                  {row.sell_pos > 0 && (
                                    <div
                                      className="absolute right-0 h-3.5 rounded-[2px] bg-[var(--accent-red)]/30"
                                      style={{ width: `${Math.max(2, row.sell_pos * 100)}%` }}
                                    />
                                  )}
                                  <span
                                    className={`relative tabular-nums ${
                                      row.best_sell
                                        ? "text-[var(--accent-green)] font-bold"
                                        : "text-[var(--text-primary)]"
                                    }`}
                                  >
                                    {row.sell_price > 0 ? fmtExact(row.sell_price) : "—"}
                                  </span>
                                </div>

                                <div className="relative h-7 flex items-center justify-end pr-1.5 overflow-hidden">
                                  {row.buy_pos > 0 && (
                                    <div
                                      className="absolute right-0 h-3.5 rounded-[2px] bg-[var(--accent-green)]/30"
                                      style={{ width: `${Math.max(2, row.buy_pos * 100)}%` }}
                                    />
                                  )}
                                  <span
                                    className={`relative tabular-nums ${
                                      row.best_buy
                                        ? "text-[var(--accent-red)] font-bold"
                                        : "text-[var(--text-primary)]"
                                    }`}
                                  >
                                    {row.buy_price > 0 ? fmtExact(row.buy_price) : "—"}
                                  </span>
                                </div>
                              </div>
                            ))}
                          </div>
                        </div>
                      </RhineCard>
                    }
                    second={
                      /* 左下：RefinePanel（角色/数量/玩家设施/产率/矿石说明/总计） */
                      <RhineCard title="精炼产物、价格" className="h-full mr-1 mt-1">
                        <div className="flex flex-col h-full p-2 gap-1.5 text-[11px] min-h-0">
                          <div className="grid grid-cols-[auto_1fr_auto_68px] gap-1.5 items-center shrink-0">
                            <span className="text-[var(--text-secondary)]">人物</span>
                            <select
                              value={refineChar}
                              onChange={(e) => setRefineChar(e.target.value)}
                              className="min-w-0 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[11px]"
                            >
                              {(refineData?.char_names ?? []).length === 0 ? (
                                <option value="">默认</option>
                              ) : (
                                (refineData?.char_names ?? []).map((n) => (
                                  <option key={n} value={n}>
                                    {n}
                                  </option>
                                ))
                              )}
                            </select>
                            <span className="text-[var(--text-secondary)]">数量</span>
                            <input
                              type="number"
                              min={1}
                              max={1000000}
                              value={refineQty}
                              onChange={(e) => setRefineQty(Math.max(1, Number(e.target.value) || 1))}
                              className="bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[11px] tabular-nums"
                            />
                          </div>

                          <div className="grid grid-cols-[auto_1fr_auto_54px] gap-1.5 items-center shrink-0">
                            <span className="text-[var(--text-secondary)]">站点</span>
                            <select
                              value={refineFacility ? "player" : "npc"}
                              onChange={(e) => setRefineFacility(e.target.value === "player")}
                              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[11px]"
                            >
                              <option value="npc">NPC 空间站</option>
                              <option value="player">玩家设施</option>
                            </select>
                            <span className="text-[var(--text-secondary)]">产率%</span>
                            <input
                              type="text"
                              placeholder="自动"
                              value={refineEffInput}
                              onChange={(e) => setRefineEffInput(e.target.value)}
                              className="bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 text-[11px] tabular-nums"
                            />
                          </div>

                          <div className="flex-1 min-h-0">
                            <RhineDataTable
                              data={refineData?.outputs ?? []}
                              columns={refineCols}
                              rowHeight={26}
                              emptyText="该物品不可精炼"
                            />
                          </div>

                          <div className="text-[11px] text-[var(--text-secondary)] truncate shrink-0">
                            {refineData?.ore_note || (refineData?.refinable ? `产率 ${refineData.yield_pct.toFixed(2)}%` : "")}
                          </div>

                          <div className="border-t border-[var(--border)] pt-1 grid grid-cols-2 gap-x-2 gap-y-0.5 text-[11px] tabular-nums shrink-0">
                            <span className="text-[var(--text-secondary)]">
                              产出 <b className="text-[var(--text-primary)]">{fmtExact(refineData?.total_output_value)}</b>
                            </span>
                            <span className="text-[var(--text-secondary)] text-right">
                              投入 <b className="text-[var(--text-primary)]">{fmtExact(refineData?.input_value)}</b>
                            </span>
                            <span className="text-[var(--text-secondary)]">
                              利润{" "}
                              <b
                                className={
                                  (refineData?.total_profit ?? 0) >= 0
                                    ? "text-[var(--accent-green)]"
                                    : "text-[var(--accent-red)]"
                                }
                              >
                                {fmtExact(refineData?.total_profit)}
                              </b>
                            </span>
                            <span className="text-[var(--text-secondary)] text-right">
                              利润率{" "}
                              <b
                                className={
                                  (refineData?.margin_pct ?? 0) >= 0
                                    ? "text-[var(--accent-green)]"
                                    : "text-[var(--accent-red)]"
                                }
                              >
                                {refineData?.refinable ? `${refineData.margin_pct.toFixed(1)}%` : "—"}
                              </b>
                            </span>
                          </div>
                        </div>
                      </RhineCard>
                    }
                  />
                }
                second={
                  <RhineSplitView
                    direction="vertical"
                    initialRatio={0.54}
                    persistKey="query_detail.right_top"
                    first={
                      /* 右上：OrderPanel（实时 10 档买卖挂单 + 刷新 + 离线优雅降级） */
                      <RhineCard title="订单列表" className="h-full ml-1 mb-1">
                        <div className="flex flex-col h-full p-2 gap-1.5 min-h-0">
                          <div className="flex items-center gap-1.5 shrink-0 flex-wrap">
                            <span
                              className={`text-[11px] flex-1 min-w-[100px] truncate ${
                                liveOrders && !liveOrders.ok ? "text-[var(--accent-yellow)]" : "text-[var(--text-secondary)]"
                              }`}
                              title={liveOrders?.status || ""}
                            >
                              {liveOrdersBusy ? "正在获取…" : liveOrders?.status || "准备就绪"}
                            </span>
                            <RhineButton
                              size="compact"
                              disabled={liveOrdersBusy}
                              onClick={() => selectedId && void loadLiveOrders(selectedId, region, true)}
                            >
                              刷新
                            </RhineButton>
                            <RhineButton
                              size="compact"
                              disabled={!liveOrders || liveOrders.sell_orders.length === 0}
                              onClick={() => {
                                if (!liveOrders?.best_sell) return;
                                void copyToClipboard(String(liveOrders.best_sell));
                                pushToast("已复制卖单价", fmtExact(liveOrders.best_sell), "info");
                              }}
                            >
                              复制卖单价 {liveOrders?.best_sell ? fmtExact(liveOrders.best_sell) : "—"}
                            </RhineButton>
                            <RhineButton
                              size="compact"
                              disabled={!liveOrders || liveOrders.buy_orders.length === 0}
                              onClick={() => {
                                if (!liveOrders?.best_buy) return;
                                void copyToClipboard(String(liveOrders.best_buy));
                                pushToast("已复制买单价", fmtExact(liveOrders.best_buy), "info");
                              }}
                            >
                              复制买单价 {liveOrders?.best_buy ? fmtExact(liveOrders.best_buy) : "—"}
                            </RhineButton>
                          </div>

                          <div className="grid grid-cols-2 gap-2 text-[11px] shrink-0">
                            <span className="text-[var(--accent-red)] font-medium">
                              卖单 · {liveOrders?.sell_orders.length ?? 0} 条
                            </span>
                            <span className="text-[var(--accent-green)] font-medium">
                              买单 · {liveOrders?.buy_orders.length ?? 0} 条
                            </span>
                          </div>

                          <div className="flex-1 min-h-0 grid grid-cols-2 gap-2">
                            <RhineDataTable
                              data={liveOrders?.sell_orders ?? []}
                              columns={liveOrderCols}
                              rowHeight={25}
                              getRowId={(r) => String(r.order_id || r.rank)}
                              emptyText={liveOrders && !liveOrders.ok ? "离线/降级，暂无法获取实时卖单" : "暂无卖单"}
                            />
                            <RhineDataTable
                              data={liveOrders?.buy_orders ?? []}
                              columns={liveOrderCols}
                              rowHeight={25}
                              getRowId={(r) => String(r.order_id || r.rank)}
                              emptyText={liveOrders && !liveOrders.ok ? "离线/降级，暂无法获取实时买单" : "暂无买单"}
                            />
                          </div>
                        </div>
                      </RhineCard>
                    }
                    second={
                      /* 右下：MaterialPanel（递归 BOM 平铺 + 独立枢纽 + 买卖总计） */
                      <RhineCard title="制造所需的材料" className="h-full ml-1 mt-1">
                        <div className="flex flex-col h-full p-2 gap-1.5 min-h-0">
                          <div className="flex items-center gap-2 text-[11px] shrink-0 flex-wrap">
                            <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
                              制造数量
                              <input
                                type="number"
                                min={1}
                                max={1000000}
                                value={matQty}
                                onChange={(e) => setMatQty(Math.max(1, Number(e.target.value) || 1))}
                                className="w-20 bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)] tabular-nums"
                              />
                            </label>
                            <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
                              ME
                              <input
                                type="number"
                                min={0}
                                max={10}
                                value={matMe}
                                onChange={(e) => setMatMe(Math.max(0, Math.min(10, Number(e.target.value) || 0)))}
                                className="w-12 bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)] tabular-nums"
                              />
                            </label>
                            <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
                              价格中心
                              <select
                                value={matHub}
                                onChange={(e) => setMatHub(e.target.value)}
                                className="w-[88px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)]"
                              >
                                {TRADE_HUBS.map((h) => (
                                  <option key={h.name} value={h.name}>
                                    {h.name}
                                  </option>
                                ))}
                              </select>
                            </label>
                          </div>

                          <div className="flex-1 min-h-0">
                            <RhineDataTable
                              data={matData?.materials ?? []}
                              columns={matCols}
                              rowHeight={26}
                              getRowId={(r) => String(r.type_id)}
                              emptyText="该物品没有制造配方"
                            />
                          </div>

                          <div className="border-t border-[var(--border)] pt-1 text-[11px] text-right text-[var(--text-primary)] tabular-nums shrink-0 truncate">
                            {matData?.summary || ""}
                          </div>
                        </div>
                      </RhineCard>
                    }
                  />
                }
              />
            </div>
          </div>
        ) : (
          /* 态 1：Dashboard 三栏可拖分割（22% 产线详情 | 46% 资产折线图 | 32% 挂单列表） */
          <RhineSplitView
            direction="horizontal"
            initialRatio={0.22}
            persistKey="query_dashboard.left"
            minFirstPx={190}
            first={
              /* 左栏：OccupancyPanel 1:1 复刻 */
              <RhineCard title="产线详情" className="h-full mr-1" rhineFrame>
                <div className="flex flex-col h-full p-2 gap-1.5 min-h-0">
                  <div className="flex items-center justify-between gap-1.5 shrink-0">
                    <span className="text-[11px] text-[var(--text-secondary)] truncate">
                      {dashboard?.occupancy?.summary || "读取中..."}
                    </span>
                    <RhineBadge tone={dashboard?.parquet_ready ? "green" : "yellow"}>
                      {dashboard?.parquet_ready ? "Parquet" : "SQLite"}
                    </RhineBadge>
                  </div>

                  <div className="flex-1 min-h-0 overflow-auto space-y-2 pr-0.5">
                    {occBlocks.length === 0 ? (
                      <div className="py-6 text-center text-[11px] text-[var(--text-secondary)]">
                        没有可用的产线容量数据
                      </div>
                    ) : (
                      occBlocks.map((block) => (
                        <div key={block.name} className="pb-1.5 border-b border-[var(--border)]/60 space-y-1">
                          <div className="flex items-center justify-between gap-1">
                            <span className="text-[12px] font-semibold text-[var(--text-primary)] truncate">
                              {block.name}
                            </span>
                            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[2px] bg-[var(--bg-surface-light)] text-[10px] text-[var(--text-primary)] shrink-0">
                              <span
                                className="w-[3px] h-3 rounded-[1px]"
                                style={{ background: tokenToCssColor(block.statusToken) }}
                              />
                              {block.statusText}
                            </span>
                          </div>

                          {block.lines.map((line) => {
                            const lineColor = tokenToCssColor(line.color_token);
                            return (
                              <div
                                key={line.key}
                                title={line.detailText}
                                className="grid grid-cols-[7px_28px_1fr_36px_48px] items-center gap-1 text-[11px] h-[18px]"
                              >
                                <span
                                  className="w-[7px] h-[7px] rounded-full"
                                  style={{ background: lineColor }}
                                />
                                <span className="text-[var(--text-primary)] truncate">{line.label}</span>
                                <div className="h-[9px] bg-[var(--bg-hover)]/55 rounded-[2px] flex overflow-hidden gap-[1px]">
                                  {(line.slots || []).map((slot) => {
                                    let bg = "transparent";
                                    if (slot.state === "ready") bg = "var(--accent-orange)";
                                    else if (slot.state === "active") bg = lineColor;
                                    else if (slot.state === "overflow") bg = "var(--accent-red)";
                                    return (
                                      <span
                                        key={slot.index}
                                        className="flex-1 h-full"
                                        style={{ background: bg }}
                                      />
                                    );
                                  })}
                                </div>
                                <span
                                  className={`text-right tabular-nums ${
                                    line.active > line.max ? "text-[var(--accent-red)] font-semibold" : "text-[var(--text-secondary)]"
                                  }`}
                                >
                                  {line.active}/{line.max}
                                </span>
                                <span className="text-right text-[10px] text-[var(--accent-orange)] tabular-nums truncate">
                                  {line.readyN > 0 ? `待下线 ${line.readyN}` : ""}
                                </span>
                              </div>
                            );
                          })}
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </RhineCard>
            }
            second={
              <RhineSplitView
                direction="horizontal"
                initialRatio={0.59}
                persistKey="query_dashboard.right"
                first={
                  /* 中栏：AssetChartPanel 1:1 复刻（5行汇总表 + 5线EChart + 图例筛选 + 4档时间） */
                  <RhineCard title="资产折线图" className="h-full mx-1">
                    <div className="flex flex-col h-full p-2 gap-1.5 min-h-0">
                      <div className="flex items-center justify-between gap-2 shrink-0">
                        <span className="text-[11px] text-[var(--text-secondary)]">
                          资产（表格显示）
                          {dashboard?.asset_baseline_date ? ` · 基准 ${dashboard.asset_baseline_date}` : ""}
                        </span>
                        <RhineButton size="compact" onClick={() => void loadDashboard(rangeKey)}>
                          刷新
                        </RhineButton>
                      </div>

                      <div className="shrink-0 space-y-0.5 max-h-[145px] overflow-auto">
                        {summaryRows.map((row) => (
                          <div
                            key={row.key}
                            className="grid grid-cols-[10px_1fr_1fr_1fr] items-center gap-1.5 text-[11px] h-[22px] tabular-nums"
                          >
                            <span
                              className="w-2 h-2 rounded-full"
                              style={{ background: tokenToCssColor(row.color_token) }}
                            />
                            <span className="text-[var(--text-primary)] truncate">{row.label}</span>
                            <span className="text-right text-[var(--text-primary)] truncate">
                              {row.value_text || "—"}
                            </span>
                            <span
                              className={`text-right truncate ${
                                row.delta_text === "—"
                                  ? "text-[var(--text-secondary)]"
                                  : row.delta_pos
                                  ? "text-[var(--accent-green)]"
                                  : "text-[var(--accent-red)]"
                              }`}
                            >
                              {row.delta_text}
                            </span>
                          </div>
                        ))}
                      </div>

                      <div className="border-t border-[var(--border)] shrink-0" />

                      <div className="flex-1 min-h-[100px]">
                        {(dashboard?.asset_history?.length ?? 0) === 0 ? (
                          <div className="h-full flex items-center justify-center text-[11px] text-[var(--text-secondary)] text-center px-3">
                            暂无资产快照记录，同步角色资产或记录钱包后将自动绘制 5 条走势曲线
                          </div>
                        ) : (
                          <RhineEChart option={assetChartOption} height="100%" />
                        )}
                      </div>

                      <div className="flex flex-wrap gap-1 shrink-0">
                        {seriesMeta.map((m) => {
                          const hidden = Boolean(hiddenSeries[m.key]);
                          return (
                            <button
                              key={m.key}
                              type="button"
                              onClick={() =>
                                setHiddenSeries((prev) => ({ ...prev, [m.key]: !prev[m.key] }))
                              }
                              className={`inline-flex items-center gap-1 px-1.5 py-0.5 text-[10px] rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] cursor-pointer transition-opacity ${
                                hidden ? "opacity-40" : "opacity-100"
                              }`}
                            >
                              <span
                                className="w-2 h-2 rounded-full"
                                style={{ background: tokenToCssColor(m.color_token) }}
                              />
                              {m.label}
                            </button>
                          );
                        })}
                      </div>

                      <div className="flex items-center gap-1 shrink-0">
                        <span className="text-[11px] text-[var(--text-secondary)] shrink-0 mr-1">时间跨度</span>
                        {(
                          [
                            ["7d", "近7天"],
                            ["month", "本月"],
                            ["year", "本年"],
                            ["all", "总"],
                          ] as const
                        ).map(([k, lbl]) => (
                          <button
                            key={k}
                            type="button"
                            onClick={() => setRangeKey(k)}
                            className={`flex-1 py-0.5 text-[11px] rounded-[2px] border cursor-pointer ${
                              rangeKey === k
                                ? "bg-[var(--primary)] text-[var(--text-on-primary)] border-[var(--primary)] font-medium"
                                : "border-[var(--border)] text-[var(--text-secondary)] hover:text-[var(--text-bright)]"
                            }`}
                          >
                            {lbl}
                          </button>
                        ))}
                      </div>
                    </div>
                  </RhineCard>
                }
                second={
                  /* 右栏：OpenOrdersPanel 1:1 复刻 */
                  <RhineCard title="挂单列表" className="h-full ml-1">
                    <div className="flex flex-col h-full p-2 gap-1.5 min-h-0">
                      <div className="flex flex-wrap gap-1 shrink-0">
                        <RhineButton
                          size="compact"
                          variant="primary"
                          disabled={esiSyncBusy}
                          title={
                            dashboard?.open_order_summary?.esi_orders_synced_at
                              ? `上次 ESI 同步：${dashboard.open_order_summary.esi_orders_synced_at}`
                              : "从 ESI 同步角色挂单与钱包余额"
                          }
                          onClick={async () => {
                            if (esiSyncBusy) return;
                            setEsiSyncBusy(true);
                            try {
                              await apiSend("POST", "/api/query/orders/esi-sync", {
                                include_corp: Boolean(dashboard?.corp_wallet_setting),
                              });
                              setOrderStatusMsg("已启动 ESI 挂单与钱包同步任务");
                              pushToast("ESI 同步", "已启动挂单与钱包同步任务", "info");
                            } catch (err) {
                              setOrderStatusMsg(`ESI 同步失败：${String(err)}`);
                              pushToast("ESI 同步失败", String(err), "error");
                            } finally {
                              setEsiSyncBusy(false);
                            }
                          }}
                        >
                          {esiSyncBusy ? "同步中…" : "从 ESI 同步"}
                        </RhineButton>
                        <RhineButton
                          size="compact"
                          disabled={isSyncBusy}
                          onClick={async () => {
                            if (isSyncBusy) return;
                            try {
                              await apiSend("POST", "/api/system/data-sync/prices?force=true");
                              setOrderStatusMsg("已启动全市场行情刷新任务");
                              pushToast("刷新行情", "已启动行情刷新任务", "info");
                            } catch (err) {
                              setOrderStatusMsg(`刷新行情失败：${String(err)}`);
                              pushToast("刷新行情失败", String(err), "error");
                            }
                          }}
                        >
                          {isSyncBusy ? "刷新中…" : "刷新行情"}
                        </RhineButton>
                        <RhineButton size="compact" onClick={() => setOrderChangeOpen(true)}>
                          读取订单
                        </RhineButton>
                        <RhineButton size="compact" onClick={() => void handlePasteWalletJournal()}>
                          剪贴板余额
                        </RhineButton>
                        <RhineButton
                          size="compact"
                          icon="star"
                          onClick={() => {
                            const orderSummary = dashboard?.open_order_summary;
                            addAiContextPill({
                              id: "orders:overview",
                              label: `挂单：${orderSummary?.total_count ?? sellOrders.length + buyOrders.length} 笔`,
                              type: "open_orders",
                              data: {
                                total_count: orderSummary?.total_count ?? sellOrders.length + buyOrders.length,
                                sell_count: orderSummary?.sell_count ?? sellOrders.length,
                                buy_count: orderSummary?.buy_count ?? buyOrders.length,
                                total_value: orderSummary?.total_value ?? 0,
                                esi_orders_synced_at: orderSummary?.esi_orders_synced_at ?? "",
                                wallet_balance: dashboard?.wallet_balance ?? 0,
                                sell_sample: sellOrders.slice(0, 15),
                                buy_sample: buyOrders.slice(0, 15),
                              },
                            });
                            askAi(
                              `请诊断我当前的挂单列表（总计 ${orderSummary?.total_count ?? sellOrders.length + buyOrders.length} 笔：卖单 ${
                                orderSummary?.sell_count ?? sellOrders.length
                              } 笔、买单 ${orderSummary?.buy_count ?? buyOrders.length} 笔），重点排查被压单风险、资金占用效率，并给出改价与预警设置建议。`
                            );
                          }}
                        >
                          AI 诊断挂单
                        </RhineButton>
                      </div>

                      {(orderStatusMsg || dashboard?.open_order_summary?.esi_orders_synced_at) && (
                        <div className="text-[10px] text-[var(--text-secondary)] truncate shrink-0">
                          {orderStatusMsg || `ESI 同步：${dashboard?.open_order_summary?.esi_orders_synced_at}`}
                        </div>
                      )}

                      <div className="flex items-center gap-1.5 shrink-0">
                        <span className="text-[11px] text-[var(--text-secondary)] shrink-0">钱包</span>
                        <input
                          type="text"
                          value={walletInput}
                          onChange={(e) => setWalletInput(e.target.value)}
                          onBlur={() => setWalletInput((v) => formatWalletDisplay(v))}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") void handleRecordWallet();
                          }}
                          placeholder="当前钱包 ISK"
                          className="flex-1 min-w-0 bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[11px] tabular-nums outline-none focus:border-[var(--primary)]"
                        />
                        <RhineButton size="compact" onClick={() => void handleRecordWallet()}>
                          记录
                        </RhineButton>
                      </div>

                      <label className="inline-flex items-center gap-1.5 text-[11px] text-[var(--text-secondary)] shrink-0 cursor-pointer select-none">
                        <input
                          type="checkbox"
                          checked={Boolean(dashboard?.corp_wallet_setting)}
                          onChange={(e) => void handleToggleCorpWallet(e.target.checked)}
                          className="accent-[var(--primary)]"
                        />
                        <span>钱包余额含军团钱包</span>
                      </label>

                      <div className="flex-1 min-h-0 flex flex-col gap-1">
                        <div className="text-[11px] text-[var(--accent-red)] font-medium shrink-0">
                          卖单 · {sellOrders.length} 笔
                        </div>
                        <div className="flex-1 min-h-[80px]">
                          <RhineDataTable
                            data={sellOrders}
                            columns={openOrderCols}
                            persistKey="open_orders_sell_v2"
                            rowHeight={25}
                            getRowId={(r) => String(r.order_id)}
                            emptyText="暂无卖单记录"
                          />
                        </div>

                        <div className="text-[11px] text-[var(--accent-green)] font-medium shrink-0">
                          买单 · {buyOrders.length} 笔
                        </div>
                        <div className="flex-1 min-h-[80px]">
                          <RhineDataTable
                            data={buyOrders}
                            columns={openOrderCols}
                            persistKey="open_orders_buy_v2"
                            rowHeight={25}
                            getRowId={(r) => String(r.order_id)}
                            emptyText="暂无买单记录"
                          />
                        </div>
                      </div>

                      <div
                        className="text-[10px] text-[var(--text-secondary)] text-right truncate shrink-0"
                        title={dashboard?.open_order_summary?.text || ""}
                      >
                        {dashboard?.open_order_summary?.text || ""}
                      </div>
                    </div>
                  </RhineCard>
                }
              />
            }
          />
        )}
      </div>

      {/* ── 协作弹窗 ── */}
      <ItemSearchDialog
        open={searchDialogOpen}
        onOpenChange={setSearchDialogOpen}
        onSelect={(typeId, name) => selectItem({ type_id: typeId, zh_name: name, en_name: "" })}
        title="快速搜索物品"
      />
      <OrderChangeDialog
        open={orderChangeOpen}
        onOpenChange={setOrderChangeOpen}
        onApplied={(summary) => {
          setOrderStatusMsg(summary);
          pushToast("挂单核对已应用", summary, "success");
          void loadDashboard(rangeKey);
        }}
        onError={(msg) => pushToast("挂单核对失败", msg, "error")}
      />
      <MarketAdviceDialog
        open={adviceOpen}
        onOpenChange={setAdviceOpen}
        typeId={selectedId ?? undefined}
        itemName={detail?.item.zh_name || detail?.item.en_name}
        region={region}
        onAskAi={(prompt) => askAi(prompt)}
      />
      <CompareItemsDialog
        open={compareOpen}
        onOpenChange={setCompareOpen}
        defaultHub={region}
        initialItems={
          selectedId && detail
            ? [
                {
                  type_id: selectedId,
                  name: detail.item.zh_name || detail.item.en_name || `#${selectedId}`,
                },
              ]
            : undefined
        }
      />
    </div>
  );
};
