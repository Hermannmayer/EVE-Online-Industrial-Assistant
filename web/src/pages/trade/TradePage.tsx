/**
 * TradePage — 跨区跑商主页面（船型预设 + 精确跳数 + 3 档便捷度 + 7 列虚拟滚动 + 实时深度撮合抽屉）。
 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { apiGet, apiSend, fmtNum } from "../../lib/api";
import { openToolWindow } from "../../lib/desktop";
import { TRADE_HUBS } from "../../theme/tokens";
import { MarketTreeDrawer } from "../../components/commerce/MarketTreeDrawer";
import { MetaGroupFilter } from "../../components/commerce/MetaGroupFilter";
import { RhineBadge, RhineButton, RhineSearchField } from "../../components/ui/RhineControls";
import { ItemIcon } from "../../components/ui/RhineIcon";
import { useShellStore } from "../../stores/useShellStore";

interface HaulingItem {
  type_id: number;
  zh_name: string;
  en_name: string;
  name: string;
  icon_url: string;
  unit_volume: number;
  src_price: number;
  dst_price: number;
  src_avail_vol: number;
  dst_avail_vol: number;
  dst_daily_vol: number;
  unit_net_profit: number;
  net_margin_pct: number;
  suggested_qty: number;
  cargo_m3: number;
  total_cost_isk: number;
  trip_net_profit: number;
  jumps: number;
  isk_per_jump: number;
  isk_per_m3_jump: number;
  est_days_to_sell: number;
}

interface HighRiskSystem {
  system_id: number;
  name: string;
  security: number;
  ship_kills: number;
  pod_kills: number;
}

interface DepthVerifyResult {
  type_id: number;
  max_executable_qty: number;
  weighted_buy_price: number;
  weighted_sell_price: number;
  verified_unit_profit: number;
  verified_net_profit: number;
  verified_isk_per_jump: number;
  warnings: string[];
}

const SHIP_PRESETS = [
  { id: "br", label: "偷运舰 (10,000 m³ / 15亿)", cap: 10000, col: 1_500_000_000 },
  { id: "dst", label: "深空运输舰 (62,500 m³ / 15亿)", cap: 62500, col: 1_500_000_000 },
  { id: "t1", label: "常规工业舰 (25,000 m³ / 2亿)", cap: 25000, col: 200_000_000 },
  { id: "freighter", label: "货舰 (850,000 m³ / 30亿)", cap: 850000, col: 3_000_000_000 },
] as const;

const STRATEGY_OPTIONS = [
  { id: "instant_flip", label: "省心快跑" },
  { id: "hub_seeding", label: "主流铺货" },
  { id: "slow_buy", label: "产地蹲收" },
] as const;

export const TradePage: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const [srcRegion, setSrcRegion] = useState("Jita");
  const [dstRegion, setDstRegion] = useState("Amarr");
  const [strategy, setStrategy] = useState<"instant_flip" | "hub_seeding" | "slow_buy">("hub_seeding");
  const [shipPreset, setShipPreset] = useState<string>("dst");
  const [shipCap, setShipCap] = useState(62500);
  const [maxCol, setMaxCol] = useState(1_500_000_000);
  const [budgetIsk, setBudgetIsk] = useState(1_000_000_000);
  const [avoidLowsec, setAvoidLowsec] = useState(true);
  const [avoidGank, setAvoidGank] = useState(true);
  const [metaGroups, setMetaGroups] = useState<number[]>([]);
  const [selectedGroupId, setSelectedGroupId] = useState<number | null>(null);
  const [treeOpen, setTreeOpen] = useState(false);
  const [keyword, setKeyword] = useState("");
  const [sortBy, setSortBy] = useState("isk_per_jump");

  const [jumps, setJumps] = useState(0);
  const [highRisk, setHighRisk] = useState<HighRiskSystem[]>([]);
  const [rows, setRows] = useState<HaulingItem[]>([]);
  const [totalMatched, setTotalMatched] = useState(0);
  const [elapsedMs, setElapsedMs] = useState(0);
  const [loading, setLoading] = useState(false);
  const [selectedRow, setSelectedRow] = useState<HaulingItem | null>(null);
  const [verifyData, setVerifyData] = useState<DepthVerifyResult | null>(null);
  const [verifying, setVerifying] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const virtualizer = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => 40,
    overscan: 12,
  });

  const loadScan = useCallback(async () => {
    if (abortRef.current) abortRef.current.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setLoading(true);
    const params = new URLSearchParams({
      src_region: srcRegion,
      dst_region: dstRegion,
      strategy,
      ship_capacity_m3: String(shipCap),
      max_collateral_isk: String(maxCol),
      budget_isk: String(budgetIsk),
      avoid_lowsec: String(avoidLowsec),
      avoid_gank_systems: String(avoidGank),
      sort_by: sortBy,
      limit: "500",
    });
    if (metaGroups.length > 0) params.set("meta_groups", metaGroups.join(","));
    if (selectedGroupId) params.set("group_ids", String(selectedGroupId));
    if (keyword.trim()) params.set("q", keyword.trim());

    try {
      const res = await apiGet<{
        jumps: number;
        high_risk_systems: HighRiskSystem[];
        total_matched: number;
        elapsed_ms: number;
        items: HaulingItem[];
      }>(`/api/commerce/hauling/scan?${params.toString()}`);
      if (ctrl.signal.aborted) return;
      setJumps(res.jumps || 0);
      setHighRisk(res.high_risk_systems || []);
      setRows(res.items || []);
      setTotalMatched(res.total_matched || 0);
      setElapsedMs(res.elapsed_ms || 0);
    } catch (err) {
      if (!ctrl.signal.aborted) pushToast("跑商扫描失败", String(err), "error");
    } finally {
      if (!ctrl.signal.aborted) setLoading(false);
    }
  }, [srcRegion, dstRegion, strategy, shipCap, maxCol, budgetIsk, avoidLowsec, avoidGank, metaGroups, selectedGroupId, keyword, sortBy, pushToast]);

  useEffect(() => {
    const t = window.setTimeout(() => void loadScan(), 200);
    return () => window.clearTimeout(t);
  }, [loadScan]);

  const handleSelectRow = async (row: HaulingItem) => {
    setSelectedRow(row);
    setVerifyData(null);
    setVerifying(true);
    try {
      const res = await apiSend<{ items: DepthVerifyResult[] }>("POST", "/api/commerce/hauling/verify-depth", {
        src_region: srcRegion,
        dst_region: dstRegion,
        strategy,
        target_qty: row.suggested_qty,
        type_ids: [row.type_id],
      });
      setVerifyData(res.items?.[0] || null);
    } catch {
      setVerifyData(null);
    } finally {
      setVerifying(false);
    }
  };

  const addToCart = async (row: HaulingItem) => {
    const execQty = verifyData && verifyData.type_id === row.type_id && verifyData.max_executable_qty > 0
      ? verifyData.max_executable_qty
      : row.suggested_qty;
    try {
      await apiSend("POST", "/api/commerce/trade/cart/items", {
        type_id: row.type_id,
        name: row.zh_name || row.name,
        en_name: row.en_name,
        src_region: srcRegion,
        dst_region: dstRegion,
        from_mode: strategy === "slow_buy" ? "buy" : "sell",
        to_mode: strategy === "instant_flip" ? "buy" : "sell",
        buy_price: verifyData?.weighted_buy_price || row.src_price,
        sell_price: verifyData?.weighted_sell_price || row.dst_price,
        spread: verifyData?.verified_unit_profit || row.unit_net_profit,
        net_profit: verifyData?.verified_unit_profit || row.unit_net_profit,
        volume: row.unit_volume,
        qty: execQty,
        list_type: "procurement",
        target_price: verifyData?.weighted_buy_price || row.src_price,
        cost_basis: verifyData?.weighted_buy_price || row.src_price,
        breakeven_price: row.dst_price,
        jumps: row.jumps,
      });
      pushToast("已加入配载单", `${row.name} × ${execQty}`, "success");
    } catch (err) {
      pushToast("加入失败", String(err), "error");
    }
  };

  return (
    <div className="flex flex-col w-full h-full min-h-0 bg-[var(--page-bg)] text-[var(--text-primary)]">
      {/* 顶部三段配置栏 */}
      <div className="flex items-center justify-between gap-2 px-3 py-2 border-b border-[var(--border)] bg-[var(--bg-surface)] flex-wrap shrink-0">
        <div className="flex items-center gap-2 flex-wrap">
          {/* 船型预设 */}
          <select
            value={shipPreset}
            onChange={(e) => {
              const p = SHIP_PRESETS.find((x) => x.id === e.target.value);
              if (p) {
                setShipPreset(p.id);
                setShipCap(p.cap);
                setMaxCol(p.col);
              }
            }}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
          >
            {SHIP_PRESETS.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>

          {/* 航线起终点 */}
          <div className="inline-flex items-center gap-1">
            <select
              value={srcRegion}
              onChange={(e) => setSrcRegion(e.target.value)}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
            >
              {TRADE_HUBS.map((h) => (
                <option key={h.name} value={h.name}>{h.label}</option>
              ))}
            </select>
            <button
              type="button"
              onClick={() => {
                setSrcRegion(dstRegion);
                setDstRegion(srcRegion);
              }}
              title="一键换向查回程"
              className="px-1.5 py-0.5 border border-[var(--border)] rounded-[2px] text-[11px] hover:bg-[var(--row-hover-bg)] cursor-pointer"
            >
              ⇄
            </button>
            <select
              value={dstRegion}
              onChange={(e) => setDstRegion(e.target.value)}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
            >
              {TRADE_HUBS.map((h) => (
                <option key={h.name} value={h.name}>{h.label}</option>
              ))}
            </select>
          </div>

          <RhineBadge tone="cyan">{jumps} 跳</RhineBadge>
          {highRisk.length > 0 && (
            <RhineBadge tone="red">高危途经: {highRisk.map((s) => s.name).join(", ")}</RhineBadge>
          )}

          {/* 操作便捷度 */}
          <div className="inline-flex border border-[var(--border)] rounded-[2px] overflow-hidden">
            {STRATEGY_OPTIONS.map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setStrategy(opt.id)}
                className={`px-2 py-1 text-[11px] cursor-pointer ${
                  strategy === opt.id
                    ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                    : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-1.5">
          <RhineButton size="compact" onClick={() => void loadScan()} disabled={loading}>
            刷新
          </RhineButton>
          <RhineButton
            size="compact"
            variant="primary"
            onClick={() => void openToolWindow("trade-cart", "/window/trade-cart", "交易执行小窗", 860, 600, true)}
          >
            置顶执行小窗
          </RhineButton>
        </div>
      </div>

      {/* 筛选条 */}
      <div className="flex items-center justify-between gap-2 px-3 py-1.5 border-b border-[var(--border)]/60 flex-wrap shrink-0">
        <div className="flex items-center gap-2 flex-wrap">
          <RhineButton size="compact" onClick={() => setTreeOpen((v) => !v)}>
            {treeOpen ? "收起分类树" : "分类树"}
          </RhineButton>
          <MetaGroupFilter selectedIds={metaGroups} onChange={setMetaGroups} />
          <label className="inline-flex items-center gap-1 text-[11px] cursor-pointer">
            <input type="checkbox" checked={avoidLowsec} onChange={(e) => setAvoidLowsec(e.target.checked)} />
            <span>仅高安</span>
          </label>
          <label className="inline-flex items-center gap-1 text-[11px] cursor-pointer">
            <input type="checkbox" checked={avoidGank} onChange={(e) => setAvoidGank(e.target.checked)} />
            <span>避开高损</span>
          </label>
          <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
            <span>预算</span>
            <input
              type="number"
              value={Math.round(budgetIsk / 1_000_000)}
              onChange={(e) => setBudgetIsk(Math.max(10, Number(e.target.value) || 100) * 1_000_000)}
              className="w-16 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
            <span>M</span>
          </label>
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[11px]"
          >
            <option value="isk_per_jump">按 ISK/跳</option>
            <option value="trip_net_profit">按单趟总净利</option>
            <option value="isk_per_m3_jump">按 ISK/(m³·跳)</option>
            <option value="net_margin_pct">按净利率</option>
          </select>
        </div>

        <div className="flex items-center gap-2">
          <span className="text-[11px] text-[var(--text-secondary)] tabular-nums">
            命中 {totalMatched} 项 · {elapsedMs}ms
          </span>
          <RhineSearchField
            value={keyword}
            onChange={setKeyword}
            onSubmit={() => void loadScan()}
            placeholder="搜索物品名/type_id"
            className="w-[180px]"
          />
        </div>
      </div>

      {/* 主体：分类树 + 虚拟滚动 7 列表 + 深度撮合抽屉 */}
      <div className="flex-1 min-h-0 flex gap-2 p-2">
        <MarketTreeDrawer
          open={treeOpen}
          selectedGroupId={selectedGroupId}
          onSelect={(id) => setSelectedGroupId(id)}
          onClose={() => setTreeOpen(false)}
        />

        <div className="flex-1 min-w-0 flex flex-col border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-hidden">
          <div className="grid grid-cols-[minmax(180px,2fr)_1.2fr_1fr_1fr_1fr_0.7fr_0.7fr] items-center px-3 py-1.5 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[11px] text-[var(--text-secondary)] font-semibold shrink-0">
            <div>物品</div>
            <div className="text-right">起 / 终点价</div>
            <div className="text-right">装船量 / m³</div>
            <div className="text-right">单趟总净利</div>
            <div className="text-right">ISK/跳</div>
            <div className="text-right">清仓天</div>
            <div className="text-center">操作</div>
          </div>

          <div ref={scrollRef} className="flex-1 min-h-0 overflow-auto">
            {rows.length === 0 ? (
              <div className="p-8 text-center text-[12px] text-[var(--text-secondary)]">
                {loading ? "正在扫描航线套利机会…" : "暂无符合条件的跑商品种"}
              </div>
            ) : (
              <div style={{ height: `${virtualizer.getTotalSize()}px`, position: "relative", width: "100%" }}>
                {virtualizer.getVirtualItems().map((vi) => {
                  const row = rows[vi.index]!;
                  const active = selectedRow?.type_id === row.type_id;
                  return (
                    <div
                      key={row.type_id}
                      style={{
                        position: "absolute",
                        top: 0,
                        left: 0,
                        width: "100%",
                        height: `${vi.size}px`,
                        transform: `translateY(${vi.start}px)`,
                      }}
                      onClick={() => void handleSelectRow(row)}
                      className={`grid grid-cols-[minmax(180px,2fr)_1.2fr_1fr_1fr_1fr_0.7fr_0.7fr] items-center px-3 text-[12px] border-b border-[var(--border)]/35 cursor-pointer tabular-nums ${
                        active ? "bg-[var(--row-selected-bg)]" : "hover:bg-[var(--row-hover-bg)]"
                      }`}
                    >
                      <div className="flex items-center gap-2 min-w-0 pr-2">
                        <ItemIcon typeId={row.type_id} url={row.icon_url} size={22} />
                        <div className="min-w-0">
                          <div className="truncate font-medium">{row.name}</div>
                          <div className="text-[10px] text-[var(--text-secondary)] truncate">{row.en_name}</div>
                        </div>
                      </div>
                      <div className="text-right leading-tight text-[11px]">
                        <div>{fmtNum(row.src_price, 0)}</div>
                        <div className="text-[var(--accent-green)]">{fmtNum(row.dst_price, 0)}</div>
                      </div>
                      <div className="text-right leading-tight text-[11px]">
                        <div>{fmtNum(row.suggested_qty, 0)}</div>
                        <div className="text-[var(--text-secondary)]">{fmtNum(row.cargo_m3, 1)} m³</div>
                      </div>
                      <div className="text-right font-semibold text-[var(--accent-green)]">
                        {fmtNum(row.trip_net_profit, 0)}
                      </div>
                      <div className="text-right font-semibold text-[var(--accent-cyan)]">
                        {fmtNum(row.isk_per_jump, 0)}
                      </div>
                      <div className="text-right text-[var(--text-secondary)]">{row.est_days_to_sell}</div>
                      <div className="text-center" onClick={(e) => e.stopPropagation()}>
                        <RhineButton size="compact" onClick={() => void addToCart(row)}>
                          +配载
                        </RhineButton>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        {/* 右侧实盘深度撮合验真抽屉 */}
        {selectedRow && (
          <div className="w-[320px] shrink-0 h-full flex flex-col border border-[var(--border)] bg-[var(--bg-surface)] rounded-[2px] overflow-hidden">
            <div className="flex items-center justify-between px-3 py-2 border-b border-[var(--border)]">
              <div className="min-w-0">
                <div className="text-[12px] font-semibold truncate">{selectedRow.name}</div>
                <div className="text-[10px] text-[var(--text-secondary)] truncate">实盘深度撮合验真</div>
              </div>
              <button
                type="button"
                onClick={() => setSelectedRow(null)}
                className="text-[11px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                关闭
              </button>
            </div>
            <div className="p-3 flex-1 overflow-auto space-y-2.5 text-[12px] tabular-nums">
              {verifying ? (
                <div className="text-center py-6 text-[var(--text-secondary)]">正在并发验真起终点订单簿…</div>
              ) : verifyData ? (
                <>
                  <div className="flex justify-between">
                    <span className="text-[var(--text-secondary)]">可成交最大量</span>
                    <span className="font-semibold">{fmtNum(verifyData.max_executable_qty, 0)}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-[var(--text-secondary)]">加权买入价</span>
                    <span>{fmtNum(verifyData.weighted_buy_price, 2)}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-[var(--text-secondary)]">加权卖出价</span>
                    <span>{fmtNum(verifyData.weighted_sell_price, 2)}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-[var(--text-secondary)]">实盘净利</span>
                    <span className={verifyData.verified_net_profit > 0 ? "text-[var(--accent-green)] font-semibold" : "text-[var(--accent-red)] font-semibold"}>
                      {fmtNum(verifyData.verified_net_profit, 0)}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-[var(--text-secondary)]">实盘 ISK/跳</span>
                    <span className="text-[var(--accent-cyan)] font-semibold">
                      {fmtNum(verifyData.verified_isk_per_jump, 0)}
                    </span>
                  </div>
                  {verifyData.warnings.length > 0 && (
                    <div className="p-2 rounded-[2px] border border-[var(--accent-yellow)]/50 bg-[var(--accent-yellow)]/10 text-[11px] text-[var(--accent-yellow)]">
                      提示：{verifyData.warnings.join(" / ")}
                    </div>
                  )}
                  <RhineButton variant="primary" className="w-full" onClick={() => void addToCart(selectedRow)}>
                    按实盘数量加入执行单
                  </RhineButton>
                </>
              ) : (
                <div className="text-center py-6 text-[var(--text-secondary)]">暂无深度数据</div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
