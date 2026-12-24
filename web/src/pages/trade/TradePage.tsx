/**
 * 市场贸易套利页 TradePage：跨贸易中心买/卖侧自由组合、分类与盈利筛选、自动刷新与一键加入购物车。
 */

import React, { useEffect, useMemo, useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { copyToClipboard, openToolWindow } from "../../lib/desktop";
import { TRADE_HUBS } from "../../theme/tokens";
import { RhineBadge, RhineButton, RhineCard, RhineInput, RhineSearchField } from "../../components/ui/RhineControls";
import { RhineDataTable } from "../../components/table/RhineDataTable";
import { useShellStore } from "../../stores/useShellStore";

interface TradeRow {
  type_id: number;
  name: string;
  en_name?: string;
  category?: string;
  src_sell: number;
  dst_sell: number;
  src_price?: number;
  dst_price?: number;
  spread: number;
  margin_pct: number;
  volume: number;
}

export const TradePage: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const cartTick = useShellStore((s) => s.eventVersion.trade_cart_changed || 0);
  const pricesTick = useShellStore((s) => s.eventVersion.prices_updated || 0);
  const prevCartTick = useRef(cartTick);
  const prevPricesTick = useRef(pricesTick);
  const [srcRegion, setSrcRegion] = useState("Jita");
  const [dstRegion, setDstRegion] = useState("Amarr");
  const [fromSide, setFromSide] = useState<"sell" | "buy">("sell");
  const [toSide, setToSide] = useState<"sell" | "buy">("sell");
  const [minProfit, setMinProfit] = useState(0);
  const [minMargin, setMinMargin] = useState(0);
  const [hideUnprofitable, setHideUnprofitable] = useState(true);
  const [category, setCategory] = useState("");
  const [keyword, setKeyword] = useState("");
  const [rows, setRows] = useState<TradeRow[]>([]);
  const [fetchTimes, setFetchTimes] = useState<Record<string, string>>({});
  const [cartCount, setCartCount] = useState(0);
  const [loading, setLoading] = useState(false);

  const loadRank = async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams({
        src_region: srcRegion,
        dst_region: dstRegion,
        from_side: fromSide,
        to_side: toSide,
        min_profit: String(minProfit),
        hide_unprofitable: hideUnprofitable ? "true" : "false",
        limit: "300",
      });
      if (category.trim()) params.set("category", category.trim());
      if (keyword.trim()) params.set("q", keyword.trim());
      const res = await apiGet<{ items: TradeRow[]; fetch_times?: Record<string, string> }>(
        `/api/commerce/trade/rank?${params.toString()}`
      );
      setRows(res.items || []);
      setFetchTimes(res.fetch_times || {});
    } catch (err) {
      pushToast("计算价差失败", String(err), "error");
    } finally {
      setLoading(false);
    }
  };

  const loadCartCount = () => {
    void apiGet<{ summary?: { count?: number } }>("/api/commerce/trade/cart")
      .then((res) => setCartCount(Number(res.summary?.count ?? 0)))
      .catch(() => {});
  };

  useEffect(() => {
    void loadRank();
    loadCartCount();
  }, [srcRegion, dstRegion, fromSide, toSide, hideUnprofitable]);

  useEffect(() => {
    if (prevCartTick.current === cartTick) return;
    prevCartTick.current = cartTick;
    loadCartCount();
  }, [cartTick]);

  useEffect(() => {
    if (prevPricesTick.current === pricesTick) return;
    prevPricesTick.current = pricesTick;
    void loadRank();
  }, [pricesTick]);

  const categories = useMemo(() => {
    const s = new Set<string>();
    for (const r of rows) {
      if (r.category) s.add(r.category);
    }
    return Array.from(s).sort();
  }, [rows]);

  const filteredRows = useMemo(() => {
    const q = keyword.trim().toLowerCase();
    return rows.filter((r) => {
      if (minMargin > 0 && r.margin_pct < minMargin) return false;
      if (category && r.category !== category) return false;
      if (!q) return true;
      return `${r.name} ${r.en_name ?? ""} ${r.type_id}`.toLowerCase().includes(q);
    });
  }, [rows, keyword, minMargin, category]);

  const addToCart = async (row: TradeRow) => {
    try {
      const res = await apiSend<{ ok: boolean; message?: string; summary?: { count?: number } }>(
        "POST",
        "/api/commerce/trade/cart/items",
        {
          type_id: row.type_id,
          name: row.name,
          en_name: row.en_name || "",
          src_region: srcRegion,
          dst_region: dstRegion,
          from_mode: fromSide,
          to_mode: toSide,
          buy_price: row.src_price ?? row.src_sell,
          sell_price: row.dst_price ?? row.dst_sell,
          spread: row.spread,
          volume: row.volume,
          qty: 1,
        }
      );
      setCartCount(Number(res.summary?.count ?? cartCount));
      pushToast(res.ok ? "已加入购物车" : "未加入购物车", res.message || `${row.name} (${srcRegion}→${dstRegion})`, res.ok ? "success" : "warning");
    } catch (err) {
      pushToast("加入购物车失败", String(err), "error");
    }
  };

  const fromSideLabel = fromSide === "buy" ? "买价" : "卖价";
  const toSideLabel = toSide === "buy" ? "买价" : "卖价";

  const columns = useMemo<ColumnDef<TradeRow, unknown>[]>(
    () => [
      { header: "物品名称", accessorKey: "name", size: 210 },
      { header: "分类", accessorKey: "category", size: 100 },
      { header: `${srcRegion} ${fromSideLabel}`, accessorKey: "src_price", size: 115, cell: (c) => fmtIsk(Number(c.getValue() ?? c.row.original.src_sell ?? 0), 2) },
      { header: `${dstRegion} ${toSideLabel}`, accessorKey: "dst_price", size: 115, cell: (c) => fmtIsk(Number(c.getValue() ?? c.row.original.dst_sell ?? 0), 2) },
      {
        header: "单件价差",
        accessorKey: "spread",
        size: 115,
        cell: (c) => {
          const val = Number(c.getValue() ?? 0);
          return <span className={val >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>{fmtIsk(val, 2)}</span>;
        },
      },
      { header: "毛利率", accessorKey: "margin_pct", size: 85, cell: (c) => `${Number(c.getValue() ?? 0).toFixed(1)}%` },
      { header: "体积 (m³)", accessorKey: "volume", size: 85, cell: (c) => fmtNum(c.getValue() as number, 2) },
      {
        header: "操作",
        id: "actions",
        size: 95,
        enableSorting: false,
        cell: (c) => (
          <RhineButton
            size="compact"
            onClick={(e) => {
              e.stopPropagation();
              void addToCart(c.row.original);
            }}
          >
            + 购物车
          </RhineButton>
        ),
      },
    ],
    [srcRegion, dstRegion, fromSideLabel, toSideLabel]
  );

  const freshnessText = Object.entries(fetchTimes)
    .map(([hub, ts]) => `${hub}: ${ts || "无快照"}`)
    .join("  |  ");

  return (
    <div className="flex flex-col w-full h-full p-3 gap-2.5 min-h-0">
      <div className="flex items-center justify-between gap-2 flex-wrap shrink-0">
        <div className="flex items-center gap-1.5 flex-wrap">
          <select value={srcRegion} onChange={(e) => setSrcRegion(e.target.value)} className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]">
            {TRADE_HUBS.map((h) => <option key={h.name} value={h.name}>起点：{h.label}</option>)}
          </select>
          <select value={fromSide} onChange={(e) => setFromSide(e.target.value as "sell" | "buy")} className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-1 text-[12px]">
            <option value="sell">卖单买入</option>
            <option value="buy">买单收购</option>
          </select>
          <RhineButton size="compact" onClick={() => { const t = srcRegion; setSrcRegion(dstRegion); setDstRegion(t); }}>⇄</RhineButton>
          <select value={dstRegion} onChange={(e) => setDstRegion(e.target.value)} className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]">
            {TRADE_HUBS.map((h) => <option key={h.name} value={h.name}>终点：{h.label}</option>)}
          </select>
          <select value={toSide} onChange={(e) => setToSide(e.target.value as "sell" | "buy")} className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-1 text-[12px]">
            <option value="sell">挂卖单出</option>
            <option value="buy">直接砸买单</option>
          </select>
        </div>

        <RhineButton
          icon="sailboat"
          onClick={() => void openToolWindow("trade-cart", "/window/trade-cart", "贸易购物车 (置顶)", 760, 560, true)}
        >
          <span>贸易购物车</span>
          <RhineBadge tone="cyan" className="ml-1">{cartCount}</RhineBadge>
        </RhineButton>
      </div>

      <div className="flex items-end gap-2 flex-wrap shrink-0">
        <RhineInput label="最小价差" type="number" value={minProfit} onChange={(e) => setMinProfit(Number(e.target.value))} className="w-24" />
        <RhineInput label="最小毛利%" type="number" value={minMargin} onChange={(e) => setMinMargin(Number(e.target.value))} className="w-20" />
        <select
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] h-[28px]"
        >
          <option value="">全部分类</option>
          {categories.map((c) => (
            <option key={c} value={c}>{c}</option>
          ))}
        </select>
        <RhineSearchField value={keyword} onChange={setKeyword} onSubmit={() => void loadRank()} placeholder="筛选物品..." className="w-40" />
        <label className="flex items-center gap-1.5 text-[12px] pb-1 cursor-pointer select-none">
          <input type="checkbox" checked={hideUnprofitable} onChange={(e) => setHideUnprofitable(e.target.checked)} />
          <span>只看赚钱的</span>
        </label>
        <RhineButton variant="primary" disabled={loading} onClick={() => void loadRank()}>
          {loading ? "计算中..." : "刷新计算"}
        </RhineButton>
      </div>

      <RhineCard title={`跨区套利排行：${srcRegion}(${fromSideLabel}) → ${dstRegion}(${toSideLabel}) (${filteredRows.length}/${rows.length})`} className="flex-1 min-h-0" rhineFrame>
        <RhineDataTable
          data={filteredRows}
          columns={columns}
          persistKey="trade_rank_v2"
          emptyText="暂无符合条件的跨区价差快照"
          onRowDoubleClick={(row) => void addToCart(row)}
          getContextMenu={(row) => [
            { label: "加入贸易购物车", onClick: () => void addToCart(row) },
            { separator: true, label: "" },
            { label: "复制物品名称", onClick: () => void copyToClipboard(row.name) },
            { label: "复制 Type ID", onClick: () => void copyToClipboard(String(row.type_id)) },
          ]}
        />
      </RhineCard>

      {freshnessText && (
        <div className="shrink-0 px-2.5 py-1 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px] text-[var(--text-secondary)] truncate">
          行情快照时间：{freshnessText}
        </div>
      )}
    </div>
  );
};
