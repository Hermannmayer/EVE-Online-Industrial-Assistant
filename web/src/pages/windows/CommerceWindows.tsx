/**
 * 商贸域独立工具窗口集合：TradeCartWindow（贸易购物车 6 列）与 ManufacturableWindow（可制造物品浏览器 12 列）。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtNum } from "../../lib/api";
import { copyToClipboard, dispatchAskAiFromToolWindow, formatBlueprintGameName, getToolOnTop, isDesktopEnv, openToolWindow, setToolOnTop, subscribeDesktopReady } from "../../lib/desktop";
import { TRADE_HUBS } from "../../theme/tokens";
import { RhineBadge, RhineButton, RhineCard, RhineSearchField, RhineSplitView, WindowPinButton } from "../../components/ui/RhineControls";
import { ItemIcon } from "../../components/ui/RhineIcon";
import { RhineContextMenu, type RhineMenuItem } from "../../components/ui/RhineContextMenu";
import { RhineDataTable } from "../../components/table/RhineDataTable";
import { RhineDialog } from "../../components/ui/RhineDialog";
import { useShellStore } from "../../stores/useShellStore";
import { CompareItemsDialog, ScoreParamsDialog } from "../../components/dialogs/AdvancedDialogs";
import { MarketAdviceDialog } from "../../components/dialogs/ExtendedDialogs";

/* ============================================================================
 * 1. TradeCartWindow — 贸易购物车（1:1 复刻 TradeCartWindow.qml，6 列）
 * ========================================================================== */

interface CartRow {
  group_index: number;
  row_index: number;
  type_id: number;
  icon_url?: string;
  name: string;
  en_name: string;
  from_hub: string;
  from_mode: string;
  to_hub: string;
  to_mode: string;
  price_a: number;
  price_b: number;
  spread: number;
  spread_text?: string;
  volume: number;
  qty: number;
  amount?: number;
  amount_text?: string;
  purchased: boolean;
}

interface CartGroup {
  key: string;
  label: string;
  summary: string;
  rows: CartRow[];
}

interface CartSummary {
  count: number;
  amount: number;
  volume: number;
  profit: number;
}

