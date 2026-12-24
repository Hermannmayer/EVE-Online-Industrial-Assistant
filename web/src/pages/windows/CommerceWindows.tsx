/**
 * 商贸域独立工具窗口集合：TradeCartWindow（贸易购物车）与 ManufacturableWindow（可制造物品浏览器）。
 */

import React, { useEffect, useMemo, useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard, setToolOnTop } from "../../lib/desktop";
import { RhineBadge, RhineButton, RhineCard, RhineSearchField } from "../../components/ui/RhineControls";
import { RhineDataTable } from "../../components/table/RhineDataTable";
import { useShellStore } from "../../stores/useShellStore";

interface CartRow {
  group_index: number;
  row_index: number;
  type_id: number;
  name: string;
  en_name: string;
  from_hub: string;
  from_mode: string;
  to_hub: string;
  to_mode: string;
  price_a: number;
  price_b: number;
  spread: number;
  volume: number;
  qty: number;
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
  const [onTop, setOnTop] = useState(true);
  const [loading, setLoading] = useState(false);
  const [ctxMenu, setCtxMenu] = useState<{ x: number; y: number; row: CartRow } | null>(null);

  const applyCart = (res: { groups?: CartGroup[]; summary?: CartSummary }) => {
    setGroups(res.groups || []);
    setSummary(res.summary || { count: 0, amount: 0, volume: 0, profit: 0 });
  };

  const loadCart = async () => {
    setLoading(true);
    try {
      const res = await apiGet<{ groups: CartGroup[]; summary: CartSummary }>("/api/commerce/trade/cart");
      applyCart(res);
    } catch (err) {
      pushToast("读取购物车失败", String(err), "error");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadCart();
  }, []);

  useEffect(() => {
    if (prevCartTick.current === cartEventTick) return;
    prevCartTick.current = cartEventTick;
    void loadCart();
  }, [cartEventTick]);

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

