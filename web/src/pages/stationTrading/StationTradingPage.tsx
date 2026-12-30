/**
 * 蹲站做市主页面 StationTradingPage — 可点击表头排序 + 收/卖双维度成交诊断 + 防操纵 + 实时订单簿抽屉。
 */

import React, { useEffect, useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { fmtNum } from "../../lib/api";
import { useTranslation } from "react-i18next";
import { MarketTreeDrawer } from "../../components/commerce/MarketTreeDrawer";
import { MetaGroupFilter } from "../../components/commerce/MetaGroupFilter";
import { RhineBadge, RhineButton, RhineSearchField, RhineSelect } from "../../components/ui/RhineControls";
import { ItemIcon } from "../../components/ui/RhineIcon";
import { HelpPopover } from "../../components/ui/HelpPopover";
import { OrderbookDrawer } from "./components/OrderbookDrawer";
import { STATION_HUB_OPTIONS, useStationTrading } from "./hooks/useStationTrading";

const EASE_META = {
  fast: { tone: "green" as const, buyLabel: "好收", sellLabel: "好卖" },
  medium: { tone: "yellow" as const, buyLabel: "一般", sellLabel: "一般" },
  slow: { tone: "red" as const, buyLabel: "难收", sellLabel: "难卖" },
};

function fmtCompactIsk(v: number): string {
  if (v >= 1_000_000_000) return `${(v / 1_000_000_000).toFixed(2)}B`;
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`;
  if (v >= 1_000) return `${(v / 1_000).toFixed(0)}K`;
  return String(Math.round(v));
}

export interface StationTradingPageProps {
  active?: boolean;
}

export const StationTradingPage: React.FC<StationTradingPageProps> = ({ active = true }) => {
  const { t } = useTranslation();
  const st = useStationTrading();
  const [moreOpen, setMoreOpen] = useState(false);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const moreActiveCount =
    (st.minDailyVolume > 0 ? 1 : 0) +
    (st.minBuyPrice > 0 || st.maxBuyPrice > 0 ? 1 : 0) +
    (st.minBreakevenRelists > 0 ? 1 : 0) +
    (st.maxPositionIsk !== 100_000_000 ? 1 : 0) +
    (st.maxPriceDeviationPct !== 45 ? 1 : 0) +
    (st.maxMarginAnomalyPct !== 60 ? 1 : 0);

  const virtualizer = useVirtualizer({
    count: st.rows.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => 44,
    overscan: 12,
  });

  useEffect(() => {
    if (active) {
      virtualizer.measure();
    }
  }, [active, virtualizer]);

  const sortArrow = (col: string) =>
    st.sortBy === col ? (st.sortDir === "desc" ? " ▼" : " ▲") : "";

  const headerBtn = (col: string, label: string, align: "left" | "right" | "center" = "right") => (
    <button
      type="button"
      onClick={() => st.toggleSort(col)}
      className={`cursor-pointer select-none hover:text-[var(--text-bright)] transition-colors ${
        st.sortBy === col ? "text-[var(--primary)] font-bold" : ""
      } ${align === "right" ? "text-right w-full" : align === "center" ? "text-center w-full" : "text-left w-full"}`}
    >
      {label}
      {sortArrow(col)}
    </button>
  );

  return (
    <div className="flex flex-col w-full h-full min-h-0 bg-[var(--page-bg)] text-[var(--text-primary)]">
      {/* 顶栏配置 */}
      <div className="flex items-center justify-between gap-2 px-3 py-2 border-b border-[var(--border)] bg-[var(--bg-surface)] flex-wrap shrink-0">
        <div className="flex items-center gap-2 flex-wrap">
          <RhineSelect
            size="compact"
            value={String(st.regionId)}
            onChange={(val) => st.setRegionId(Number(val))}
            options={STATION_HUB_OPTIONS.map((h) => ({ value: String(h.id), label: h.label }))}
            className="min-w-[130px]"
          />

          <RhineSelect
            size="compact"
            value={st.selectedCharName}
            onChange={st.selectCharacter}
            options={[
              { value: "", label: "默认税率（未选角色）" },
              ...st.characters.map((c) => ({
                value: c.character_name,
                label: c.character_name,
              })),
            ]}
            className="min-w-[155px]"
          />

          {st.profile && (
            <div
              className="inline-flex items-center gap-1.5 text-[11px] tabular-nums"
              title={`会计学 Lv${st.profile.accounting_level} · 经纪人关系学 Lv${st.profile.broker_relations_level} · 高级经纪人 Lv${st.profile.advanced_broker_relations_level}\n势力声望 ${st.profile.faction_standing.toFixed(2)} · 军团声望 ${st.profile.corp_standing.toFixed(2)}`}
            >
              <RhineBadge tone="cyan">税 {(st.profile.sales_tax_rate * 100).toFixed(2)}%</RhineBadge>
              <RhineBadge tone="neutral">中介 {(st.profile.npc_broker_rate * 100).toFixed(2)}%</RhineBadge>
              {st.profile.standings_source === "esi" && (
                <RhineBadge tone="green">ESI 实盘声望</RhineBadge>
              )}
              {st.profile.standings_source === "char_config" && (
                <RhineBadge tone="neutral">使用人物设置声望</RhineBadge>
              )}
              {st.profile.standings_source !== "esi" &&
                st.profile.standings_source !== "char_config" &&
                st.profile.needs_reauth && (
                  <RhineBadge tone="yellow">无声望权限，按 0.0 估算</RhineBadge>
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

          <div className="inline-flex items-center gap-1.5 text-[11px] text-[var(--text-secondary)]">
            <span className="inline-flex items-center gap-1">
              <span>{t("trade.station.buyRelistShort")}</span>
              <input
                type="number"
                min={0}
                max={20}
                value={st.buyRelists}
                onChange={(e) => st.setBuyRelists(Math.max(0, Number(e.target.value) || 0))}
                className="w-11 min-h-[24px] text-center bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[var(--radius-control)] py-0.5 tabular-nums text-[var(--text-primary)]"
                title={t("trade.station.buyRelistTip")}
              />
            </span>
            <span className="text-[var(--border-strong)]">/</span>
            <span className="inline-flex items-center gap-1">
              <span>{t("trade.station.sellRelistShort")}</span>
              <input
                type="number"
                min={0}
                max={20}
                value={st.sellRelists}
                onChange={(e) => st.setSellRelists(Math.max(0, Number(e.target.value) || 0))}
                className="w-11 min-h-[24px] text-center bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[var(--radius-control)] py-0.5 tabular-nums text-[var(--text-primary)]"
                title={t("trade.station.sellRelistTip")}
              />
            </span>
          </div>
        </div>
      </div>

      {/* 筛选条 */}
      <div className="flex items-center justify-between gap-2 px-3 py-1.5 border-b border-[var(--border)]/60 flex-wrap shrink-0">
        <div className="flex items-center gap-2 flex-wrap">
          <RhineButton size="compact" onClick={() => st.setTreeOpen((v) => !v)}>
            {st.treeOpen ? "收起分类树" : "分类树"}
          </RhineButton>
          {st.selectedGroupId !== null && (
            <button
              type="button"
              onClick={() => {
                st.setSelectedGroupId(null);
                st.setSelectedGroupName("");
              }}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[2px] border border-[var(--primary)]/60 bg-[var(--primary)]/12 text-[11px] text-[var(--primary)] cursor-pointer hover:bg-[var(--primary)]/20"
              title="点击清除分类筛选"
            >
              <span>分类: {st.selectedGroupName || `#${st.selectedGroupId}`}</span>
              <span>×</span>
            </button>
          )}
          <MetaGroupFilter selectedIds={st.metaGroups} onChange={st.setMetaGroups} />

          {/* 收/卖流动性快捷胶囊 */}
          <div className="inline-flex border border-[var(--border)] rounded-[2px] overflow-hidden">
            {(
              [
                ["", "全部"],
                ["balanced", "好收又好卖"],
                ["easy_buy", "优先好收"],
                ["easy_sell", "优先好卖"],
              ] as const
            ).map(([val, label]) => (
              <button
                key={val || "all"}
                type="button"
                onClick={() => st.setBalanceFilter(val)}
                className={`px-2 py-0.5 text-[11px] cursor-pointer ${
                  st.balanceFilter === val
                    ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                    : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
            <span>净利率</span>
            <RhineSelect
              size="compact"
              value={String(st.minNetMarginPct)}
              onChange={(val) => st.setMinNetMarginPct(Number(val))}
              options={[
                { value: "0", label: "不限" },
                { value: "3", label: "≥3%" },
                { value: "5", label: "≥5%" },
                { value: "10", label: "≥10%" },
                { value: "15", label: "≥15%" },
                { value: "25", label: "≥25%" },
              ]}
              className="w-[74px]"
            />
          </label>

          <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
            <span>日成交额</span>
            <RhineSelect
              size="compact"
              value={String(st.minDailyIsk)}
              onChange={(val) => st.setMinDailyIsk(Number(val))}
              options={[
                { value: "0", label: "不限" },
                { value: String(10_000_000), label: "≥10M" },
                { value: String(50_000_000), label: "≥50M" },
                { value: String(200_000_000), label: "≥200M" },
                { value: String(500_000_000), label: "≥500M" },
              ]}
              className="w-[82px]"
            />
          </label>

          <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
            <span>日单数</span>
            <RhineSelect
              size="compact"
              value={String(st.minDailyOrders)}
              onChange={(val) => st.setMinDailyOrders(Number(val))}
              options={[
                { value: "0", label: "不限" },
                { value: "5", label: "≥5" },
                { value: "10", label: "≥10" },
                { value: "25", label: "≥25" },
              ]}
              className="w-[68px]"
            />
          </label>

          <label className="inline-flex items-center gap-1 text-[11px] cursor-pointer">
            <input
              type="checkbox"
              checked={st.filterAnomalies}
              onChange={(e) => st.setFilterAnomalies(e.target.checked)}
            />
            <span>过滤操纵单</span>
            <HelpPopover label={t("trade.station.anomalyHelp")}>
              <div className="whitespace-pre-line text-[11px]">
                {`防操纵规则（满足任一即剔除）：\n1. 当前卖一价高于近 7/30 日历史均价 > ${st.maxPriceDeviationPct}%（防止扫空挂高价钓鱼）\n2. 净利率 > ${st.maxMarginAnomalyPct}%（异常宽差价）\n可在「更多筛选」调整这两个阈值`}
              </div>
            </HelpPopover>
          </label>

          <RhineButton size="compact" onClick={() => setMoreOpen((v) => !v)}>
            {moreOpen ? "收起筛选" : `更多筛选${moreActiveCount > 0 ? ` (${moreActiveCount})` : ""}`}
          </RhineButton>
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
          <RhineButton
            size="compact"
            icon="arrows-clockwise"
            title="刷新列表"
            disabled={st.loading}
            onClick={() => void st.reload()}
          />
        </div>
      </div>

      {moreOpen && (
        <div className="flex items-center gap-3 px-3 py-1.5 border-b border-[var(--border)]/60 bg-[var(--bg-surface)]/70 flex-wrap shrink-0 text-[11px] text-[var(--text-secondary)]">
          <label className="inline-flex items-center gap-1">
            <span>最低日成交量(件)</span>
            <input
              type="number"
              min={0}
              value={st.minDailyVolume}
              onChange={(e) => st.setMinDailyVolume(Math.max(0, Number(e.target.value) || 0))}
              className="w-20 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <label className="inline-flex items-center gap-1">
            <span>单价区间(M)</span>
            <input
              type="number"
              min={0}
              step={0.5}
              placeholder="最小"
              value={st.minBuyPrice > 0 ? st.minBuyPrice / 1_000_000 : ""}
              onChange={(e) => st.setMinBuyPrice(Math.max(0, Number(e.target.value) || 0) * 1_000_000)}
              className="w-16 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
            <span>~</span>
            <input
              type="number"
              min={0}
              step={1}
              placeholder="不限"
              value={st.maxBuyPrice > 0 ? st.maxBuyPrice / 1_000_000 : ""}
              onChange={(e) => st.setMaxBuyPrice(Math.max(0, Number(e.target.value) || 0) * 1_000_000)}
              className="w-16 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <label className="inline-flex items-center gap-1">
            <span>最低保本改单</span>
            <input
              type="number"
              min={0}
              value={st.minBreakevenRelists}
              onChange={(e) => st.setMinBreakevenRelists(Math.max(0, Number(e.target.value) || 0))}
              className="w-14 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
            <span>次</span>
          </label>
          <label className="inline-flex items-center gap-1">
            <span>单品上限(M)</span>
            <input
              type="number"
              min={1}
              value={Math.round(st.maxPositionIsk / 1_000_000)}
              onChange={(e) => st.setMaxPositionIsk(Math.max(1, Number(e.target.value) || 100) * 1_000_000)}
              className="w-20 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <label className="inline-flex items-center gap-1" title="卖一价相对历史均价允许的最大上涨偏离百分比">
            <span>操纵偏离≤(%)</span>
            <input
              type="number"
              min={5}
              max={500}
              value={st.maxPriceDeviationPct}
              onChange={(e) => st.setMaxPriceDeviationPct(Math.max(5, Math.min(500, Number(e.target.value) || 45)))}
              className="w-14 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <label className="inline-flex items-center gap-1" title="净利率超过该值视为异常宽差价操纵单">
            <span>异常净利率≤(%)</span>
            <input
              type="number"
              min={10}
              max={500}
              value={st.maxMarginAnomalyPct}
              onChange={(e) => st.setMaxMarginAnomalyPct(Math.max(10, Math.min(500, Number(e.target.value) || 60)))}
              className="w-14 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1 py-0.5 tabular-nums text-[var(--text-primary)]"
            />
          </label>
          <RhineButton size="compact" onClick={st.resetFilters}>
            重置筛选
          </RhineButton>
        </div>
      )}

      {/* 主体：分类树抽屉 + 虚拟化可排序 7 列表 + 订单簿抽屉 */}
      <div className="flex-1 min-h-0 flex gap-2 p-2">
        <MarketTreeDrawer
          open={st.treeOpen}
          selectedGroupId={st.selectedGroupId}
          onSelect={(id, name) => {
            st.setSelectedGroupId(id);
            st.setSelectedGroupName(name || "");
          }}
          onClose={() => st.setTreeOpen(false)}
        />

        <div className="flex-1 min-w-0 flex flex-col border border-[var(--border)] rounded-[var(--radius-panel)] bg-[var(--bg-surface)] overflow-x-auto overflow-y-hidden">
          <div className="min-w-[880px] flex-1 min-h-0 flex flex-col">
          <div className="grid grid-cols-[minmax(180px,2fr)_1.2fr_1fr_0.85fr_0.8fr_1fr_1.45fr] items-center px-3 py-1.5 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[11px] text-[var(--text-secondary)] font-semibold shrink-0">
            <div>物品</div>
            <div>{headerBtn("rec_sell_price", "推荐买 / 卖价")}</div>
            <div>{headerBtn("unit_net_profit", "单件净利")}</div>
            <div>{headerBtn("net_margin_pct", "净利率")}</div>
            <div>{headerBtn("breakeven_relists", "保本改单")}</div>
            <div>{headerBtn("daily_net_profit", "预估日净利")}</div>
            <div>{headerBtn("daily_orders", "收/卖成交诊断", "center")}</div>
          </div>

          <div ref={scrollRef} className="flex-1 min-h-0 overflow-auto">
            {st.error ? (
              <div className="p-6 text-center text-[12px] text-[var(--accent-red)]">{st.error}</div>
            ) : st.rows.length === 0 ? (
              <div className="p-8 text-center text-[12px] text-[var(--text-secondary)]">
                {st.loading ? "正在扫描本地行情…" : "无符合条件的做市品种（可尝试调低最低日单数或切换筛选）"}
              </div>
            ) : (
              <div style={{ height: `${virtualizer.getTotalSize()}px`, position: "relative", width: "100%" }}>
                {virtualizer.getVirtualItems().map((vi) => {
                  const row = st.rows[vi.index]!;
                  const activeRow = st.selectedRow?.type_id === row.type_id;
                  const buyEase = EASE_META[row.buy_fill_ease || "slow"];
                  const sellEase = EASE_META[row.sell_fill_ease || "slow"];
                  const isSpike = row.risk_flags?.includes("wide_spread_anomaly");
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
                      className={`grid grid-cols-[minmax(180px,2fr)_1.2fr_1fr_0.85fr_0.8fr_1fr_1.45fr] items-center px-3 text-[12px] border-b border-[var(--border)]/35 cursor-pointer tabular-nums ${
                        activeRow ? "bg-[var(--row-selected-bg)]" : "hover:bg-[var(--row-hover-bg)]"
                      }`}
                    >
                      <div className="flex items-center gap-2 min-w-0 pr-2">
                        <ItemIcon typeId={row.type_id} url={row.icon_url} size={22} />
                        <div className="min-w-0">
                          <div className="flex items-center gap-1 min-w-0">
                            <span className="truncate font-medium">{row.name}</span>
                            {isSpike && <RhineBadge tone="red">异常</RhineBadge>}
                          </div>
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
                        {fmtCompactIsk(row.daily_net_profit)}
                      </div>
                      <div
                        className="flex flex-col items-center justify-center leading-tight gap-0.5"
                        title={`近7日成交价重心: ${(row.fill_bias * 100).toFixed(0)}%（越靠近0%越偏买一/好收，越靠近100%越偏卖一/好卖）`}
                      >
                        <div className="flex items-center gap-1">
                          <RhineBadge tone={buyEase.tone}>收:{buyEase.buyLabel}</RhineBadge>
                          <RhineBadge tone={sellEase.tone}>卖:{sellEase.sellLabel}</RhineBadge>
                        </div>
                        <div className="text-[10px] text-[var(--text-secondary)]">
                          日均 {fmtNum(row.daily_orders, 0)} 单 · {fmtCompactIsk(row.daily_isk)}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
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
