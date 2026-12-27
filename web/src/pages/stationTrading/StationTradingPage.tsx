/**
 * 蹲站做市主页面 StationTradingPage — 严格 7 列 + @tanstack/react-virtual 虚拟滚动 + 实时订单簿抽屉。
 */

import React, { useRef } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { fmtNum } from "../../lib/api";
import { openToolWindow } from "../../lib/desktop";
import { MarketTreeDrawer } from "../../components/commerce/MarketTreeDrawer";
import { MetaGroupFilter } from "../../components/commerce/MetaGroupFilter";
import { RhineBadge, RhineButton, RhineSearchField } from "../../components/ui/RhineControls";
import { ItemIcon } from "../../components/ui/RhineIcon";
import { OrderbookDrawer } from "./components/OrderbookDrawer";
import { STATION_HUB_OPTIONS, useStationTrading } from "./hooks/useStationTrading";

const BALANCE_META = {
  balanced: { tone: "green" as const, label: "均衡" },
  sell_heavy: { tone: "yellow" as const, label: "偏卖" },
  buy_heavy: { tone: "red" as const, label: "偏买" },
  illiquid: { tone: "neutral" as const, label: "冷门" },
};

export const StationTradingPage: React.FC = () => {
  const st = useStationTrading();
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const virtualizer = useVirtualizer({
    count: st.rows.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => 40,
    overscan: 12,
  });

  const openExecWindow = () => {
    void openToolWindow("trade-cart", "/window/trade-cart", "交易执行小窗", 860, 600, true);
  };

  return (
    <div className="flex flex-col w-full h-full min-h-0 bg-[var(--page-bg)] text-[var(--text-primary)]">
      {/* 顶栏配置 */}
      <div className="flex items-center justify-between gap-2 px-3 py-2 border-b border-[var(--border)] bg-[var(--bg-surface)] flex-wrap shrink-0">
        <div className="flex items-center gap-2 flex-wrap">
          <select
            value={st.regionId}
            onChange={(e) => st.setRegionId(Number(e.target.value))}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
          >
            {STATION_HUB_OPTIONS.map((h) => (
              <option key={h.id} value={h.id}>
                {h.label}
              </option>
            ))}
          </select>

          <select
            value={st.characterId ?? ""}
            onChange={(e) => st.setCharacterId(e.target.value ? Number(e.target.value) : null)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
          >
            <option value="">默认 tax（无角色）</option>
            {st.characters.map((c) => (
              <option key={c.character_id} value={c.character_id}>
                {c.character_name}
              </option>
            ))}
          </select>

          {st.profile && (
            <div className="inline-flex items-center gap-1.5 text-[11px] tabular-nums">
              <RhineBadge tone="cyan">税 {(st.profile.sales_tax_rate * 100).toFixed(2)}%</RhineBadge>
              <RhineBadge tone="neutral">中介 {(st.profile.npc_broker_rate * 100).toFixed(2)}%</RhineBadge>
              {st.profile.needs_reauth && (
                <RhineBadge tone="yellow">旧授权无声望权限，按 0.0 估算</RhineBadge>
              )}
            </div>
          )}

          {st.currentHub.satellite && (
            <label className="inline-flex items-center gap-1 text-[11px] cursor-pointer px-2 py-0.5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)]">
              <input
                type="checkbox"
                checked={st.useSatelliteBuy}
                onChange={(e) => st.setUseSatelliteBuy(e.target.checked)}
              />
              <span>{st.currentHub.satellite} 1跳星城收单</span>
              {st.useSatelliteBuy && (
                <input
                  type="number"
                  min={0}
                  max={5}
                  step={0.1}
                  value={st.satelliteOwnerTaxPct}
                  onChange={(e) => st.setSatelliteOwnerTaxPct(Math.max(0, Number(e.target.value) || 0))}
                  className="w-11 text-right bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] px-1 text-[11px] tabular-nums"
                  title="星城建筑主税率 %"
                />
              )}
            </label>
          )}

          <div className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
            <span>预计改单</span>
            <input
              type="number"
              min={0}
              max={20}
              value={st.buyRelists}
              onChange={(e) => st.setBuyRelists(Math.max(0, Number(e.target.value) || 0))}
              className="w-10 text-center bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] py-0.5 tabular-nums text-[var(--text-primary)]"
              title="买单预计改单次数"
            />
            <span>/</span>
            <input
              type="number"
              min={0}
              max={20}
              value={st.sellRelists}
              onChange={(e) => st.setSellRelists(Math.max(0, Number(e.target.value) || 0))}
              className="w-10 text-center bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] py-0.5 tabular-nums text-[var(--text-primary)]"
              title="卖单预计改单次数"
            />
          </div>
        </div>

        <div className="flex items-center gap-1.5">
          <RhineButton size="compact" onClick={() => void st.reload()} disabled={st.loading}>
            刷新
          </RhineButton>
          <RhineButton size="compact" variant="primary" onClick={openExecWindow}>
            置顶执行小窗
          </RhineButton>
        </div>
      </div>

      {/* 筛选条 */}
      <div className="flex items-center justify-between gap-2 px-3 py-1.5 border-b border-[var(--border)]/60 flex-wrap shrink-0">
        <div className="flex items-center gap-2 flex-wrap">
          <RhineButton size="compact" onClick={() => st.setTreeOpen((v) => !v)}>
            {st.treeOpen ? "收起分类树" : "分类树"}
          </RhineButton>
          <MetaGroupFilter selectedIds={st.metaGroups} onChange={st.setMetaGroups} />
          <label className="inline-flex items-center gap-1 text-[11px] cursor-pointer">
            <input
              type="checkbox"
              checked={st.balanceFilter === "balanced"}
              onChange={(e) => st.setBalanceFilter(e.target.checked ? "balanced" : "")}
            />
            <span>仅双向均衡</span>
          </label>
          <select
            value={st.sortBy}
            onChange={(e) => st.setSortBy(e.target.value)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[11px]"
          >
            <option value="daily_net_profit">按预估日净利</option>
            <option value="net_margin_pct">按净利率</option>
            <option value="breakeven_relists">按保本改单次数</option>
            <option value="daily_isk">按日成交额</option>
          </select>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-[11px] text-[var(--text-secondary)] tabular-nums">
            命中 {st.totalMatched} 项 · {st.elapsedMs}ms
          </span>
          <RhineSearchField
            value={st.keyword}
            onChange={st.setKeyword}
            onSubmit={() => void st.reload()}
            placeholder="搜索物品名/type_id"
            className="w-[180px]"
          />
        </div>
      </div>

      {/* 主体：分类树抽屉 + 虚拟化 7 列表 + 订单簿抽屉 */}
      <div className="flex-1 min-h-0 flex gap-2 p-2">
        <MarketTreeDrawer
          open={st.treeOpen}
          selectedGroupId={st.selectedGroupId}
          onSelect={(id) => st.setSelectedGroupId(id)}
          onClose={() => st.setTreeOpen(false)}
        />

        <div className="flex-1 min-w-0 flex flex-col border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-hidden">
          <div className="grid grid-cols-[minmax(180px,2fr)_1.2fr_1fr_0.9fr_0.8fr_1fr_0.9fr] items-center px-3 py-1.5 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[11px] text-[var(--text-secondary)] font-semibold shrink-0">
            <div>物品</div>
            <div className="text-right">推荐买 / 卖价</div>
            <div className="text-right">单件净利</div>
            <div className="text-right">净利率</div>
            <div className="text-right">保本改单</div>
            <div className="text-right">预估日净利</div>
            <div className="text-center">流动性</div>
          </div>

          <div ref={scrollRef} className="flex-1 min-h-0 overflow-auto">
            {st.error ? (
              <div className="p-6 text-center text-[12px] text-[var(--accent-red)]">{st.error}</div>
            ) : st.rows.length === 0 ? (
              <div className="p-8 text-center text-[12px] text-[var(--text-secondary)]">
                {st.loading ? "正在扫描本地行情…" : "无符合条件的做市品种"}
              </div>
            ) : (
              <div style={{ height: `${virtualizer.getTotalSize()}px`, position: "relative", width: "100%" }}>
                {virtualizer.getVirtualItems().map((vi) => {
                  const row = st.rows[vi.index]!;
                  const active = st.selectedRow?.type_id === row.type_id;
                  const bMeta = BALANCE_META[row.balance_tag] || BALANCE_META.illiquid;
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
                      onClick={() => st.setSelectedRow(row)}
                      className={`grid grid-cols-[minmax(180px,2fr)_1.2fr_1fr_0.9fr_0.8fr_1fr_0.9fr] items-center px-3 text-[12px] border-b border-[var(--border)]/35 cursor-pointer tabular-nums ${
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
                      <div className="text-right leading-tight">
                        <div className="text-[var(--accent-green)] text-[11px]">{fmtNum(row.rec_buy_price, 2)}</div>
                        <div className="text-[var(--accent-orange)] text-[11px]">{fmtNum(row.rec_sell_price, 2)}</div>
                      </div>
                      <div className="text-right text-[var(--accent-green)]">{fmtNum(row.unit_net_profit, 0)}</div>
                      <div className="text-right">{row.net_margin_pct.toFixed(1)}%</div>
                      <div
                        className={`text-right ${
                          row.breakeven_relists <= 5 ? "text-[var(--accent-red)] font-semibold" : ""
                        }`}
                      >
                        {row.breakeven_relists} 次
                      </div>
                      <div className="text-right font-semibold text-[var(--accent-green)]">
                        {fmtNum(row.daily_net_profit, 0)}
                      </div>
                      <div className="text-center">
                        <RhineBadge tone={bMeta.tone}>{bMeta.label}</RhineBadge>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        <OrderbookDrawer
          regionId={st.regionId}
          hubName={st.currentHub.name}
          row={st.selectedRow}
          onClose={() => st.setSelectedRow(null)}
        />
      </div>
    </div>
  );
};