export const TradeCartWindow: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const hydrate = useShellStore((s) => s.hydrate);
  const cartEventTick = useShellStore(
    (s) => (s.eventVersion.trade_cart_changed || 0) + (s.eventVersion.prices_updated || 0)
  );
  const settingsTick = useShellStore((s) => s.eventVersion.settings_changed || 0);
  const prevCartTick = useRef(cartEventTick);
  const prevSettingsTick = useRef(settingsTick);

  const [groups, setGroups] = useState<CartGroup[]>([]);
  const [summary, setSummary] = useState<CartSummary>({ count: 0, amount: 0, volume: 0, profit: 0 });
  const [onTop, setOnTop] = useState(false);

  useEffect(() => {
    let active = true;
    const syncOnTop = () => {
      void getToolOnTop("trade-cart").then((val) => {
        if (active && typeof val === "boolean") setOnTop(val);
      });
    };
    syncOnTop();
    const unsub = subscribeDesktopReady(syncOnTop);
    return () => {
      active = false;
      unsub();
    };
  }, []);
  const [loading, setLoading] = useState(false);
  const [hintText, setHintText] = useState("");
  const [ctxMenu, setCtxMenu] = useState<{ x: number; y: number; row: CartRow } | null>(null);

  const applyCart = (res: { groups?: CartGroup[]; summary?: CartSummary }) => {
    setGroups(res.groups || []);
    setSummary(res.summary || { count: 0, amount: 0, volume: 0, profit: 0 });
  };

  const loadCart = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiGet<{ groups: CartGroup[]; summary: CartSummary }>("/api/commerce/trade/cart");
      applyCart(res);
    } catch (err) {
      pushToast("读取购物车失败", String(err), "error");
    } finally {
      setLoading(false);
    }
  }, [pushToast]);

  useEffect(() => {
    void loadCart();
  }, [loadCart]);

  useEffect(() => {
    if (prevCartTick.current === cartEventTick) return;
    prevCartTick.current = cartEventTick;
    void loadCart();
  }, [cartEventTick, loadCart]);

  useEffect(() => {
    if (prevSettingsTick.current === settingsTick) return;
    prevSettingsTick.current = settingsTick;
    void hydrate();
  }, [settingsTick, hydrate]);

  useEffect(() => {
    if (!ctxMenu) return;
    const onDown = () => setCtxMenu(null);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setCtxMenu(null);
    };
    window.addEventListener("mousedown", onDown);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", onDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [ctxMenu]);

  const toggleTop = async (next: boolean) => {
    setOnTop(next);
    await setToolOnTop("trade-cart", next);
  };

  const updateRow = async (row: CartRow, patch: { qty?: number; toggle_purchased?: boolean }) => {
    try {
      const res = await apiSend<{ groups: CartGroup[]; summary: CartSummary }>(
        "PATCH",
        "/api/commerce/trade/cart/items",
        { group_index: row.group_index, row_index: row.row_index, ...patch }
      );
      applyCart(res);
    } catch (err) {
      pushToast("更新失败", String(err), "error");
    }
  };

  const deleteRow = async (row: CartRow) => {
    try {
      const res = await apiSend<{ groups: CartGroup[]; summary: CartSummary }>(
        "DELETE",
        `/api/commerce/trade/cart/items?group_index=${row.group_index}&row_index=${row.row_index}`
      );
      applyCart(res);
      setHintText(`已移除：${row.name}`);
      pushToast("已移除", row.name, "info");
    } catch (err) {
      pushToast("移除失败", String(err), "error");
    }
  };

  const clearPurchased = async () => {
    try {
      const res = await apiSend<{ groups: CartGroup[]; summary: CartSummary; removed_count?: number }>(
        "DELETE",
        "/api/commerce/trade/cart/purchased"
      );
      applyCart(res);
      setHintText(`已清理 ${res.removed_count ?? 0} 条已购买项`);
      pushToast("清理完成", `已清理 ${res.removed_count ?? 0} 条已购项`, "success");
    } catch (err) {
      pushToast("清理失败", String(err), "error");
    }
  };

  const copyMultibuy = () => {
    const lines: string[] = [];
    for (const grp of groups) {
      for (const row of grp.rows) {
        if (row.purchased) continue;
        lines.push(`${row.name}\t${row.qty}`);
      }
    }
    if (lines.length === 0) {
      pushToast("无可复制条目", "当前没有未购买的条目", "info");
      return;
    }
    void copyToClipboard(lines.join("\n"));
    setHintText(`已复制 Multibuy 清单（${lines.length} 项）`);
    pushToast("已复制 Multibuy", `共 ${lines.length} 项未购买条目`, "success");
  };

  return (
    <div className="flex flex-col w-full h-screen p-3 gap-2.5 bg-[var(--bg-dark)] text-[var(--text-primary)]">
      {/* 顶栏 */}
      <div className="flex items-center justify-between gap-2 shrink-0 flex-wrap">
        <div className="flex items-center gap-2">
          <img src="/assets/app.png" alt="" className="w-4 h-4 object-contain shrink-0" draggable={false} />
          <h1 className="text-[14px] font-semibold">贸易购物车</h1>
          <RhineBadge tone="cyan">{summary.count} 项</RhineBadge>
        </div>
        <div className="flex items-center gap-2">
          <RhineButton
            size="compact"
            icon="star"
            disabled={groups.length === 0}
            onClick={() =>
              dispatchAskAiFromToolWindow(
                `请复检当前贸易购物车（共 ${summary.count} 项，总金额 ${fmtNum(summary.amount, 0)} ISK，总体积 ${fmtNum(
                  summary.volume,
                  2
                )} m³，预计利润 ${fmtNum(summary.profit, 0)} ISK），排查装船体积、深度滑点与流动性风险。`
              )
            }
          >
            AI 装船与滑点复检
          </RhineButton>
          <RhineButton size="compact" onClick={copyMultibuy} disabled={groups.length === 0}>
            复制 Multibuy
          </RhineButton>
          <RhineButton size="compact" onClick={() => void loadCart()} disabled={loading}>
            刷新
          </RhineButton>
          <RhineButton size="compact" variant="danger" disabled={groups.length === 0} onClick={() => void clearPurchased()}>
            清理已购买
          </RhineButton>
          <WindowPinButton pinned={onTop} onToggle={() => void toggleTop(!onTop)} className="ml-1" />
        </div>
      </div>

      {/* 方向分组列表（精确 6 列：图标 / 名称 / 价差 / 数量 / 总计金额 / 操作） */}
      <div className="flex-1 min-h-0 overflow-auto flex flex-col gap-3">
        {groups.length === 0 ? (
          <div className="flex-1 flex items-center justify-center border border-[var(--border)] rounded-[2px] text-[12px] text-[var(--text-secondary)] px-4 text-center">
            购物车是空的 — 在「市场贸易」页的排行表里点每行的「加入购物车」
          </div>
        ) : (
          groups.map((grp) => (
            <RhineCard key={grp.key} title={grp.label} rhineFrame>
              <div className="border border-[var(--border)]/60 rounded-[2px] overflow-hidden">
                <table className="w-full text-[12px] border-collapse">
                  <thead className="bg-[var(--bg-surface-light)] text-[var(--text-secondary)] text-[11px]">
                    <tr>
                      <th className="p-1.5 w-[38px] text-center" aria-label="图标" />
                      <th className="p-1.5 text-left">名称</th>
                      <th className="p-1.5 text-right w-[105px]">价差</th>
                      <th className="p-1.5 text-right w-[104px]">数量</th>
                      <th className="p-1.5 text-right w-[122px]">总计金额</th>
                      <th className="p-1.5 text-center w-[124px]">操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {grp.rows.map((row) => {
                      const iconSrc = row.icon_url || (row.type_id ? `/api/icons/${row.type_id}.png` : "");
                      const amountVal = row.amount ?? row.price_a * row.qty;
                      const spreadCls =
                        row.spread > 0
                          ? "text-[var(--accent-green)]"
                          : row.spread < 0
                          ? "text-[var(--accent-red)]"
                          : "text-[var(--text-primary)]";
                      return (
                        <tr
                          key={`${grp.key}-${row.row_index}-${row.type_id}`}
                          className={`border-t border-[var(--border)]/40 hover:bg-[var(--row-hover-bg)] ${
                            row.purchased ? "text-[var(--text-secondary)]" : ""
                          }`}
                          onDoubleClick={() => {
                            void copyToClipboard(row.name);
                            setHintText(`已复制：${row.name}`);
                            pushToast("已复制", row.name, "success");
                          }}
                          onContextMenu={(e) => {
                            e.preventDefault();
                            setCtxMenu({ x: e.clientX, y: e.clientY, row });
                          }}
                        >
                          <td className="p-1 text-center">
                            <ItemIcon typeId={row.type_id} url={iconSrc} size={24} className="mx-auto" />
                          </td>
                          <td
                            className={`p-1.5 truncate max-w-[260px] ${row.purchased ? "line-through" : ""}`}
                            title={row.en_name || row.name}
                          >
                            {row.name}
                          </td>
                          <td className={`p-1.5 text-right tabular-nums ${row.purchased ? "opacity-60" : spreadCls}`}>
                            {row.spread_text || fmtNum(row.spread, 2)}
                          </td>
                          <td className="p-1.5 text-right">
                            <input
                              type="number"
                              min={1}
                              max={100000000}
                              defaultValue={row.qty}
                              key={`qty-${row.group_index}-${row.row_index}-${row.qty}`}
                              onBlur={(e) => {
                                const next = Math.max(1, Number(e.target.value) || 1);
                                if (next !== row.qty) void updateRow(row, { qty: next });
                              }}
                              onKeyDown={(e) => {
                                if (e.key === "Enter") (e.target as HTMLInputElement).blur();
                              }}
                              className="w-20 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums outline-none focus:border-[var(--primary)]"
                            />
                          </td>
                          <td className="p-1.5 text-right tabular-nums">
                            {row.amount_text || fmtNum(amountVal, 2)}
                          </td>
                          <td className="p-1.5 text-center">
                            <div className="flex items-center justify-center gap-1.5">
                              <RhineButton
                                size="compact"
                                variant={row.purchased ? "default" : "primary"}
                                onClick={() => void updateRow(row, { toggle_purchased: true })}
                              >
                                {row.purchased ? "已购买" : "标记购买"}
                              </RhineButton>
                              <button
                                type="button"
                                title="移除"
                                onClick={() => void deleteRow(row)}
                                className="text-[11px] text-[var(--accent-red)] hover:underline cursor-pointer"
                              >
                                移除
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              {grp.summary && (
                <div className="text-[11px] text-[var(--text-secondary)] mt-1.5 px-1">{grp.summary}</div>
              )}
            </RhineCard>
          ))
        )}
      </div>

      {/* 底部汇总 */}
      <div className="shrink-0 space-y-1">
        <div className="text-[12px] font-semibold tabular-nums text-[var(--text-primary)] px-2 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
          合计 {summary.count} 项 · 金额 {fmtNum(summary.amount, 0)} · 体积 {fmtNum(summary.volume, 2)} m³ · 预计利润{" "}
          <span
            className={
              summary.profit > 0
                ? "text-[var(--accent-green)]"
                : summary.profit < 0
                ? "text-[var(--accent-red)]"
                : ""
            }
          >
            {fmtNum(summary.profit, 0)}
          </span>
        </div>
        {hintText && <div className="text-[11px] text-[var(--text-secondary)] truncate px-1">{hintText}</div>}
      </div>

      <RhineContextMenu
        open={Boolean(ctxMenu)}
        x={ctxMenu?.x ?? 0}
        y={ctxMenu?.y ?? 0}
        items={
          ctxMenu
            ? ([
                {
                  key: "copy-name",
                  label: `复制名称: ${ctxMenu.row.name}`,
                  onClick: () => {
                    const name = ctxMenu.row.name;
                    void copyToClipboard(name);
                    pushToast("已复制名称", name, "success");
                  },
                },
                {
                  key: "copy-multibuy",
                  label: "复制 Multibuy 行",
                  onClick: () => {
                    const line = `${ctxMenu.row.name}\t${ctxMenu.row.qty}`;
                    void copyToClipboard(line);
                    pushToast("已复制 Multibuy", line, "success");
                  },
                },
                {
                  key: "toggle-purchased",
                  label: ctxMenu.row.purchased ? "取消已购标记" : "标记为已购买",
                  onClick: () => void updateRow(ctxMenu.row, { toggle_purchased: true }),
                },
                { key: "sep-del", divider: true },
                {
                  key: "delete-row",
                  label: "从购物车移除",
                  danger: true,
                  onClick: () => void deleteRow(ctxMenu.row),
                },
              ] as RhineMenuItem[])
            : []
        }
        onClose={() => setCtxMenu(null)}
      />
    </div>
  );
};

/* ============================================================================
 * 2. ManufacturableWindow — 可制造物品浏览器（1:1 复刻 ManufacturableItemsDialog.qml，12 列 + 9 项右键菜单）
 * ========================================================================== */

interface MfgTreeNode {
  id: number;
  parent?: number | null;
  p?: number | null;
  name?: string;
  n?: string;
  depth: number;
  hasChildren?: boolean;
  counts?: Record<string, number>;
}

interface MfgCategoryOption {
  key: string;
  label: string;
}

interface MfgRow {
  type_id: number;
  icon_url: string;
  zh_name: string;
  en_name: string;
  buy_price: number | null;
  sell_price: number | null;
  cost_per_unit: number | null;
  revenue_per_unit: number | null;
  profit_per_unit: number | null;
  profit_per_run: number;
  runs_per_day: number;
  daily_order_count: number | null;
  daily_volume: number | null;
  status: string;
  status_text: string;
  margin_pct: number | null;
  isk_per_hour: number | null;
  score: number | null;
  breakdown?: Record<string, number>;
  blueprint_name?: string;
}

interface MfgResp {
  hub: string;
  items: MfgRow[];
  count: number;
  total_matched: number;
  has_any_prices: boolean;
  history_missing: boolean;
  history_stale: boolean;
  categories?: MfgCategoryOption[];
  stock_filters?: { key: string; label: string }[];
  sales_filters?: { key: string; label: string; threshold?: number }[];
}

interface MaterialRow {
  type_id: number;
  name: string;
  quantity: number;
  sell_price: number;
  buy_price: number;
  sell_total: number;
  buy_total: number;
}

const MFG_SETTINGS_KEY = "eve_mfg_browser_settings_v1";
const DASH = "—";

const DEFAULT_CATEGORIES: MfgCategoryOption[] = [
  { key: "all", label: "全部" },
  { key: "t1", label: "T1制造" },
  { key: "t2", label: "T2发明" },
  { key: "faction", label: "势力" },
  { key: "reaction", label: "反应" },
];

const DEFAULT_STOCK_FILTERS = [
  { key: "all", label: "全部" },
  { key: "in_stock", label: "库中有" },
  { key: "has_orders", label: "有挂单" },
  { key: "both", label: "库中有且有挂单" },
  { key: "no_blueprint", label: "无蓝图" },
  { key: "has_bpo", label: "有原图待拷贝" },
  { key: "has_bpc_inventable", label: "有拷贝待发明" },
  { key: "in_plan", label: "正在制造" },
];

const DEFAULT_SALES_FILTERS = [
  { key: "all", label: "全部" },
  { key: "1", label: "≥1" },
  { key: "10", label: "≥10" },
  { key: "100", label: "≥100" },
  { key: "1000", label: "≥1000" },
];

function formatBreakdownText(row: MfgRow): string {
  const b = row.breakdown ?? {};
  if (row.status) {
    const tips: Record<string, string> = {
      no_blueprint: "此物品没有制造蓝图",
      no_price: "查不到价格数据",
      no_mats: "蓝图无材料数据",
      no_materials: "蓝图无材料数据",
      no_depth: "市场无买单",
    };
    return `状态: ${tips[row.status] ?? row.status_text ?? row.status}`;
  }
  const lines = [
    `评分: ${Number(row.score ?? 0).toFixed(0)}`,
    `单批利润: ${fmtNum(row.profit_per_run ?? 0, 0)} ISK`,
    `利润率: ${Number(row.margin_pct ?? 0).toFixed(1)}%`,
    `每小时利润: ${fmtNum(row.isk_per_hour ?? 0, 0)} ISK`,
    `材料成本: ${fmtNum(b.material_cost ?? 0, 0)} ISK`,
  ];
  if (b.run_cost) lines.push(`运行成本: ${fmtNum(b.run_cost, 0)} ISK`);
  if (b.install_fee) lines.push(`安装费: ${fmtNum(b.install_fee, 0)} ISK`);
  if (b.broker_fee) lines.push(`经纪人费: ${fmtNum(b.broker_fee, 0)} ISK`);
  if (b.sales_tax) lines.push(`销售税: ${fmtNum(b.sales_tax, 0)} ISK`);
  return lines.join("\n");
}

function loadMfgPrefs() {
  try {
    const raw = localStorage.getItem(MFG_SETTINGS_KEY);
    if (raw) return JSON.parse(raw) as Record<string, unknown>;
  } catch {
    // ignore
  }
  return {};
}

export const ManufacturableWindow: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const hydrate = useShellStore((s) => s.hydrate);
  const mfgEventTick = useShellStore(
    (s) => (s.eventVersion.prices_updated || 0) + (s.eventVersion.inventory_changed || 0)
  );
  const settingsTick = useShellStore((s) => s.eventVersion.settings_changed || 0);
  const prevMfgTick = useRef(mfgEventTick);
  const prevSettingsTick = useRef(settingsTick);
  const reqGenRef = useRef(0);

  const initPrefs = useMemo(() => loadMfgPrefs(), []);

  const [onTop, setOnTop] = useState(false);

  useEffect(() => {
    let active = true;
    const syncOnTop = () => {
      void getToolOnTop("manufacturable").then((val) => {
        if (active && typeof val === "boolean") setOnTop(val);
      });
    };
    syncOnTop();
    const unsub = subscribeDesktopReady(syncOnTop);
    return () => {
      active = false;
      unsub();
    };
  }, []);
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [category, setCategory] = useState(String(initPrefs.category ?? "all"));
  const [stockFilter, setStockFilter] = useState(String(initPrefs.stockFilter ?? "all"));
  const [salesFilter, setSalesFilter] = useState(String(initPrefs.salesFilter ?? "all"));
  const [minMarginText, setMinMarginText] = useState(String(initPrefs.minMarginText ?? ""));

  const [hub, setHub] = useState(String(initPrefs.hub ?? "Jita"));
  const [charName, setCharName] = useState(String(initPrefs.charName ?? ""));
  const [tax, setTax] = useState(Number(initPrefs.tax ?? 0) || 0);
  const [bpMe, setBpMe] = useState(Number(initPrefs.bpMe ?? 0) || 0);
  const [bpTe, setBpTe] = useState(Number(initPrefs.bpTe ?? 0) || 0);
  const [priceTypeMat, setPriceTypeMat] = useState<"tiered" | "sell" | "buy">("tiered");
  const [charNames, setCharNames] = useState<string[]>([]);

  const [treeNodes, setTreeNodes] = useState<MfgTreeNode[]>([]);
  const [categories, setCategories] = useState<MfgCategoryOption[]>(DEFAULT_CATEGORIES);
  const [stockFilters, setStockFilters] = useState(DEFAULT_STOCK_FILTERS);
  const [salesFilters, setSalesFilters] = useState(DEFAULT_SALES_FILTERS);
  const [expandedIds, setExpandedIds] = useState<Set<number>>(() => new Set());
  const [selectedTreeId, setSelectedTreeId] = useState<number | null>(null);
  const [selectedTreeName, setSelectedTreeName] = useState("");

  const [rows, setRows] = useState<MfgRow[]>([]);
  const [totalMatched, setTotalMatched] = useState(0);
  const [historyMissing, setHistoryMissing] = useState(false);
  const [historyStale, setHistoryStale] = useState(false);
  const [loading, setLoading] = useState(false);

  const [scoreParamsOpen, setScoreParamsOpen] = useState(false);
  const [compareOpen, setCompareOpen] = useState(false);
  const [adviceTarget, setAdviceTarget] = useState<{ typeId: number; name: string } | null>(null);
  const [breakdownTarget, setBreakdownTarget] = useState<MfgRow | null>(null);
  const [materialsTarget, setMaterialsTarget] = useState<{
    row: MfgRow;
    loading: boolean;
    mats: MaterialRow[];
  } | null>(null);
  const [addPlanTarget, setAddPlanTarget] = useState<{ row: MfgRow; runs: number; parallels: number; me: number; te: number } | null>(null);
  const [bpNameCache, setBpNameCache] = useState<Record<number, string>>({});

  useEffect(() => {
    try {
      localStorage.setItem(
        MFG_SETTINGS_KEY,
        JSON.stringify({ category, stockFilter, salesFilter, minMarginText, hub, charName, tax, bpMe, bpTe })
      );
    } catch {
      // ignore
    }
  }, [category, stockFilter, salesFilter, minMarginText, hub, charName, tax, bpMe, bpTe]);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedSearch(search), 200);
    return () => window.clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    void apiGet<{ nodes?: MfgTreeNode[]; categories?: MfgCategoryOption[] }>(
      "/api/query/market-tree?manufacturable_only=true"
    )
      .then((res) => {
        setTreeNodes(Array.isArray(res.nodes) ? res.nodes : []);
        if (Array.isArray(res.categories) && res.categories.length > 0) setCategories(res.categories);
      })
      .catch(() => {});

    void apiGet<{ names?: string[] }>("/api/system/characters")
      .then((res) => {
        const list = Array.isArray(res.names) && res.names.length > 0 ? res.names : ["main"];
        setCharNames(list);
        if (!charName) setCharName(list[0]!);
      })
      .catch(() => {
        setCharNames(["main"]);
      });
  }, []);

  const loadManufacturable = useCallback(async () => {
    const gen = ++reqGenRef.current;
    setLoading(true);
    try {
      const parsedMargin = minMarginText.trim() !== "" ? Number(minMarginText) : null;
      const res = await apiSend<MfgResp>("POST", "/api/query/manufacturable", {
        q: debouncedSearch.trim(),
        group_id: selectedTreeId,
        category,
        stock_filter: stockFilter,
        sales_filter: salesFilter,
        min_margin: parsedMargin !== null && Number.isFinite(parsedMargin) ? parsedMargin : null,
        limit: 300,
        score_params: {
          hub,
          char_name: charName,
          tax,
          bp_me: bpMe,
          bp_te: bpTe,
          price_type_mat: priceTypeMat,
          price_type_prod: "sell",
        },
      });
      if (gen !== reqGenRef.current) return;
      setRows(Array.isArray(res.items) ? res.items : []);
      setTotalMatched(Number(res.total_matched ?? res.items?.length ?? 0));
      setHistoryMissing(Boolean(res.history_missing));
      setHistoryStale(Boolean(res.history_stale));
      if (Array.isArray(res.categories) && res.categories.length > 0) setCategories(res.categories);
      if (Array.isArray(res.stock_filters) && res.stock_filters.length > 0) setStockFilters(res.stock_filters);
      if (Array.isArray(res.sales_filters) && res.sales_filters.length > 0) setSalesFilters(res.sales_filters);
    } catch (err) {
      if (gen !== reqGenRef.current) return;
      pushToast("加载可制造清单失败", String(err), "error");
    } finally {
      if (gen === reqGenRef.current) setLoading(false);
    }
  }, [debouncedSearch, selectedTreeId, category, stockFilter, salesFilter, minMarginText, hub, charName, tax, bpMe, bpTe, priceTypeMat, pushToast]);

  useEffect(() => {
    void loadManufacturable();
  }, [loadManufacturable]);

  useEffect(() => {
    if (prevMfgTick.current === mfgEventTick) return;
    prevMfgTick.current = mfgEventTick;
    void loadManufacturable();
  }, [mfgEventTick, loadManufacturable]);

  useEffect(() => {
    if (prevSettingsTick.current === settingsTick) return;
    prevSettingsTick.current = settingsTick;
    void hydrate();
  }, [settingsTick, hydrate]);

  const visibleTreeRows = useMemo(() => {
    const out: {
      id: number;
      name: string;
      depth: number;
      hasChildren: boolean;
      expanded: boolean;
      empty: boolean;
      count: number;
    }[] = [];
    const hiddenDepths: number[] = [];

    for (let i = 0; i < treeNodes.length; i += 1) {
      const n = treeNodes[i]!;
      const depth = Number(n.depth ?? 0);
      while (hiddenDepths.length > 0 && depth <= hiddenDepths[hiddenDepths.length - 1]!) {
        hiddenDepths.pop();
      }
      if (hiddenDepths.length > 0) continue;

      const nextDepth = i + 1 < treeNodes.length ? Number(treeNodes[i + 1]!.depth ?? 0) : -1;
      const hasChildren = n.hasChildren ?? nextDepth > depth;
      const expanded = expandedIds.has(n.id);
      const count = n.counts ? Number(n.counts[category] ?? 0) : 1;
      const empty = n.counts ? count === 0 : false;

      out.push({
        id: n.id,
        name: String(n.name ?? n.n ?? n.id),
        depth,
        hasChildren,
        expanded,
        empty,
        count,
      });

      if (hasChildren && !expanded) hiddenDepths.push(depth);
    }
    return out;
  }, [treeNodes, expandedIds, category]);

  const toggleTop = async (next: boolean) => {
    setOnTop(next);
    await setToolOnTop("manufacturable", next);
  };

  const resolveBlueprintName = async (typeId: number): Promise<string> => {
    if (bpNameCache[typeId] !== undefined) return bpNameCache[typeId]!;
    try {
      const detail = await apiGet<{ manufacturing?: { blueprint_name?: string; name?: string } | null }>(
        `/api/query/item/${typeId}`
      );
      const name = String(detail.manufacturing?.blueprint_name ?? detail.manufacturing?.name ?? "");
      setBpNameCache((prev) => ({ ...prev, [typeId]: name }));
      return name;
    } catch {
      return "";
    }
  };

  const openMaterials = async (row: MfgRow) => {
    setMaterialsTarget({ row, loading: true, mats: [] });
    try {
      const res = await apiGet<{ materials?: MaterialRow[]; sell_materials?: MaterialRow[]; items?: MaterialRow[] }>(
        `/api/query/item/${row.type_id}/materials?region=${encodeURIComponent(hub)}&bp_me=${bpMe}`
      );
      const list = res.materials ?? res.sell_materials ?? res.items ?? [];
      setMaterialsTarget({ row, loading: false, mats: Array.isArray(list) ? list : [] });
    } catch (err) {
      setMaterialsTarget({ row, loading: false, mats: [] });
      pushToast("读取制造材料失败", String(err), "error");
    }
  };

  const addResearchPlan = async (row: MfgRow, activity: "copying" | "invention" | "research_material") => {
    const label = row.zh_name || row.en_name || String(row.type_id);
    const kindLabel = activity === "copying" ? "拷贝" : activity === "invention" ? "发明" : "效率研究";
    try {
      await apiSend("POST", "/api/industry/plans", {
        product_type_id: row.type_id,
        product_name: label,
        activity,
        runs: 1,
        parallels: 1,
        char_name: charName,
        mat_hub: hub,
        sell_hub: hub,
      });
      pushToast(`已加入${kindLabel}规划`, label, "success");
    } catch (err) {
      pushToast(`加入${kindLabel}规划失败`, String(err), "error");
    }
  };

  const submitAddPlan = async () => {
    if (!addPlanTarget) return;
    const { row, runs, parallels, me, te } = addPlanTarget;
    const label = row.zh_name || row.en_name || String(row.type_id);
    try {
      await apiSend("POST", "/api/industry/plans", {
        product_type_id: row.type_id,
        product_name: label,
        activity: "manufacturing",
        runs: Math.max(1, runs),
        parallels: Math.max(1, parallels),
        me_level: Math.max(0, Math.min(10, me)),
        te_level: Math.max(0, Math.min(20, te)),
        char_name: charName,
        mat_hub: hub,
        sell_hub: hub,
      });
      setAddPlanTarget(null);
      pushToast("已加入制造列表", label, "success");
    } catch (err) {
      pushToast("加入制造列表失败", String(err), "error");
    }
  };

  const copyRowTsv = (row: MfgRow) => {
    const parts = [
      String(row.type_id),
      row.zh_name || "",
      row.en_name || "",
      row.buy_price !== null ? String(row.buy_price) : DASH,
      row.sell_price !== null ? String(row.sell_price) : DASH,
      row.cost_per_unit !== null ? String(row.cost_per_unit) : DASH,
      row.profit_per_unit !== null ? String(row.profit_per_unit) : DASH,
      fmtNum(row.runs_per_day, 2),
      row.daily_order_count !== null ? String(row.daily_order_count) : DASH,
      row.daily_volume !== null ? String(row.daily_volume) : DASH,
      row.status_text || "",
      row.margin_pct !== null ? `${row.margin_pct.toFixed(1)}%` : DASH,
    ];
    void copyToClipboard(parts.join("\t"));
    pushToast("已复制整行", row.zh_name || row.en_name, "success");
  };

  /** 精确 12 列（1:1 对齐 manufacturable_items_bridge.py::_MFG_BCOLS + _MFG_MCOLS）。 */
  const columns = useMemo<ColumnDef<MfgRow, unknown>[]>(
    () => [
      {
        header: "图标",
        id: "icon",
        size: 38,
        enableSorting: false,
        enableHiding: false,
        meta: { align: "center" },
        cell: (c) => {
          const r = c.row.original;
          return r.icon_url ? (
            <img
              src={r.icon_url}
              alt=""
              width={18}
              height={18}
              loading="lazy"
              className="w-[18px] h-[18px] object-contain mx-auto"
              onError={(e) => {
                (e.currentTarget as HTMLImageElement).style.visibility = "hidden";
              }}
            />
          ) : null;
        },
      },
      { header: "中文名", accessorKey: "zh_name", size: 150, meta: { stretch: true } },
      {
        header: "English",
        accessorKey: "en_name",
        size: 155,
        cell: (c) => <span className="text-[var(--text-secondary)]">{String(c.getValue() || "")}</span>,
      },
      {
        header: `买价（${hub}）`,
        accessorKey: "buy_price",
        size: 98,
        meta: { numeric: true },
        cell: (c) => (c.getValue() !== null && c.getValue() !== undefined ? fmtNum(Number(c.getValue()), 2) : DASH),
      },
      {
        header: `卖价（${hub}）`,
        accessorKey: "sell_price",
        size: 98,
        meta: { numeric: true },
        cell: (c) => (c.getValue() !== null && c.getValue() !== undefined ? fmtNum(Number(c.getValue()), 2) : DASH),
      },
      {
        header: "成本",
        accessorKey: "cost_per_unit",
        size: 102,
        meta: { numeric: true },
        cell: (c) => (c.getValue() !== null && c.getValue() !== undefined ? fmtNum(Number(c.getValue()), 2) : DASH),
      },
      {
        header: "利润/件",
        accessorKey: "profit_per_unit",
        size: 102,
        meta: { numeric: true },
        cell: (c) => {
          const raw = c.getValue();
          if (raw === null || raw === undefined) return <span className="text-[var(--text-secondary)]">{DASH}</span>;
          const v = Number(raw);
          return <span className={v > 0 ? "text-[var(--accent-green)]" : v < 0 ? "text-[var(--accent-red)]" : ""}>{fmtNum(v, 2)}</span>;
        },
      },
      {
        header: "产能/天",
        accessorKey: "runs_per_day",
        size: 72,
        meta: { numeric: true },
        cell: (c) => fmtNum(Number(c.getValue() ?? 0), 2),
      },
      {
        header: "日订单量(Jita)",
        accessorKey: "daily_order_count",
        size: 100,
        meta: { numeric: true },
        cell: (c) => (c.getValue() !== null && c.getValue() !== undefined ? fmtNum(Number(c.getValue()), 1) : DASH),
      },
      {
        header: "日成交量(Jita)",
        accessorKey: "daily_volume",
        size: 100,
        meta: { numeric: true },
        cell: (c) => (c.getValue() !== null && c.getValue() !== undefined ? fmtNum(Number(c.getValue()), 1) : DASH),
      },
      {
        header: "状态",
        accessorKey: "status_text",
        size: 92,
        cell: (c) => {
          const txt = String(c.getValue() || "");
          if (!txt) return <span className="text-[var(--text-secondary)]">{DASH}</span>;
          return <RhineBadge tone="yellow">{txt}</RhineBadge>;
        },
      },
      {
        header: "利润率%",
        accessorKey: "margin_pct",
        size: 76,
        meta: { numeric: true },
        cell: (c) => {
          const raw = c.getValue();
          if (raw === null || raw === undefined) return <span className="text-[var(--text-secondary)]">{DASH}</span>;
          const v = Number(raw);
          return <span className={v > 0 ? "text-[var(--accent-green)]" : v < 0 ? "text-[var(--accent-red)]" : ""}>{v.toFixed(1)}%</span>;
        },
      },
    ],
    [hub]
  );

  const statusText = useMemo(() => {
    const head =
      rows.length === totalMatched
        ? `共 ${totalMatched} 条`
        : `共 ${totalMatched} 条，筛选显示 ${rows.length} 条`;
    let tail = loading ? " | 计算评分中..." : " | 评分已计算";
    if (historyMissing) tail += " | 市场历史为空：请点右上角「更新价格」";
    else if (historyStale) tail += " | 本地历史已过期（近 7 天无记录）：请点右上角「更新价格」";
    return head + tail;
  }, [rows.length, totalMatched, loading, historyMissing, historyStale]);

  const emptyText = useMemo(() => {
    if (loading) return "正在加载可制造物品并计算评分...";
    if (selectedTreeId !== null && selectedTreeName) {
      return `「${selectedTreeName}」在当前类别下没有可制造物品`;
    }
    return "没有数据";
  }, [loading, selectedTreeId, selectedTreeName]);

  const adviceDialogProps = {
    open: Boolean(adviceTarget),
    onOpenChange: (o: boolean) => {
      if (!o) setAdviceTarget(null);
    },
    onAskAi: (prompt: string) => dispatchAskAiFromToolWindow(prompt),
    typeId: adviceTarget?.typeId ?? 0,
    itemName: adviceTarget?.name ?? "",
    region: hub,
  };

  return (
    <div className="flex flex-col w-full h-screen p-1.5 gap-1 bg-[var(--bg-dark)] text-[var(--text-primary)]">
      {/* 1. 单行自适应折行工具栏 + 右侧固定置顶复选框 */}
      <div className="flex items-start gap-2 shrink-0 px-1 py-1">
        <img src="/assets/app.png" alt="" className="w-4 h-4 object-contain shrink-0 mt-1" draggable={false} />
        <RhineButton variant="primary" size="compact" disabled={loading} onClick={() => void loadManufacturable()}>
          刷新计算
        </RhineButton>

        <div className="flex-1 flex items-center gap-2 flex-wrap text-[11px]">
          <RhineSearchField
            value={search}
            onChange={setSearch}
            onSubmit={() => void loadManufacturable()}
            placeholder="搜索物品名称 / ID…"
            className="w-[172px]"
          />

          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <span>类别:</span>
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)]"
            >
              {categories.map((c) => (
                <option key={c.key} value={c.key}>
                  {c.label}
                </option>
              ))}
            </select>
          </label>

          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <span>库存/状态:</span>
            <select
              value={stockFilter}
              onChange={(e) => setStockFilter(e.target.value)}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)]"
            >
              {stockFilters.map((c) => (
                <option key={c.key} value={c.key}>
                  {c.label}
                </option>
              ))}
            </select>
          </label>

          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <span>日销量:</span>
            <select
              value={salesFilter}
              onChange={(e) => setSalesFilter(e.target.value)}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)]"
            >
              {salesFilters.map((c) => (
                <option key={c.key} value={c.key}>
                  {c.label}
                </option>
              ))}
            </select>
          </label>

          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <span>利润率 ≥</span>
            <input
              type="text"
              value={minMarginText}
              onChange={(e) => setMinMarginText(e.target.value)}
              placeholder="不限"
              className="w-12 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
            />
            <span>%</span>
          </label>

          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <span>中心:</span>
            <select
              value={hub}
              onChange={(e) => setHub(e.target.value)}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)]"
            >
              {TRADE_HUBS.map((h) => (
                <option key={h.name} value={h.name}>
                  {h.name}
                </option>
              ))}
            </select>
          </label>

          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <span>人物:</span>
            <select
              value={charName}
              onChange={(e) => setCharName(e.target.value)}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)]"
            >
              {charNames.map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>

          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <span>设施税:</span>
            <input
              type="number"
              min={0}
              max={100}
              step={0.1}
              value={tax}
              onChange={(e) => setTax(Math.max(0, Math.min(100, Number(e.target.value) || 0)))}
              className="w-14 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 text-[var(--text-primary)] text-right outline-none focus:border-[var(--primary)]"
            />
          </label>

          <RhineButton size="compact" onClick={() => setScoreParamsOpen(true)}>
            评分参数
          </RhineButton>
          <RhineButton
            size="compact"
            icon="star"
            onClick={() =>
              dispatchAskAiFromToolWindow(
                `请结合可制造物品浏览器当前筛选结果（中心 ${hub}，设施税 ${tax}%，匹配 ${totalMatched} 项，当前展示 ${rows.length} 项${
                  selectedTreeName ? `，分类「${selectedTreeName}」` : ""
                }），帮我做组合选品并输出建单提案。`
              )
            }
          >
            AI 组合选品建单
          </RhineButton>
        </div>

        <select
          aria-label="材料定价口径"
          title="切换材料定价口径（智能分级 / 直接扫货卖单 / 全买单）"
          value={priceTypeMat}
          onChange={(e) => setPriceTypeMat(e.target.value as "tiered" | "sell" | "buy")}
          className="h-6 px-1.5 text-[11px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
        >
          <option value="tiered">智能分级</option>
          <option value="sell">卖单(扫货)</option>
          <option value="buy">全买单</option>
        </select>
        <WindowPinButton pinned={onTop} onToggle={() => void toggleTop(!onTop)} />
      </div>

      {/* 2. 3px 进度条 */}
      <div className="w-full h-[3px] shrink-0 bg-[var(--bg-surface)] overflow-hidden">
        {loading && <div className="w-1/2 h-full bg-[var(--primary)] animate-pulse" />}
      </div>

      {/* 3. 左树 + 右 12 列评分表 */}
      <div className="flex-1 min-h-0">
        <RhineSplitView
          direction="horizontal"
          initialRatio={0.14}
          minFirstPx={120}
          maxFirstPx={280}
          persistKey="mfg_browser_split"
          first={
            <div className="w-full h-full bg-[var(--bg-surface)] border border-[var(--border)] flex flex-col min-h-0">
              <div className="flex items-center justify-between px-2 py-1 border-b border-[var(--border)] shrink-0">
                <span className="text-[11px] font-semibold text-[var(--text-primary)]">分类树</span>
                <button
                  type="button"
                  onClick={() => {
                    setSelectedTreeId(null);
                    setSelectedTreeName("");
                  }}
                  className={`text-[11px] cursor-pointer ${
                    selectedTreeId !== null ? "text-[var(--primary)] hover:underline" : "text-[var(--text-secondary)]"
                  }`}
                >
                  全部
                </button>
              </div>
              <div className="flex-1 min-h-0 overflow-y-auto py-0.5">
                {visibleTreeRows.map((node) => {
                  const selected = selectedTreeId === node.id;
                  return (
                    <div
                      key={node.id}
                      className={`flex items-center h-[22px] pr-1.5 text-[11px] cursor-pointer select-none ${
                        selected
                          ? "bg-[var(--row-selected-bg)] text-[var(--text-bright)] border-l-2 border-[var(--primary)]"
                          : node.empty
                          ? "text-[var(--text-secondary)]/60 hover:bg-[var(--row-hover-bg)]"
                          : "text-[var(--text-primary)] hover:bg-[var(--row-hover-bg)]"
                      }`}
                    >
                      <button
                        type="button"
                        className="w-4 h-full flex items-center justify-center shrink-0 text-[var(--text-secondary)] cursor-pointer"
                        onClick={(e) => {
                          e.stopPropagation();
                          if (node.hasChildren) {
                            setExpandedIds((prev) => {
                              const next = new Set(prev);
                              if (next.has(node.id)) next.delete(node.id);
                              else next.add(node.id);
                              return next;
                            });
                          }
                        }}
                      >
                        {node.hasChildren ? (node.expanded ? "▾" : "▸") : ""}
                      </button>
                      <div
                        className="flex-1 truncate"
                        style={{ paddingLeft: node.depth * 10 }}
                        title={`${node.name}${node.empty ? "（当前类别下无物品）" : ""}`}
                        onClick={() => {
                          setSelectedTreeId(node.id);
                          setSelectedTreeName(node.name);
                        }}
                      >
                        {node.name}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          }
          second={
            <div className="w-full h-full border border-[var(--border)] bg-[var(--bg-dark)] overflow-hidden">
              <RhineDataTable
                data={rows}
                columns={columns}
                persistKey="win_manufacturable_v3"
                rowHeight={26}
                getRowId={(r) => String(r.type_id)}
                emptyText={emptyText}
                onRowDoubleClick={(row) => void openMaterials(row)}
                getContextMenu={(row) => {
                  const label = row.zh_name || row.en_name || String(row.type_id);
                  const bpName = row.blueprint_name || bpNameCache[row.type_id] || "";
                  return [
                    // 1. 复制名称
                    { label: `复制名称: ${label}`, onClick: () => void copyToClipboard(label) },
                    // 2. 复制蓝图名称
                    {
                      label: bpName ? `复制蓝图名称: ${bpName}` : "复制蓝图名称",
                      onClick: async () => {
                        const resolved = bpName || (await resolveBlueprintName(row.type_id));
                        if (!resolved) {
                          pushToast("无蓝图", "该物品没有制造蓝图", "info");
                          return;
                        }
                        const gameName = formatBlueprintGameName(resolved);
                        void copyToClipboard(gameName);
                        pushToast("已复制蓝图名称", gameName, "success");
                      },
                    },
                    // 3. 复制整行
                    { label: "复制整行", onClick: () => copyRowTsv(row) },
                    { separator: true, label: "" },
                    // 4. 制造核算明细
                    {
                      label: "制造核算明细",
                      disabled: Boolean(row.status && row.status !== "no_depth"),
                      onClick: () => setBreakdownTarget(row),
                    },
                    // 5. 挂单建议
                    {
                      label: "挂单建议",
                      onClick: () => {
                        const tid = row.type_id;
                        if (isDesktopEnv()) {
                          void openToolWindow(
                            `market-advice:${tid || "search"}`,
                            `/window/market-advice?typeId=${tid || ""}&itemName=${encodeURIComponent(label)}&region=${encodeURIComponent(hub)}`,
                            `挂单建议 — ${label || "选择物品"}`,
                            560,
                            460,
                            false
                          );
                        } else {
                          setAdviceTarget({ typeId: tid, name: label });
                        }
                      },
                    },
                    { separator: true, label: "" },
                    // 6. 加入制造列表
                    {
                      label: "加入制造列表",
                      onClick: () => setAddPlanTarget({ row, runs: 1, parallels: 1, me: bpMe, te: bpTe }),
                    },
                    { separator: true, label: "" },
                    // 7. 加入拷贝规划
                    { label: "加入拷贝规划", onClick: () => void addResearchPlan(row, "copying") },
                    // 8. 加入发明规划
                    { label: "加入发明规划", onClick: () => void addResearchPlan(row, "invention") },
                    // 9. 加入效率研究规划
                    { label: "加入效率研究规划", onClick: () => void addResearchPlan(row, "research_material") },
                    { separator: true, label: "" },
                    {
                      label: "多物品对比",
                      onClick: () => {
                        if (isDesktopEnv()) {
                          void openToolWindow(
                            "compare",
                            `/window/compare?items=${row.type_id}&mode=manufacturing&hub=${encodeURIComponent(hub)}`,
                            "批量对比",
                            1000,
                            620,
                            false
                          );
                        } else {
                          setCompareOpen(true);
                        }
                      },
                    },
                  ];
                }}
              />
            </div>
          }
        />
      </div>

      {/* 4. 底部细脚注状态行 */}
      <div className="h-[18px] shrink-0 px-2 text-right text-[11px] text-[var(--text-secondary)] truncate">
        {statusText}
      </div>

      {/* 弹窗集合 */}
      <ScoreParamsDialog
        open={scoreParamsOpen}
        onOpenChange={setScoreParamsOpen}
        onSaved={() => void loadManufacturable()}
      />

      <CompareItemsDialog open={compareOpen} onOpenChange={setCompareOpen} />

      <MarketAdviceDialog {...adviceDialogProps} />

      <RhineDialog
        open={Boolean(breakdownTarget)}
        onOpenChange={(o) => {
          if (!o) setBreakdownTarget(null);
        }}
        title="制造核算明细"
        subtitle={breakdownTarget ? breakdownTarget.zh_name || breakdownTarget.en_name : ""}
        width={420}
        footer={
          <RhineButton variant="primary" onClick={() => setBreakdownTarget(null)}>
            关闭
          </RhineButton>
        }
      >
        {breakdownTarget && (
          <pre className="text-[12px] font-mono whitespace-pre-wrap leading-relaxed text-[var(--text-primary)] bg-[var(--bg-surface)] p-3 border border-[var(--border)] rounded-[2px]">
            {formatBreakdownText(breakdownTarget)}
          </pre>
        )}
      </RhineDialog>

      <RhineDialog
        open={Boolean(materialsTarget)}
        onOpenChange={(o) => {
          if (!o) setMaterialsTarget(null);
        }}
        title="制造材料明细"
        subtitle={materialsTarget ? `${materialsTarget.row.zh_name || materialsTarget.row.en_name} (ME${bpMe} · ${hub})` : ""}
        width={620}
        footer={
          <RhineButton variant="primary" onClick={() => setMaterialsTarget(null)}>
            关闭
          </RhineButton>
        }
      >
        {materialsTarget?.loading ? (
          <div className="py-8 text-center text-[12px] text-[var(--text-secondary)]">正在加载材料明细...</div>
        ) : !materialsTarget?.mats.length ? (
          <div className="py-8 text-center text-[12px] text-[var(--text-secondary)]">该物品无制造材料数据</div>
        ) : (
          <table className="w-full text-[12px] border-collapse">
            <thead className="bg-[var(--bg-surface-light)] text-[var(--text-secondary)] text-[11px]">
              <tr>
                <th className="p-1.5 text-left">材料</th>
                <th className="p-1.5 text-right">数量</th>
                <th className="p-1.5 text-right">卖价小计</th>
                <th className="p-1.5 text-right">买价小计</th>
              </tr>
            </thead>
            <tbody>
              {materialsTarget.mats.map((m) => (
                <tr key={m.type_id} className="border-t border-[var(--border)]/40">
                  <td className="p-1.5">{m.name}</td>
                  <td className="p-1.5 text-right tabular-nums">{fmtNum(m.quantity, 0)}</td>
                  <td className="p-1.5 text-right tabular-nums">{fmtNum(m.sell_total, 2)}</td>
                  <td className="p-1.5 text-right tabular-nums">{fmtNum(m.buy_total, 2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </RhineDialog>

      <RhineDialog
        open={Boolean(addPlanTarget)}
        onOpenChange={(o) => {
          if (!o) setAddPlanTarget(null);
        }}
        title="加入制造列表"
        subtitle={addPlanTarget ? addPlanTarget.row.zh_name || addPlanTarget.row.en_name : ""}
        width={420}
        footer={
          <>
            <RhineButton onClick={() => setAddPlanTarget(null)}>取消</RhineButton>
            <RhineButton variant="primary" onClick={() => void submitAddPlan()}>
              确认加入
            </RhineButton>
          </>
        }
      >
        {addPlanTarget && (
          <div className="grid grid-cols-2 gap-3 text-[12px]">
            <label className="flex flex-col gap-1">
              <span className="text-[var(--text-secondary)]">流程数 (Runs)</span>
              <input
                type="number"
                min={1}
                value={addPlanTarget.runs}
                onChange={(e) => setAddPlanTarget({ ...addPlanTarget, runs: Math.max(1, Number(e.target.value) || 1) })}
                className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="text-[var(--text-secondary)]">并发线数 (Parallels)</span>
              <input
                type="number"
                min={1}
                value={addPlanTarget.parallels}
                onChange={(e) =>
                  setAddPlanTarget({ ...addPlanTarget, parallels: Math.max(1, Number(e.target.value) || 1) })
                }
                className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="text-[var(--text-secondary)]">蓝图 ME (0-10)</span>
              <input
                type="number"
                min={0}
                max={10}
                value={addPlanTarget.me}
                onChange={(e) =>
                  setAddPlanTarget({ ...addPlanTarget, me: Math.max(0, Math.min(10, Number(e.target.value) || 0)) })
                }
                className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="text-[var(--text-secondary)]">蓝图 TE (0-20)</span>
              <input
                type="number"
                min={0}
                max={20}
                value={addPlanTarget.te}
                onChange={(e) =>
                  setAddPlanTarget({ ...addPlanTarget, te: Math.max(0, Math.min(20, Number(e.target.value) || 0)) })
                }
                className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              />
            </label>
          </div>
        )}
      </RhineDialog>
    </div>
  );
};
