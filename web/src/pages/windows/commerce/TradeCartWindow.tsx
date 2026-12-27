/**
 * TradeCartWindow — 置顶交易执行小窗（M07 + M11 UI）。
 * - 顶部常驻 EN / ZH 复制语言开关（localStorage 持久化，默认 EN）
 * - 3 个轻标签：采购/配载、挂买单、挂卖单/清仓（含 ESI 滞销清仓与盈亏比 KPI）
 * - 配载模式展示货柜 m³ / 安全货值进度条、总跳数与 ISK/跳，支持一键复制 EVE Multibuy
 * - 每行提供 4 个独立微触点：[勾选划掉沉底] [复制名称] [复制数量] [复制四位有效数字价]
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { apiGet, apiSend, fmtNum } from "../../../lib/api";
import { copyToClipboard, getToolOnTop, setToolOnTop, subscribeDesktopReady } from "../../../lib/desktop";
import { RhineBadge, RhineButton, WindowPinButton } from "../../../components/ui/RhineControls";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { useShellStore } from "../../../stores/useShellStore";
import type { CartGroup, CartRow, CartSummary } from "./types";

type ExecTab = "procurement" | "buy_order" | "sell_order";
type CopyLang = "EN" | "ZH";

interface LiquidationItem {
  order_id: number;
  type_id: number;
  name: string;
  en_name: string;
  icon_url: string;
  my_price: number;
  volume_remain: number;
  age_days: number;
  best_buy: number;
  best_sell: number;
  cost_basis: number;
  breakeven_price: number;
  match_sell_price: number;
  match_sell_net_pnl: number;
  dump_buy_price: number;
  dump_buy_net_pnl: number;
  flags: string[];
}

interface LiquidationResp {
  character_name: string;
  needs_reauth: boolean;
  source: string;
  kpi: {
    period_days: number;
    realized_net_profit: number;
    avg_roi_pct: number;
    relist_fee_to_gross_pct: number;
    over_competitive_warning: boolean;
  };
  items: LiquidationItem[];
}

const COPY_LANG_KEY = "eve_trade_copy_lang";
const CARGO_LIMIT_DEFAULT = 62500;
const COLLATERAL_LIMIT_DEFAULT = 1_500_000_000;

export const TradeCartWindow: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const cartEventTick = useShellStore((s) => s.eventVersion.trade_cart_changed || 0);
  const prevCartTick = useRef(cartEventTick);

  const [tab, setTab] = useState<ExecTab>("procurement");
  const [copyLang, setCopyLang] = useState<CopyLang>(() => {
    const saved = window.localStorage.getItem(COPY_LANG_KEY);
    return saved === "ZH" ? "ZH" : "EN";
  });
  const [groups, setGroups] = useState<CartGroup[]>([]);
  const [summary, setSummary] = useState<CartSummary>({ count: 0, amount: 0, volume: 0, profit: 0 });
  const [onTop, setOnTop] = useState(false);
  const [loading, setLoading] = useState(false);
  const [flashKey, setFlashKey] = useState<string>("");
  const [liqData, setLiqData] = useState<LiquidationResp | null>(null);
  const [liqLoading, setLiqLoading] = useState(false);

  useEffect(() => {
    let active = true;
    const sync = () => {
      void getToolOnTop("trade-cart").then((val) => {
        if (active && typeof val === "boolean") setOnTop(val);
      });
    };
    sync();
    const unsub = subscribeDesktopReady(sync);
    return () => {
      active = false;
      unsub();
    };
  }, []);

  const loadCart = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiGet<{ groups: CartGroup[]; summary: CartSummary }>("/api/commerce/trade/cart");
      setGroups(res.groups || []);
      setSummary(res.summary || { count: 0, amount: 0, volume: 0, profit: 0 });
    } catch (err) {
      pushToast("加载执行单失败", String(err), "error");
    } finally {
      setLoading(false);
    }
  }, [pushToast]);

  const loadLiquidation = useCallback(async () => {
    setLiqLoading(true);
    try {
      const res = await apiGet<LiquidationResp>("/api/commerce/trade/liquidation?stale_days=7&period_days=30");
      setLiqData(res);
    } catch {
      setLiqData(null);
    } finally {
      setLiqLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadCart();
  }, [loadCart]);

  useEffect(() => {
    if (prevCartTick.current === cartEventTick) return;
    prevCartTick.current = cartEventTick;
    void loadCart();
  }, [cartEventTick, loadCart]);

  useEffect(() => {
    if (tab === "sell_order" && !liqData) void loadLiquidation();
  }, [tab, liqData, loadLiquidation]);

  const switchCopyLang = (next: CopyLang) => {
    setCopyLang(next);
    window.localStorage.setItem(COPY_LANG_KEY, next);
  };

  const flashCopy = (key: string, value: string, label: string) => {
    void copyToClipboard(value);
    setFlashKey(key);
    window.setTimeout(() => setFlashKey((cur) => (cur === key ? "" : cur)), 650);
    pushToast("已复制", `${label}: ${value}`, "success");
  };

  const tabRows = useMemo(() => {
    const flat: CartRow[] = [];
    for (const g of groups) {
      for (const r of g.rows) {
        const lt = r.list_type || "procurement";
        if (lt === tab) flat.push(r);
      }
    }
    // 已勾选沉底
    flat.sort((a, b) => Number(Boolean(a.checked || a.purchased)) - Number(Boolean(b.checked || b.purchased)));
    return flat;
  }, [groups, tab]);

  const tabMetrics = useMemo(() => {
    const active = tabRows.filter((r) => !(r.checked || r.purchased));
    const vol = active.reduce((s, r) => s + r.volume * r.qty, 0);
    const col = active.reduce((s, r) => s + (r.cost_basis || r.price_a) * r.qty, 0);
    const profit = active.reduce((s, r) => s + (r.net_profit ?? r.spread) * r.qty, 0);
    const jumps = active.reduce((m, r) => Math.max(m, r.jumps || 0), 0);
    const ipj = jumps > 0 ? profit / jumps : profit;
    return { vol, col, profit, jumps, ipj, count: tabRows.length };
  }, [tabRows]);

  const toggleRow = async (row: CartRow) => {
    const res = await apiSend<{ groups: CartGroup[]; summary: CartSummary }>("PATCH", "/api/commerce/trade/cart/items", {
      group_index: row.group_index,
      row_index: row.row_index,
      toggle_checked: true,
    });
    setGroups(res.groups || []);
    setSummary(res.summary || summary);
  };

  const removeRow = async (row: CartRow) => {
    const res = await apiSend<{ groups: CartGroup[]; summary: CartSummary }>(
      "DELETE",
      `/api/commerce/trade/cart/items?group_index=${row.group_index}&row_index=${row.row_index}`
    );
    setGroups(res.groups || []);
    setSummary(res.summary || summary);
  };

  const copyMultibuy = () => {
    const lines = tabRows
      .filter((r) => !(r.checked || r.purchased))
      .map((r) => `${copyLang === "EN" && r.en_name ? r.en_name : r.name}\t${r.qty}`);
    if (lines.length === 0) {
      pushToast("无未完成项", "没有可复制的条目", "info");
      return;
    }
    void copyToClipboard(lines.join("\n"));
    pushToast("已复制 Multibuy", `共 ${lines.length} 行 (${copyLang})`, "success");
  };

  const volPct = Math.min(100, (tabMetrics.vol / CARGO_LIMIT_DEFAULT) * 100);
  const colPct = Math.min(100, (tabMetrics.col / COLLATERAL_LIMIT_DEFAULT) * 100);

  return (
    <div className="flex flex-col w-full h-screen p-2.5 gap-2 bg-[var(--bg-dark)] text-[var(--text-primary)]">
      {/* 顶栏 */}
      <div className="flex items-center justify-between gap-2 shrink-0 flex-wrap">
        <div className="flex items-center gap-2">
          <h1 className="text-[13px] font-semibold">置顶交易执行小窗</h1>
          <div className="inline-flex border border-[var(--border)] rounded-[2px] overflow-hidden text-[11px]">
            <button
              type="button"
              onClick={() => switchCopyLang("EN")}
              className={`px-2 py-0.5 cursor-pointer ${
                copyLang === "EN" ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold" : "text-[var(--text-secondary)]"
              }`}
            >
              EN (欧服推荐)
            </button>
            <button
              type="button"
              onClick={() => switchCopyLang("ZH")}
              className={`px-2 py-0.5 cursor-pointer ${
                copyLang === "ZH" ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold" : "text-[var(--text-secondary)]"
              }`}
            >
              ZH
            </button>
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          <RhineButton size="compact" onClick={copyMultibuy}>
            一键 Multibuy
          </RhineButton>
          <RhineButton size="compact" onClick={() => void loadCart()} disabled={loading}>
            刷新
          </RhineButton>
          <WindowPinButton pinned={onTop} onToggle={() => { setOnTop((v) => { void setToolOnTop("trade-cart", !v); return !v; }); }} />
        </div>
      </div>

      {/* 3 个轻标签 */}
      <div className="flex items-center gap-1 shrink-0 border-b border-[var(--border)] pb-1">
        {(
          [
            ["procurement", "采购/配载"],
            ["buy_order", "挂买单"],
            ["sell_order", "挂卖单/清仓"],
          ] as const
        ).map(([k, label]) => (
          <button
            key={k}
            type="button"
            onClick={() => setTab(k)}
            className={`px-3 py-1 text-[12px] rounded-[2px] cursor-pointer ${
              tab === k
                ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                : "text-[var(--text-secondary)] hover:bg-[var(--row-hover-bg)]"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {/* 配载进度条 */}
      {tab === "procurement" && (
        <div className="grid grid-cols-3 gap-2 p-2 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] text-[11px] shrink-0 tabular-nums">
          <div>
            <div className="flex justify-between mb-1">
              <span className="text-[var(--text-secondary)]">货柜 m³</span>
              <span>{fmtNum(tabMetrics.vol, 0)} / {fmtNum(CARGO_LIMIT_DEFAULT, 0)}</span>
            </div>
            <div className="h-1.5 bg-[var(--bg-dark)] rounded-[1px] overflow-hidden">
              <div className="h-full bg-[var(--accent-cyan)]" style={{ width: `${volPct}%` }} />
            </div>
          </div>
          <div>
            <div className="flex justify-between mb-1">
              <span className="text-[var(--text-secondary)]">安全货值</span>
              <span>{fmtNum(tabMetrics.col / 1_000_000, 0)}M / 1,500M</span>
            </div>
            <div className="h-1.5 bg-[var(--bg-dark)] rounded-[1px] overflow-hidden">
              <div className={`h-full ${colPct > 90 ? "bg-[var(--accent-red)]" : "bg-[var(--accent-green)]"}`} style={{ width: `${colPct}%` }} />
            </div>
          </div>
          <div className="flex flex-col justify-center items-end">
            <div className="text-[var(--text-secondary)]">{tabMetrics.jumps} 跳 · 净利 {fmtNum(tabMetrics.profit, 0)}</div>
            <div className="font-semibold text-[var(--accent-cyan)]">ISK/跳 {fmtNum(tabMetrics.ipj, 0)}</div>
          </div>
        </div>
      )}

      {/* 执行列表 */}
      <div className="flex-1 min-h-0 overflow-auto space-y-1.5">
        {tabRows.length === 0 && tab !== "sell_order" ? (
          <div className="p-6 text-center text-[12px] text-[var(--text-secondary)] border border-[var(--border)] rounded-[2px]">
            当前分类暂无待执行条目
          </div>
        ) : (
          tabRows.map((row) => {
            const done = Boolean(row.checked || row.purchased);
            const copyName = copyLang === "EN" && row.en_name ? row.en_name : row.name;
            const targetP = row.target_price || row.price_a;
            const rk = `${row.group_index}-${row.row_index}-${row.type_id}`;
            return (
              <div
                key={rk}
                className={`flex items-center gap-2 px-2 py-1.5 border border-[var(--border)]/60 rounded-[2px] bg-[var(--bg-surface)] text-[12px] ${
                  done ? "opacity-55" : ""
                }`}
              >
                <input type="checkbox" checked={done} onChange={() => void toggleRow(row)} className="cursor-pointer shrink-0" />
                <ItemIcon typeId={row.type_id} url={row.icon_url} size={22} />
                <button
                  type="button"
                  onClick={() => flashCopy(`${rk}-name`, copyName, "名称")}
                  className={`flex-1 min-w-0 text-left cursor-pointer px-1 rounded-[2px] hover:bg-[var(--row-hover-bg)] ${
                    flashKey === `${rk}-name` ? "bg-[var(--accent-green)]/25" : ""
                  }`}
                >
                  <div className={`truncate font-medium ${done ? "line-through" : ""}`}>{row.name}</div>
                  <div className="text-[10px] text-[var(--text-secondary)] truncate">{row.en_name}</div>
                </button>
                <button
                  type="button"
                  onClick={() => flashCopy(`${rk}-qty`, String(row.qty), "数量")}
                  className={`px-2 py-0.5 border border-[var(--border)] rounded-[2px] text-[11px] tabular-nums cursor-pointer hover:border-[var(--primary)] ${
                    flashKey === `${rk}-qty` ? "bg-[var(--accent-green)]/25" : ""
                  }`}
                >
                  ×{row.qty}
                </button>
                <button
                  type="button"
                  onClick={() => flashCopy(`${rk}-price`, String(targetP), "报价")}
                  className={`px-2 py-0.5 border border-[var(--border)] rounded-[2px] text-[11px] tabular-nums text-[var(--accent-orange)] cursor-pointer hover:border-[var(--accent-orange)] ${
                    flashKey === `${rk}-price` ? "bg-[var(--accent-green)]/25" : ""
                  }`}
                >
                  {fmtNum(targetP, 2)}
                </button>
                <button
                  type="button"
                  onClick={() => void removeRow(row)}
                  className="text-[11px] text-[var(--accent-red)] hover:underline cursor-pointer shrink-0"
                >
                  删
                </button>
              </div>
            );
          })
        )}

        {/* M11 滞销清仓与盈亏比面板 */}
        {tab === "sell_order" && (
          <div className="mt-2 border-t border-[var(--border)] pt-2 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[12px] font-semibold">ESI 滞销清仓雷达（近 30 日）</span>
              <RhineButton size="compact" onClick={() => void loadLiquidation()} disabled={liqLoading}>
                {liqLoading ? "扫描中…" : "重新扫描"}
              </RhineButton>
            </div>
            {liqData && (
              <>
                <div className="flex items-center gap-2 flex-wrap text-[11px] tabular-nums">
                  <RhineBadge tone={liqData.kpi.realized_net_profit >= 0 ? "green" : "red"}>
                    净利 {fmtNum(liqData.kpi.realized_net_profit, 0)}
                  </RhineBadge>
                  <RhineBadge tone="cyan">ROI {liqData.kpi.avg_roi_pct.toFixed(1)}%</RhineBadge>
                  <RhineBadge tone={liqData.kpi.over_competitive_warning ? "red" : "neutral"}>
                    改单费/毛利 {liqData.kpi.relist_fee_to_gross_pct.toFixed(1)}%
                  </RhineBadge>
                  {liqData.needs_reauth && <RhineBadge tone="yellow">部分 ESI 权限未授权，已降级</RhineBadge>}
                </div>
                {liqData.items.slice(0, 30).map((it) => (
                  <div
                    key={it.order_id}
                    className="p-2 border border-[var(--border)]/60 rounded-[2px] bg-[var(--bg-surface)] text-[11px] space-y-1"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5 min-w-0">
                        <ItemIcon typeId={it.type_id} url={it.icon_url} size={18} />
                        <span className="font-medium truncate">{it.name}</span>
                        <span className="text-[var(--text-secondary)]">×{it.volume_remain}</span>
                        {it.flags.map((f) => (
                          <RhineBadge key={f} tone={f === "underwater" ? "red" : "yellow"}>{f}</RhineBadge>
                        ))}
                      </div>
                      <span className="text-[var(--text-secondary)] tabular-nums">{it.age_days}天</span>
                    </div>
                    <div className="grid grid-cols-3 gap-1 tabular-nums">
                      <button
                        type="button"
                        onClick={() => flashCopy(`liq-${it.order_id}-be`, String(it.breakeven_price), "保本价")}
                        className="px-1.5 py-0.5 border border-[var(--border)] rounded-[2px] text-left cursor-pointer hover:border-[var(--primary)]"
                      >
                        保本: {fmtNum(it.breakeven_price, 2)}
                      </button>
                      <button
                        type="button"
                        onClick={() => flashCopy(`liq-${it.order_id}-ms`, String(it.match_sell_price), "贴卖一")}
                        className="px-1.5 py-0.5 border border-[var(--border)] rounded-[2px] text-left cursor-pointer hover:border-[var(--accent-orange)]"
                      >
                        贴卖一: {fmtNum(it.match_sell_price, 2)}
                      </button>
                      <button
                        type="button"
                        onClick={() => flashCopy(`liq-${it.order_id}-db`, String(it.dump_buy_price), "砸买一")}
                        className="px-1.5 py-0.5 border border-[var(--border)] rounded-[2px] text-left cursor-pointer hover:border-[var(--accent-red)]"
                      >
                        砸买一: {fmtNum(it.dump_buy_price, 2)}
                      </button>
                    </div>
                  </div>
                ))}
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
