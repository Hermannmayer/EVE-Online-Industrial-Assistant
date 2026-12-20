/**
 * 市场贸易套利页 TradePage：跨贸易中心全品类价差排行、关键词/毛利率筛选与购物车即时反馈。
 */

import React, { useEffect, useMemo, useState } from "react";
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
  src_sell: number;
  dst_sell: number;
  spread: number;
  margin_pct: number;
  volume: number;
}

export const TradePage: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const [srcRegion, setSrcRegion] = useState("Jita");
  const [dstRegion, setDstRegion] = useState("Amarr");
  const [minProfit, setMinProfit] = useState(0);
  const [minMargin, setMinMargin] = useState(0);
  const [keyword, setKeyword] = useState("");
  const [rows, setRows] = useState<TradeRow[]>([]);
  const [cartCount, setCartCount] = useState(0);
  const [loading, setLoading] = useState(false);

  const loadRank = async () => {
    setLoading(true);
    try {
      const res = await apiGet<{ items: TradeRow[] }>(
        `/api/commerce/trade/rank?src_region=${encodeURIComponent(srcRegion)}&dst_region=${encodeURIComponent(dstRegion)}&min_profit=${minProfit}&limit=200`
      );
      setRows(res.items || []);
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
  }, []);

  const filteredRows = useMemo(() => {
    const q = keyword.trim().toLowerCase();
    return rows.filter((r) => {
      if (minMargin > 0 && r.margin_pct < minMargin) return false;
      if (!q) return true;
      return `${r.name} ${r.en_name ?? ""} ${r.type_id}`.toLowerCase().includes(q);
    });
  }, [rows, keyword, minMargin]);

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
          buy_price: row.src_sell,
          sell_price: row.dst_sell,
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

  const columns = useMemo<ColumnDef<TradeRow, unknown>[]>(
    () => [
      { header: "物品名称", accessorKey: "name", size: 220 },
      { header: `${srcRegion} 卖价`, accessorKey: "src_sell", size: 120, cell: (c) => fmtIsk(c.getValue() as number, 2) },
      { header: `${dstRegion} 卖价`, accessorKey: "dst_sell", size: 120, cell: (c) => fmtIsk(c.getValue() as number, 2) },
      { header: "单件价差", accessorKey: "spread", size: 120, cell: (c) => <span className="text-[var(--accent-green)]">{fmtIsk(c.getValue() as number, 2)}</span> },
      { header: "毛利率", accessorKey: "margin_pct", size: 90, cell: (c) => `${Number(c.getValue() ?? 0).toFixed(1)}%` },
      { header: "体积 (m³)", accessorKey: "volume", size: 90, cell: (c) => fmtNum(c.getValue() as number, 2) },
    ],
    [srcRegion, dstRegion]
  );

  return (
    <div className="flex flex-col w-full h-full p-3 gap-3 min-h-0">
      <div className="flex items-center justify-between gap-2 flex-wrap shrink-0">
        <div className="flex items-center gap-2 flex-wrap">
          <select value={srcRegion} onChange={(e) => setSrcRegion(e.target.value)} className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]">
            {TRADE_HUBS.map((h) => <option key={h.name} value={h.name}>起点：{h.label}</option>)}
          </select>
          <RhineButton size="compact" onClick={() => { const t = srcRegion; setSrcRegion(dstRegion); setDstRegion(t); }}>⇄</RhineButton>
          <select value={dstRegion} onChange={(e) => setDstRegion(e.target.value)} className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]">
            {TRADE_HUBS.map((h) => <option key={h.name} value={h.name}>终点：{h.label}</option>)}
          </select>
          <RhineInput label="最小价差" type="number" value={minProfit} onChange={(e) => setMinProfit(Number(e.target.value))} className="w-24" />
          <RhineInput label="最小毛利%" type="number" value={minMargin} onChange={(e) => setMinMargin(Number(e.target.value))} className="w-20" />
          <RhineSearchField value={keyword} onChange={setKeyword} placeholder="筛选物品..." className="w-40" />
          <RhineButton variant="primary" disabled={loading} onClick={() => void loadRank()}>
            {loading ? "计算中..." : "开始计算"}
          </RhineButton>
        </div>
        <RhineButton
          icon="sailboat"
          onClick={() => void openToolWindow("trade-cart", "/window/trade-cart", "贸易购物车 (置顶)", 760, 560, true)}
        >
          <span>贸易购物车</span>
          <RhineBadge tone="cyan" className="ml-1">{cartCount}</RhineBadge>
        </RhineButton>
      </div>

      <RhineCard title={`跨区套利排行：${srcRegion} → ${dstRegion} (${filteredRows.length}/${rows.length})`} className="flex-1 min-h-0" rhineFrame>
        <RhineDataTable
          data={filteredRows}
          columns={columns}
          persistKey="trade_rank"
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
    </div>
  );
};
