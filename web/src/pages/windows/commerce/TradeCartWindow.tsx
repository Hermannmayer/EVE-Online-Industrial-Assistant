/**
 * TradeCartWindow — 交易购物车（四档业务彻底隔离 + 按航线/空间站独立分组卡片）。
 * 分区：
 * - hauling_buy: 跑商·直买扫货
 * - hauling_order: 跑商·挂单蹲收
 * - station_buy: 蹲站·挂买单
 * - station_sell: 蹲站·挂卖/清仓（含 ESI 滞销清仓与盈亏比 KPI）
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { apiGet, apiSend, fmtEvePrice, fmtNum } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import { safeStorageGet, safeStorageSet } from "../../../lib/safeStorage";
import { RhineBadge, RhineButton } from "../../../components/ui/RhineControls";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { useShellStore } from "../../../stores/useShellStore";
import i18n from "../../../i18n";
import type { CartGroup, CartRow, CartSummary } from "./types";

type CartTab = "hauling_buy" | "hauling_order" | "station_buy" | "station_sell";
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

const CART_TABS: Array<{ key: CartTab; label: string }> = [
  { key: "hauling_buy", label: "跑商·直买扫货" },
  { key: "hauling_order", label: "跑商·挂单蹲收" },
  { key: "station_buy", label: "蹲站·挂买单" },
  { key: "station_sell", label: "蹲站·挂卖/清仓" },
];

function normalizeListType(raw?: string): CartTab {
  if (raw === "hauling_order") return "hauling_order";
  if (raw === "station_buy" || raw === "buy_order") return "station_buy";
  if (raw === "station_sell" || raw === "sell_order") return "station_sell";
  return "hauling_buy";
}

export const TradeCartWindow: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const cartEventTick = useShellStore((s) => s.eventVersion.trade_cart_changed || 0);
  const prevCartTick = useRef(cartEventTick);

  const [tab, setTab] = useState<CartTab>("hauling_buy");
  const [copyLang, setCopyLang] = useState<CopyLang>(() => {
    const saved = safeStorageGet(COPY_LANG_KEY);
    if (saved === "ZH" || saved === "EN") return saved;
    return i18n.language.toLowerCase().startsWith("en") ? "EN" : "ZH";
  });
  const [groups, setGroups] = useState<CartGroup[]>([]);
  const [summary, setSummary] = useState<CartSummary>({ count: 0, amount: 0, volume: 0, profit: 0 });
  const [loading, setLoading] = useState(false);
  const [verifyingGroupKey, setVerifyingGroupKey] = useState<string>("");
  const [flashKey, setFlashKey] = useState<string>("");
  const [liqData, setLiqData] = useState<LiquidationResp | null>(null);
  const [liqLoading, setLiqLoading] = useState(false);

  const loadCart = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiGet<{ groups: CartGroup[]; summary: CartSummary }>("/api/commerce/trade/cart");
      setGroups(res.groups || []);
      setSummary(res.summary || { count: 0, amount: 0, volume: 0, profit: 0 });
    } catch (err) {
      pushToast("加载交易购物车失败", String(err), "error");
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
    if (tab === "station_sell" && !liqData) void loadLiquidation();
  }, [tab, liqData, loadLiquidation]);

  const switchCopyLang = (next: CopyLang) => {
    setCopyLang(next);
    safeStorageSet(COPY_LANG_KEY, next);
  };

  const flashCopy = (key: string, value: string, label: string) => {
    void copyToClipboard(value);
    setFlashKey(key);
    window.setTimeout(() => setFlashKey((cur) => (cur === key ? "" : cur)), 650);
    pushToast("已复制", `${label}: ${value}`, "success");
  };

  const tabCounts = useMemo(() => {
    const counts: Record<CartTab, number> = {
      hauling_buy: 0,
      hauling_order: 0,
      station_buy: 0,
      station_sell: 0,
    };
    for (const g of groups) {
      for (const r of g.rows) {
        if (r.checked || r.purchased) continue;
        counts[normalizeListType(r.list_type)] += 1;
      }
    }
    return counts;
  }, [groups]);

  // 当前标签下按航线/站点独立分组（已勾选沉底）
  const scopedGroups = useMemo(() => {
    const out: Array<{
      key: string;
      label: string;
      fromHub: string;
      toHub: string;
      rows: CartRow[];
      vol: number;
      col: number;
      profit: number;
      jumps: number;
      ipj: number;
    }> = [];
    for (const g of groups) {
      const matched = g.rows.filter((r) => normalizeListType(r.list_type) === tab);
      if (matched.length === 0) continue;
      matched.sort((a, b) => Number(Boolean(a.checked || a.purchased)) - Number(Boolean(b.checked || b.purchased)));
      const active = matched.filter((r) => !(r.checked || r.purchased));
      const vol = active.reduce((s, r) => s + r.volume * r.qty, 0);
      const col = active.reduce((s, r) => s + (r.cost_basis || r.price_a) * r.qty, 0);
      const profit = active.reduce((s, r) => s + (r.net_profit ?? r.spread) * r.qty, 0);
      const jumps = active.reduce((m, r) => Math.max(m, r.jumps || 0), 0);
      const ipj = jumps > 0 ? profit / jumps : profit;
      out.push({
        key: g.key,
        label: g.label,
        fromHub: matched[0]!.from_hub,
        toHub: matched[0]!.to_hub,
        rows: matched,
        vol,
        col,
        profit,
        jumps,
        ipj,
      });
    }
    return out;
  }, [groups, tab]);

  const toggleRow = async (row: CartRow) => {
    try {
      const res = await apiSend<{ groups: CartGroup[]; summary: CartSummary }>("PATCH", "/api/commerce/trade/cart/items", {
        group_index: row.group_index,
        row_index: row.row_index,
        toggle_checked: true,
      });
      setGroups(res.groups || []);
      setSummary(res.summary || summary);
    } catch (err) {
      pushToast("更新勾选状态失败", String(err), "error");
    }
  };

  const removeRow = async (row: CartRow) => {
    try {
      const res = await apiSend<{ groups: CartGroup[]; summary: CartSummary }>(
        "DELETE",
        `/api/commerce/trade/cart/items?group_index=${row.group_index}&row_index=${row.row_index}`
      );
      setGroups(res.groups || []);
      setSummary(res.summary || summary);
    } catch (err) {
      pushToast("移除条目失败", String(err), "error");
    }
  };

  const clearGroup = async (fromHub: string, toHub: string) => {
    const label = `${fromHub}${tab.startsWith("hauling") ? ` → ${toHub}` : ""}`;
    try {
      const qs = new URLSearchParams({
        list_type: tab,
        from_hub: fromHub,
        to_hub: toHub,
      });
      const res = await apiSend<{ groups: CartGroup[]; summary: CartSummary }>(
        "DELETE",
        `/api/commerce/trade/cart/scope?${qs.toString()}`
      );
      setGroups(res.groups || []);
      setSummary(res.summary || summary);
      pushToast("已清空本组", label, "info");
    } catch (err) {
      pushToast("清空本组失败", String(err), "error");
    }
  };

  const verifyGroupDepth = async (
    groupKey: string,
    fromHub: string,
    toHub: string,
    rows: CartRow[]
  ) => {
    const eligibleRows = rows.filter((r) => !(r.checked || r.purchased));
    const activeRows = eligibleRows.slice(0, 20);
    if (eligibleRows.length > 20) {
      pushToast(
        i18n.t("common.table.copyTotal"),
        `${eligibleRows.length - 20}`,
        "info"
      );
    }
    if (activeRows.length === 0 || verifyingGroupKey) return;
    setVerifyingGroupKey(groupKey);
    try {
      const strategy = tab === "hauling_order" ? "slow_buy" : activeRows[0]?.to_mode === "buy" ? "instant_flip" : "hub_seeding";
      const byId = new Map<
        number,
        {
          type_id: number;
          max_executable_qty: number;
          weighted_buy_price: number;
          weighted_sell_price: number;
          verified_unit_profit: number;
        }
      >();
      const qtyBuckets = new Map<number, number[]>();
      for (const r of activeRows) {
        const q = Math.max(1, Math.round(r.qty));
        const list = qtyBuckets.get(q) || [];
        list.push(r.type_id);
        qtyBuckets.set(q, list);
      }
      for (const [bucketQty, typeIds] of qtyBuckets.entries()) {
        const res = await apiSend<{
          items: Array<{
            type_id: number;
            max_executable_qty: number;
            weighted_buy_price: number;
            weighted_sell_price: number;
            verified_unit_profit: number;
          }>;
        }>("POST", "/api/commerce/hauling/verify-depth", {
          src_region: fromHub,
          dst_region: toHub,
          strategy,
          target_qty: bucketQty,
          type_ids: typeIds,
          avoid_lowsec: true,
          avoid_gank_systems: true,
        });
        for (const x of res.items || []) byId.set(x.type_id, x);
      }
      for (const r of activeRows) {
        const v = byId.get(r.type_id);
        if (!v) continue;
        const nextQty = v.max_executable_qty > 0 ? Math.min(r.qty, v.max_executable_qty) : r.qty;
        const hasBothSides = v.weighted_buy_price > 0 && v.weighted_sell_price > 0;
        await apiSend("PATCH", "/api/commerce/trade/cart/items", {
          group_index: r.group_index,
          row_index: r.row_index,
          qty: nextQty,
          target_price: v.weighted_buy_price || r.price_a,
          cost_basis: v.weighted_buy_price || r.price_a,
          ...(hasBothSides ? { net_profit: v.verified_unit_profit } : {}),
        });
      }
      await loadCart();
      pushToast("核验完成", `已核验 ${fromHub} → ${toHub} 的 ${byId.size} 项实盘订单簿`, "success");
    } catch (err) {
      pushToast("核验失败", String(err), "error");
    } finally {
      setVerifyingGroupKey("");
    }
  };

  const copyGroupMultibuy = (rows: CartRow[], label: string) => {
    const lines = rows
      .filter((r) => !(r.checked || r.purchased))
      .map((r) => `${copyLang === "EN" && r.en_name ? r.en_name : r.name}\t${r.qty}`);
    if (lines.length === 0) {
      pushToast("无未完成项", "该组没有可复制的条目", "info");
      return;
    }
    void copyToClipboard(lines.join("\n"));
    pushToast("已复制本组 Multibuy", `${label} · ${lines.length} 行 (${copyLang})`, "success");
  };

  const isHaulingTab = tab === "hauling_buy" || tab === "hauling_order";

  return (
    <div className="flex flex-col w-full h-full p-2.5 gap-2 bg-[var(--bg-dark)] text-[var(--text-primary)]">
      {/* 顶栏 */}
      <div className="flex items-center justify-between gap-2 shrink-0 flex-wrap">
        <div className="flex items-center gap-2">
          <h1 className="text-[13px] font-semibold">交易购物车</h1>
          <div className="inline-flex border border-[var(--border)] rounded-[var(--radius-control)] overflow-hidden text-[11px]">
            <button
              type="button"
              onClick={() => switchCopyLang("EN")}
              className={`px-2.5 min-h-[24px] cursor-pointer transition-colors ${
                copyLang === "EN"
                  ? "bg-[var(--primary)]/15 text-[var(--primary)] font-semibold"
                  : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              }`}
            >
              {i18n.t("controls.copyLangEn", { defaultValue: "EN" })}
            </button>
            <button
              type="button"
              onClick={() => switchCopyLang("ZH")}
              className={`px-2.5 min-h-[24px] cursor-pointer transition-colors ${
                copyLang === "ZH"
                  ? "bg-[var(--primary)]/15 text-[var(--primary)] font-semibold"
                  : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              }`}
            >
              {i18n.t("controls.copyLangZh", { defaultValue: "ZH" })}
            </button>
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          <RhineButton size="compact" onClick={() => void loadCart()} disabled={loading}>
            刷新
          </RhineButton>
        </div>
      </div>

      {/* 4 档业务隔离标签 */}
      <div className="flex items-center gap-1 shrink-0 border-b border-[var(--border)] pb-1.5 flex-wrap">
        {CART_TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => setTab(t.key)}
            className={`px-3 py-1 text-[12px] rounded-[2px] cursor-pointer transition-colors ${
              tab === t.key
                ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                : "text-[var(--text-secondary)] bg-[var(--bg-surface)] hover:bg-[var(--row-hover-bg)]"
            }`}
          >
            {t.label}
            {tabCounts[t.key] > 0 && <span className="ml-1 opacity-85">({tabCounts[t.key]})</span>}
          </button>
        ))}
      </div>

      {/* 分组卡片列表 */}
      <div className="flex-1 min-h-0 overflow-auto space-y-2.5">
        {scopedGroups.length === 0 && tab !== "station_sell" ? (
          <div className="p-8 text-center text-[12px] text-[var(--text-secondary)] border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
            当前分区暂无待执行条目（不同业务线与航线已自动隔离）
          </div>
        ) : (
          scopedGroups.map((grp) => {
            const volPct = Math.min(100, (grp.vol / CARGO_LIMIT_DEFAULT) * 100);
            const colPct = Math.min(100, (grp.col / COLLATERAL_LIMIT_DEFAULT) * 100);
            return (
              <div
                key={grp.key}
                className="border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-hidden"
              >
                {/* 分组头部 */}
                <div className="flex items-center justify-between gap-2 px-2.5 py-1.5 bg-[var(--bg-surface-light)] border-b border-[var(--border)] flex-wrap">
                  <div className="flex items-center gap-2 text-[12px] font-semibold">
                    <span>{grp.label}</span>
                    <RhineBadge tone="cyan">{grp.rows.length} 项</RhineBadge>
                    {isHaulingTab && grp.jumps > 0 && <RhineBadge tone="neutral">{grp.jumps} 跳</RhineBadge>}
                  </div>
                  <div className="flex items-center gap-1.5">
                    {isHaulingTab && (
                      <RhineButton
                        size="compact"
                        disabled={verifyingGroupKey === grp.key}
                        onClick={() => void verifyGroupDepth(grp.key, grp.fromHub, grp.toHub, grp.rows)}
                      >
                        {verifyingGroupKey === grp.key ? "核验中…" : "核验实盘深度"}
                      </RhineButton>
                    )}
                    <RhineButton size="compact" onClick={() => copyGroupMultibuy(grp.rows, grp.label)}>
                      复制本组 Multibuy
                    </RhineButton>
                    <RhineButton size="compact" variant="danger" onClick={() => void clearGroup(grp.fromHub, grp.toHub)}>
                      清空本组
                    </RhineButton>
                  </div>
                </div>

                {/* 航线组进度条 */}
                {isHaulingTab && (
                  <div className="grid grid-cols-3 gap-2 px-2.5 py-1.5 border-b border-[var(--border)]/50 text-[11px] tabular-nums">
                    <div>
                      <div className="flex justify-between mb-0.5">
                        <span className="text-[var(--text-secondary)]">货柜 m³</span>
                        <span>{fmtNum(grp.vol, 0)} / {fmtNum(CARGO_LIMIT_DEFAULT, 0)}</span>
                      </div>
                      <div className="h-1 bg-[var(--bg-dark)] rounded-[1px] overflow-hidden">
                        <div className="h-full bg-[var(--accent-cyan)]" style={{ width: `${volPct}%` }} />
                      </div>
                    </div>
                    <div>
                      <div className="flex justify-between mb-0.5">
                        <span className="text-[var(--text-secondary)]">货值</span>
                        <span>{fmtNum(grp.col / 1_000_000, 0)}M / 1,500M</span>
                      </div>
                      <div className="h-1 bg-[var(--bg-dark)] rounded-[1px] overflow-hidden">
                        <div className={`h-full ${colPct > 90 ? "bg-[var(--accent-red)]" : "bg-[var(--accent-green)]"}`} style={{ width: `${colPct}%` }} />
                      </div>
                    </div>
                    <div className="flex flex-col justify-center items-end leading-tight">
                      <span className="text-[var(--accent-green)] font-semibold">净利 {fmtNum(grp.profit, 0)}</span>
                      <span className="text-[10px] text-[var(--accent-cyan)]">ISK/跳 {fmtNum(grp.ipj, 0)}</span>
                    </div>
                  </div>
                )}

                {/* 组内条目 */}
                <div className="divide-y divide-[var(--border)]/35">
                  {grp.rows.map((row) => {
                    const done = Boolean(row.checked || row.purchased);
                    const copyName = copyLang === "EN" && row.en_name ? row.en_name : row.name;
                    const targetP = row.target_price || row.price_a;
                    const rk = `${row.group_index}-${row.row_index}-${row.type_id}`;
                    return (
                      <div
                        key={rk}
                        className={`flex items-center gap-2 px-2.5 py-1.5 text-[12px] ${done ? "opacity-50" : ""}`}
                      >
                        <input
                          type="checkbox"
                          checked={done}
                          onChange={() => void toggleRow(row)}
                          className="cursor-pointer shrink-0"
                        />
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
                          className={`px-2 py-0.5 rounded-[2px] border border-[var(--border)] text-[11px] tabular-nums cursor-pointer hover:border-[var(--primary)] ${
                            flashKey === `${rk}-qty` ? "bg-[var(--accent-green)]/25" : ""
                          }`}
                          title="点击复制数量"
                        >
                          × {fmtNum(row.qty, 0)}
                        </button>
                        <button
                          type="button"
                          onClick={() => flashCopy(`${rk}-price`, fmtEvePrice(targetP), "目标价")}
                          className={`px-2 py-0.5 rounded-[2px] border border-[var(--border)] text-[11px] tabular-nums cursor-pointer hover:border-[var(--accent-green)] text-[var(--accent-green)] ${
                            flashKey === `${rk}-price` ? "bg-[var(--accent-green)]/25" : ""
                          }`}
                          title="点击复制目标报价"
                        >
                          {fmtEvePrice(targetP)}
                        </button>
                        <button
                          type="button"
                          onClick={() => void removeRow(row)}
                          className="px-1.5 py-0.5 text-[11px] text-[var(--text-secondary)] hover:text-[var(--accent-red)] cursor-pointer"
                          title="移除"
                        >
                          ✕
                        </button>
                      </div>
                    );
                  })}
                </div>
              </div>
            );
          })
        )}

        {/* 蹲站·挂卖/清仓标签内置：ESI 滞销清仓与盈亏比 KPI */}
        {tab === "station_sell" && (
          <div className="pt-2 border-t border-[var(--border)] space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-[12px] font-semibold">ESI 滞销清仓雷达与盈亏比</span>
              <RhineButton size="compact" onClick={() => void loadLiquidation()} disabled={liqLoading}>
                刷新清仓诊断
              </RhineButton>
            </div>
            {liqData && (
              <>
                <div className="grid grid-cols-3 gap-2 p-2 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] text-[11px] tabular-nums">
                  <div>
                    <div className="text-[var(--text-secondary)]">近{liqData.kpi.period_days}日实现净利</div>
                    <div className="font-semibold text-[var(--accent-green)]">
                      {fmtNum(liqData.kpi.realized_net_profit, 0)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[var(--text-secondary)]">平均回报率</div>
                    <div className="font-semibold">{liqData.kpi.avg_roi_pct.toFixed(1)}%</div>
                  </div>
                  <div>
                    <div className="text-[var(--text-secondary)]">改单费/毛利占比</div>
                    <div
                      className={`font-semibold ${
                        liqData.kpi.over_competitive_warning ? "text-[var(--accent-red)]" : "text-[var(--accent-cyan)]"
                      }`}
                    >
                      {liqData.kpi.relist_fee_to_gross_pct.toFixed(1)}%
                      {liqData.kpi.over_competitive_warning ? " · 过度卷价" : ""}
                    </div>
                  </div>
                </div>
                {liqData.needs_reauth && (
                  <div className="p-2 rounded-[2px] border border-[var(--accent-yellow)]/50 bg-[var(--accent-yellow)]/10 text-[11px] text-[var(--accent-yellow)]">
                    当前角色未授权订单/钱包读取，清仓雷达已优雅降级为空列表。
                  </div>
                )}
                {liqData.items.map((it) => (
                  <div
                    key={it.order_id}
                    className="p-2 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] text-[11px] space-y-1.5 tabular-nums"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2 min-w-0">
                        <ItemIcon typeId={it.type_id} url={it.icon_url} size={20} />
                        <span className="font-medium truncate">{it.name}</span>
                        <span className="text-[var(--text-secondary)]">×{it.volume_remain} · {it.age_days}天</span>
                      </div>
                      <div className="flex items-center gap-1 shrink-0">
                        {it.flags.map((f) => (
                          <RhineBadge key={f} tone={f === "underwater" ? "red" : f === "stale" ? "yellow" : "neutral"}>
                            {f === "underwater" ? "倒挂" : f === "stale" ? "滞销" : "被压价"}
                          </RhineBadge>
                        ))}
                      </div>
                    </div>
                    <div className="grid grid-cols-3 gap-1.5">
                      <button
                        type="button"
                        onClick={() => flashCopy(`liq-be-${it.order_id}`, fmtEvePrice(it.breakeven_price), "保本撤退价")}
                        className="p-1 border border-[var(--border)] rounded-[2px] hover:border-[var(--accent-cyan)] cursor-pointer text-left"
                      >
                        <div className="text-[10px] text-[var(--text-secondary)]">保本价</div>
                        <div>{fmtEvePrice(it.breakeven_price)}</div>
                      </button>
                      <button
                        type="button"
                        onClick={() => flashCopy(`liq-ms-${it.order_id}`, fmtEvePrice(it.match_sell_price), "贴卖一清仓价")}
                        className="p-1 border border-[var(--border)] rounded-[2px] hover:border-[var(--accent-yellow)] cursor-pointer text-left"
                      >
                        <div className="text-[10px] text-[var(--text-secondary)]">贴卖一</div>
                        <div>{fmtEvePrice(it.match_sell_price)}</div>
                      </button>
                      <button
                        type="button"
                        onClick={() => flashCopy(`liq-db-${it.order_id}`, fmtEvePrice(it.dump_buy_price), "砸买一止损价")}
                        className="p-1 border border-[var(--border)] rounded-[2px] hover:border-[var(--accent-red)] cursor-pointer text-left"
                      >
                        <div className="text-[10px] text-[var(--text-secondary)]">砸买一</div>
                        <div>{fmtEvePrice(it.dump_buy_price)}</div>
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