  const toggleTop = async () => {
    const next = !onTop;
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
      pushToast("清理完成", `已清理 ${res.removed_count ?? 0} 条已购项`, "success");
    } catch (err) {
      pushToast("清理失败", String(err), "error");
    }
  };

  return (
    <div className="flex flex-col w-full h-screen p-3 gap-3 bg-[var(--bg-dark)] text-[var(--text-primary)]">
      <div className="flex items-center justify-between gap-2 shrink-0 flex-wrap">
        <div className="flex items-center gap-2">
          <span className="inline-block w-2 h-2 bg-[var(--primary)]" />
          <h1 className="text-[14px] font-semibold">贸易购物车</h1>
          <RhineBadge tone="cyan">{summary.count} 项</RhineBadge>
        </div>
        <div className="flex items-center gap-1.5">
          <RhineButton size="compact" variant={onTop ? "primary" : "default"} onClick={() => void toggleTop()}>
            {onTop ? "已置顶" : "窗口置顶"}
          </RhineButton>
          <RhineButton size="compact" onClick={() => void loadCart()} disabled={loading}>
            刷新
          </RhineButton>
          <RhineButton size="compact" variant="danger" onClick={() => void clearPurchased()}>
            清理已购
          </RhineButton>
        </div>
      </div>

      <div className="flex-1 min-h-0 overflow-auto flex flex-col gap-3">
        {groups.length === 0 ? (
          <div className="flex-1 flex items-center justify-center border border-[var(--border)] rounded-[2px] text-[12px] text-[var(--text-secondary)]">
            购物车为空，可在「市场贸易」页右键或点击按钮加入套利条目
          </div>
        ) : (
          groups.map((grp) => (
            <RhineCard key={grp.key} title={grp.label} rhineFrame>
              <div className="text-[11px] text-[var(--text-secondary)] mb-2">{grp.summary}</div>
              <div className="border border-[var(--border)]/60 rounded-[2px] overflow-hidden">
                <table className="w-full text-[12px] border-collapse">
                  <thead className="bg-[var(--bg-surface-light)] text-[var(--text-secondary)] text-[11px]">
                    <tr>
                      <th className="p-1.5 w-10 text-center">已购</th>
                      <th className="p-1.5 text-left">物品（双击复制 / 右键菜单）</th>
                      <th className="p-1.5 text-right w-20">数量</th>
                      <th className="p-1.5 text-right w-24">单件价差</th>
                      <th className="p-1.5 text-right w-28">预计金额</th>
                      <th className="p-1.5 text-center w-28">操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {grp.rows.map((row) => (
                      <tr
                        key={`${grp.key}-${row.row_index}-${row.type_id}`}
                        className={`border-t border-[var(--border)]/40 hover:bg-[var(--bg-hover)]/40 ${row.purchased ? "opacity-55 line-through" : ""}`}
                        onDoubleClick={() => {
                          void copyToClipboard(row.name);
                          pushToast("已复制", row.name, "success");
                        }}
                        onContextMenu={(e) => {
                          e.preventDefault();
                          setCtxMenu({ x: e.clientX, y: e.clientY, row });
                        }}
                      >
                        <td className="p-1.5 text-center">
                          <input
                            type="checkbox"
                            checked={row.purchased}
                            onChange={() => void updateRow(row, { toggle_purchased: true })}
                            className="cursor-pointer"
                          />
                        </td>
                        <td className="p-1.5 truncate max-w-[240px]" title={row.en_name || row.name}>
                          {row.name}
                        </td>
                        <td className="p-1.5 text-right">
                          <input
                            type="number"
                            min={1}
                            defaultValue={row.qty}
                            key={`qty-${row.group_index}-${row.row_index}-${row.qty}`}
                            onBlur={(e) => {
                              const next = Math.max(1, Number(e.target.value) || 1);
                              if (next !== row.qty) void updateRow(row, { qty: next });
                            }}
                            onKeyDown={(e) => {
                              if (e.key === "Enter") {
                                (e.target as HTMLInputElement).blur();
                              }
                            }}
                            className="w-16 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums"
                          />
                        </td>
                        <td className="p-1.5 text-right tabular-nums text-[var(--accent-green)]">
                          {fmtIsk(row.spread, 2)}
                        </td>
                        <td className="p-1.5 text-right tabular-nums">
                          {fmtIsk(row.price_a * row.qty)}
                        </td>
                        <td className="p-1.5 text-center">
                          <div className="flex items-center justify-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => void updateRow(row, { toggle_purchased: true })}
                              className="text-[11px] text-[var(--primary)] hover:underline cursor-pointer"
                            >
                              {row.purchased ? "已购买" : "标记购买"}
                            </button>
                            <button
                              type="button"
                              onClick={() => void deleteRow(row)}
                              className="text-[11px] text-[var(--accent-red)] hover:underline cursor-pointer"
                            >
                              删除
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </RhineCard>
          ))
        )}
      </div>

      <div className="shrink-0 px-3 py-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] flex items-center justify-between text-[12px] tabular-nums">
        <div>
          总金额 <b className="text-[var(--text-bright)] ml-1">{fmtIsk(summary.amount)} ISK</b>
        </div>
        <div>
          总体积 <b className="text-[var(--accent-cyan)] ml-1">{fmtNum(summary.volume, 2)} m³</b>
        </div>
        <div>
          预计总利润 <b className="text-[var(--accent-green)] ml-1">{fmtIsk(summary.profit)} ISK</b>
        </div>
      </div>

      {ctxMenu && (
        <div
          className="fixed z-50 min-w-[140px] bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] shadow-xl py-1 text-[12px]"
          style={{ left: Math.min(ctxMenu.x, window.innerWidth - 150), top: Math.min(ctxMenu.y, window.innerHeight - 130) }}
          onMouseDown={(e) => e.stopPropagation()}
        >
          <button
            type="button"
            className="w-full px-3 py-1.5 text-left hover:bg-[var(--bg-hover)] cursor-pointer"
            onClick={() => {
              const name = ctxMenu.row.name;
              setCtxMenu(null);
              void copyToClipboard(name);
              pushToast("已复制名称", name, "success");
            }}
          >
            复制物品名称
          </button>
          <button
            type="button"
            className="w-full px-3 py-1.5 text-left hover:bg-[var(--bg-hover)] cursor-pointer"
            onClick={() => {
              const r = ctxMenu.row;
              setCtxMenu(null);
              void updateRow(r, { toggle_purchased: true });
            }}
          >
            {ctxMenu.row.purchased ? "取消已购标记" : "标记为已购买"}
          </button>
          <button
            type="button"
            className="w-full px-3 py-1.5 text-left text-[var(--accent-red)] hover:bg-[var(--bg-hover)] cursor-pointer"
            onClick={() => {
              const r = ctxMenu.row;
              setCtxMenu(null);
              void deleteRow(r);
            }}
          >
            从购物车移除
          </button>
        </div>
      )}
    </div>
  );
};

interface MarketItemRow {
  type_id: number;
  zh_name?: string;
  en_name?: string;
  name?: string;
  category?: string;
  sell_price?: number;
  buy_price?: number;
  volume?: number;
  me?: number;
  te?: number;
  runs?: number;
  is_copy?: boolean;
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
  const [onTop, setOnTop] = useState(true);
  const [mode, setMode] = useState<"market" | "blueprints">("market");
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [categories, setCategories] = useState<string[]>([]);
  const [bpFilter, setBpFilter] = useState<"all" | "bpo" | "bpc">("all");
  const [rows, setRows] = useState<MarketItemRow[]>([]);
  const [loading, setLoading] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      if (mode === "market") {
        const params = new URLSearchParams({ limit: "1500" });
        if (category) params.set("category", category);
        if (search.trim()) params.set("q", search.trim());
        const res = await apiGet<{ items: MarketItemRow[]; categories?: string[] }>(`/api/query/all-items?${params.toString()}`);
        setRows(res.items || []);
        if (res.categories && res.categories.length > 0) setCategories(res.categories);
      } else {
        const res = await apiGet<{ items: MarketItemRow[] }>("/api/inventory/blueprints?limit=1000");
        setRows(res.items || []);
      }
    } catch (err) {
      pushToast("加载物品清单失败", String(err), "error");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, [mode, category]);

  useEffect(() => {
    if (prevMfgTick.current === mfgEventTick) return;
    prevMfgTick.current = mfgEventTick;
    void load();
  }, [mfgEventTick]);

  useEffect(() => {
    if (prevSettingsTick.current === settingsTick) return;
    prevSettingsTick.current = settingsTick;
    void hydrate();
  }, [settingsTick, hydrate]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rows.filter((r) => {
      if (mode === "blueprints") {
        if (bpFilter === "bpo" && r.is_copy) return false;
        if (bpFilter === "bpc" && !r.is_copy) return false;
      }
      if (!q) return true;
      return `${r.zh_name ?? ""} ${r.en_name ?? ""} ${r.name ?? ""} ${r.type_id ?? ""}`.toLowerCase().includes(q);
    });
  }, [rows, search, bpFilter, mode]);

  const toggleTop = async () => {
    const next = !onTop;
    setOnTop(next);
    await setToolOnTop("manufacturable", next);
  };

  const marketColumns = useMemo<ColumnDef<MarketItemRow, unknown>[]>(
    () => [
      {
        header: "物品名称",
        id: "display_name",
        accessorFn: (r) => r.zh_name || r.name || r.en_name || String(r.type_id),
        size: 240,
      },
      { header: "分类", accessorKey: "category", size: 120 },
      { header: "Type ID", accessorKey: "type_id", size: 85 },
      { header: "卖单价", accessorKey: "sell_price", size: 115, cell: (c) => fmtIsk(c.getValue() as number, 2) },
      { header: "买单价", accessorKey: "buy_price", size: 115, cell: (c) => fmtIsk(c.getValue() as number, 2) },
      { header: "体积 (m³)", accessorKey: "volume", size: 85, cell: (c) => fmtNum(c.getValue() as number, 2) },
    ],
    []
  );

  const bpColumns = useMemo<ColumnDef<MarketItemRow, unknown>[]>(
    () => [
      { header: "蓝图名称", accessorKey: "name", size: 240 },
      { header: "Type ID", accessorKey: "type_id", size: 90 },
      { header: "类型", accessorKey: "is_copy", size: 70, cell: (c) => (c.getValue() ? "BPC" : "BPO") },
      { header: "ME", accessorKey: "me", size: 60 },
      { header: "TE", accessorKey: "te", size: 60 },
      { header: "流程数", accessorKey: "runs", size: 80 },
    ],
    []
  );

  return (
    <div className="flex flex-col w-full h-screen p-3 gap-3 bg-[var(--bg-dark)] text-[var(--text-primary)]">
      <div className="flex items-center justify-between gap-2 shrink-0 flex-wrap">
        <div className="flex items-center gap-2">
          <span className="inline-block w-2 h-2 bg-[var(--accent-orange)]" />
          <h1 className="text-[14px] font-semibold">可制造物品浏览器</h1>
          <RhineBadge tone="cyan">{filtered.length}</RhineBadge>
          <div className="flex items-center gap-1 ml-1">
            <RhineButton size="compact" variant={mode === "market" ? "primary" : "default"} onClick={() => setMode("market")}>
              全量物品
            </RhineButton>
            <RhineButton size="compact" variant={mode === "blueprints" ? "primary" : "default"} onClick={() => setMode("blueprints")}>
              我的蓝图
            </RhineButton>
          </div>
        </div>
        <div className="flex items-center gap-1.5 flex-wrap">
          <RhineSearchField
            value={search}
            onChange={setSearch}
            onSubmit={() => void load()}
            placeholder="搜索名称或 Type ID..."
            className="w-48"
          />
          {mode === "market" ? (
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] max-w-[150px]"
            >
              <option value="">全部分类</option>
              {categories.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          ) : (
            <select
              value={bpFilter}
              onChange={(e) => setBpFilter(e.target.value as typeof bpFilter)}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
            >
              <option value="all">全部</option>
              <option value="bpo">仅 BPO</option>
              <option value="bpc">仅 BPC</option>
            </select>
          )}
          <RhineButton size="compact" variant={onTop ? "primary" : "default"} onClick={() => void toggleTop()}>
            {onTop ? "已置顶" : "窗口置顶"}
          </RhineButton>
          <RhineButton size="compact" disabled={loading} onClick={() => void load()}>
            刷新
          </RhineButton>
        </div>
      </div>

      <RhineCard title={mode === "market" ? `可制造 / 市场物品 (${filtered.length})` : `蓝图资产 (${filtered.length})`} className="flex-1 min-h-0" rhineFrame>
        <RhineDataTable
          data={filtered}
          columns={mode === "market" ? marketColumns : bpColumns}
          persistKey={mode === "market" ? "win_manufacturable_items" : "win_manufacturable"}
          emptyText={loading ? "正在加载..." : "暂无符合条件的记录"}
          onRowDoubleClick={(row) => {
            const label = row.zh_name || row.name || row.en_name || String(row.type_id);
            void copyToClipboard(label);
            pushToast("已复制", label, "success");
          }}
          getContextMenu={(row) => {
            const label = row.zh_name || row.name || row.en_name || String(row.type_id);
            return [
              { label: "复制名称", onClick: () => void copyToClipboard(label) },
              { label: "复制 Type ID", onClick: () => void copyToClipboard(String(row.type_id)) },
              { separator: true, label: "" },
              {
                label: "加入贸易购物车",
                onClick: async () => {
                  try {
                    await apiSend("POST", "/api/commerce/trade/cart/items", {
                      type_id: row.type_id,
                      name: label,
                      src_region: "Jita",
                      dst_region: "Amarr",
                      buy_price: Number(row.buy_price ?? 0),
                      sell_price: Number(row.sell_price ?? 0),
                      volume: Number(row.volume ?? 0),
                      qty: 1,
                    });
                    pushToast("已加入购物车", label, "success");
                  } catch (err) {
                    pushToast("加入购物车失败", String(err), "error");
                  }
                },
              },
            ];
          }}
        />
      </RhineCard>
    </div>
  );
};
