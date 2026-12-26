/**
 * 市场挂单建议查看窗口（/window/market-advice）。
 */

import React, { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { apiGet, fmtNum } from "../../../lib/api";
import { dispatchAskAiFromToolWindow } from "../../../lib/desktop";
import { TRADE_HUBS } from "../../../theme/tokens";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { RhineButton } from "../../../components/ui/RhineControls";
import { StandaloneToolWindowShell, useCopyFeedback } from "../StandaloneToolWindowShell";
import { fmtPct, fmtPrice, INPUT_CLS, parseIntParam } from "./helpers";
import type { SuggestItem } from "./types";

/* ============================================================================
 * 2. MarketAdviceWindow (/window/market-advice?typeId=&itemName=&region=&brokerPct=&salesTaxPct=&minDailyVolume=)
 * ========================================================================== */
interface ItemAdviceResp {
  typeId?: number;
  name?: string;
  region?: string;
  buyPrice?: number | null;
  sellPrice?: number | null;
  suggestedBuyPrice?: number | null;
  suggestedSellPrice?: number | null;
  spreadPct?: number | null;
  net_spread_pct?: number | null;
  roundTripFeePct?: number | null;
  dayVolume?: number | null;
  safe_daily_volume?: number | null;
  percentile_90d?: number | null;
  orderVolume?: number | null;
  turnDays?: number | null;
  caliber?: string;
  verdict?: string;
  title?: string;
  token?: string;
  buyAdvice?: string;
  sellAdvice?: string;
  reasons?: string[];
}

function adviceTokenColor(token?: string): string {
  switch (token) {
    case "ACCENT_GREEN":
      return "var(--accent-green)";
    case "ACCENT_YELLOW":
      return "var(--accent-yellow)";
    case "ACCENT_RED":
      return "var(--accent-red)";
    case "PRIMARY":
      return "var(--primary)";
    case "TEXT_SECONDARY":
      return "var(--text-secondary)";
    default:
      return "var(--text-primary)";
  }
}

export const MarketAdviceWindow: React.FC = () => {
  const [sp] = useSearchParams();
  const initTypeId = parseIntParam(sp.get("typeId"), 0) || null;
  const initName = sp.get("itemName") || "";
  const initRegion = sp.get("region") || "Jita";
  const initBroker = sp.get("brokerPct") ?? "";
  const initTax = sp.get("salesTaxPct") ?? "";
  const initMinVol = sp.get("minDailyVolume") ?? "10";

  const [activeTypeId, setActiveTypeId] = useState<number | null>(initTypeId);
  const [activeName, setActiveName] = useState<string>(initName);
  const [hub, setHub] = useState<string>(initRegion);
  const [brokerInput, setBrokerInput] = useState<string>(initBroker);
  const [taxInput, setTaxInput] = useState<string>(initTax);
  const [minVolInput, setMinVolInput] = useState<string>(initMinVol);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchHits, setSearchHits] = useState<SuggestItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [advice, setAdvice] = useState<ItemAdviceResp | null>(null);
  const { copyNotice, copyText } = useCopyFeedback();

  const fetchAdvice = useCallback(
    async (
      targetTid: number,
      targetHub: string,
      brokerRaw: string,
      taxRaw: string,
      minVolRaw: string
    ) => {
      setLoading(true);
      setError("");
      try {
        const params = new URLSearchParams({ region: targetHub });
        const bNum = brokerRaw.trim() === "" ? NaN : Number(brokerRaw);
        const tNum = taxRaw.trim() === "" ? NaN : Number(taxRaw);
        const vNum = minVolRaw.trim() === "" ? NaN : Number(minVolRaw);
        if (Number.isFinite(bNum) && bNum >= 0) params.set("broker_pct", String(bNum));
        if (Number.isFinite(tNum) && tNum >= 0) params.set("sales_tax_pct", String(tNum));
        if (Number.isFinite(vNum) && vNum >= 0) params.set("min_daily_volume", String(vNum));
        const res = await apiGet<ItemAdviceResp>(`/api/query/item/${targetTid}/advice?${params.toString()}`);
        setAdvice(res);
        if (res.name) setActiveName(res.name);
      } catch (err) {
        setAdvice(null);
        setError(`获取市场建议失败：${String(err)}`);
      } finally {
        setLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    if (!activeTypeId) return;
    void fetchAdvice(activeTypeId, hub, brokerInput, taxInput, minVolInput);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeTypeId, hub]);

  useEffect(() => {
    const kw = searchQuery.trim();
    if (!kw) {
      setSearchHits([]);
      return;
    }
    const t = window.setTimeout(() => {
      void apiGet<SuggestItem[]>(`/api/query/suggest?q=${encodeURIComponent(kw)}&limit=12`)
        .then((res) => setSearchHits(Array.isArray(res) ? res : []))
        .catch(() => setSearchHits([]));
    }, 220);
    return () => window.clearTimeout(t);
  }, [searchQuery]);

  const hasAdvice = Boolean(advice && advice.verdict);
  const displayName = advice?.name || activeName || (activeTypeId ? `#${activeTypeId}` : "选择物品");
  const toolKey = `market-advice:${activeTypeId || "search"}`;

  const handleAskAi = () => {
    if (activeTypeId && hasAdvice) {
      dispatchAskAiFromToolWindow(
        `请基于以下数据进一步研判物品「${displayName}」(#${activeTypeId}, ${hub})：` +
          `结论=${advice?.title || advice?.verdict}，建议买价=${fmtPrice(advice?.suggestedBuyPrice)}，` +
          `建议卖价=${fmtPrice(advice?.suggestedSellPrice)}，价差=${fmtPct(advice?.spreadPct)}，` +
          `净价差=${fmtPct(advice?.net_spread_pct)}，近7天日均=${advice?.dayVolume ?? "未知"}，` +
          `安全日量=${advice?.safe_daily_volume ?? "未知"}，90日分位=${advice?.percentile_90d ?? "未知"}%。`
      );
    } else {
      dispatchAskAiFromToolWindow("请结合当前关注列表价差与高汇率 LP 商店条目，给出今天最值得执行的交易与制造建议");
    }
  };

  return (
    <StandaloneToolWindowShell
      toolKey={toolKey}
      title={`挂单建议 — ${displayName}`}
      subtitle={activeTypeId ? `#${activeTypeId} · ${hub}` : "1-tick 市场分析"}
      onRefresh={
        activeTypeId
          ? () => void fetchAdvice(activeTypeId, hub, brokerInput, taxInput, minVolInput)
          : undefined
      }
      copyNotice={copyNotice}
      statusText={advice?.caliber || "买卖价=挂单价；成交量=近 7 个日历天成交历史"}
      footerActions={
        <RhineButton size="compact" variant="primary" onClick={handleAskAi}>
          交给 AI 深度研判
        </RhineButton>
      }
    >
      <div className="flex-1 min-h-0 flex flex-col p-3 gap-2.5 text-[12px]">
        {/* 参数区 */}
        <div className="p-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2">
          <div className="flex items-center gap-2 flex-wrap">
            <div className="relative flex-1 min-w-[200px]">
              <input
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder={activeTypeId ? "切换其他物品（名称或 Type ID）..." : "搜索物品名称或 Type ID..."}
                className={`${INPUT_CLS} w-full`}
              />
              {searchHits.length > 0 && (
                <div className="absolute left-0 right-0 top-full mt-1 z-30 max-h-48 overflow-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-xl">
                  {searchHits.map((hit) => (
                    <button
                      key={hit.type_id}
                      type="button"
                      onClick={() => {
                        setActiveTypeId(hit.type_id);
                        setActiveName(hit.zh_name || hit.name || hit.en_name || `#${hit.type_id}`);
                        setSearchQuery("");
                        setSearchHits([]);
                      }}
                      className="w-full text-left px-2.5 py-1.5 hover:bg-[var(--bg-hover)] flex items-center justify-between gap-2 cursor-pointer"
                    >
                      <span className="flex items-center gap-2 min-w-0">
                        <ItemIcon typeId={hit.type_id} url={hit.icon_url} size={16} />
                        <span className="truncate text-[var(--text-bright)]">
                          {hit.zh_name || hit.name || hit.en_name}
                        </span>
                      </span>
                      <span className="font-mono text-[10px] text-[var(--text-secondary)]">#{hit.type_id}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
            <label className="inline-flex items-center gap-1.5 text-[11px] text-[var(--text-secondary)]">
              <span>枢纽</span>
              <select value={hub} onChange={(e) => setHub(e.target.value)} className={INPUT_CLS}>
                {TRADE_HUBS.map((h) => (
                  <option key={h.name} value={h.name}>
                    {h.label}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="flex items-center gap-2 flex-wrap">
            <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
              <span>经纪人(%)</span>
              <input
                type="number"
                step="0.1"
                min={0}
                max={20}
                placeholder="默认"
                value={brokerInput}
                onChange={(e) => setBrokerInput(e.target.value)}
                className={`${INPUT_CLS} w-20 font-mono`}
              />
            </label>
            <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
              <span>销售税(%)</span>
              <input
                type="number"
                step="0.1"
                min={0}
                max={20}
                placeholder="默认"
                value={taxInput}
                onChange={(e) => setTaxInput(e.target.value)}
                className={`${INPUT_CLS} w-20 font-mono`}
              />
            </label>
            <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
              <span>薄市场门槛</span>
              <input
                type="number"
                min={0}
                value={minVolInput}
                onChange={(e) => setMinVolInput(e.target.value)}
                className={`${INPUT_CLS} w-20 font-mono`}
              />
            </label>
            <RhineButton
              size="compact"
              variant="primary"
              disabled={!activeTypeId || loading}
              onClick={() => activeTypeId && void fetchAdvice(activeTypeId, hub, brokerInput, taxInput, minVolInput)}
            >
              {loading ? "计算中..." : "重算建议"}
            </RhineButton>
          </div>
        </div>

        {error && (
          <div className="px-2.5 py-1.5 text-[var(--accent-red)] bg-[var(--accent-red)]/10 border border-[var(--accent-red)]/40 rounded-[2px]">
            {error}
          </div>
        )}

        {!activeTypeId ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
            请在上方搜索框选择一只物品查看 1-tick 挂单建议
          </div>
        ) : loading ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)]">
            正在分析本地行情与挂单深度...
          </div>
        ) : !hasAdvice ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
            没有取到该物品的挂单/成交数据，请先在主界面更新价格
          </div>
        ) : (
          <div className="flex-1 min-h-0 overflow-auto space-y-2.5 pr-1">
            <div className="flex items-center justify-between gap-2 px-3 py-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
              <div className="flex items-center gap-2 min-w-0">
                <ItemIcon typeId={activeTypeId} size={28} />
                <div className="min-w-0">
                  <div
                    className="font-semibold text-[var(--text-bright)] truncate cursor-pointer"
                    onClick={() => void copyText(displayName)}
                  >
                    {displayName}
                  </div>
                  <div
                    className="font-mono text-[10px] text-[var(--text-secondary)] cursor-pointer"
                    onClick={() => void copyText(String(activeTypeId))}
                  >
                    #{activeTypeId} · {advice?.region || hub}
                  </div>
                </div>
              </div>
              <div className="font-bold text-[14px] shrink-0" style={{ color: adviceTokenColor(advice?.token) }}>
                {advice?.title || advice?.verdict}
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              <div
                className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] cursor-pointer hover:border-[var(--primary)]/50"
                onClick={() => void copyText(fmtPrice(advice?.suggestedBuyPrice), "建议买价")}
                title="点击复制建议买价"
              >
                <div className="text-[10px] text-[var(--text-secondary)]">1-tick 建议买价</div>
                <div className="font-mono font-semibold text-[var(--accent-green)] tabular-nums">
                  {fmtPrice(advice?.suggestedBuyPrice)}
                </div>
              </div>
              <div
                className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] cursor-pointer hover:border-[var(--primary)]/50"
                onClick={() => void copyText(fmtPrice(advice?.suggestedSellPrice), "建议卖价")}
                title="点击复制建议卖价"
              >
                <div className="text-[10px] text-[var(--text-secondary)]">1-tick 建议卖价</div>
                <div className="font-mono font-semibold text-[var(--accent-red)] tabular-nums">
                  {fmtPrice(advice?.suggestedSellPrice)}
                </div>
              </div>
              <div className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[10px] text-[var(--text-secondary)]">净价差 / 毛价差</div>
                <div
                  className={`font-mono font-semibold tabular-nums ${
                    (advice?.net_spread_pct ?? 0) > 0 ? "text-[var(--accent-green)]" : "text-[var(--text-primary)]"
                  }`}
                >
                  {fmtPct(advice?.net_spread_pct)} / {fmtPct(advice?.spreadPct)}
                </div>
              </div>
              <div className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[10px] text-[var(--text-secondary)]">90 日价格分位</div>
                <div className="font-mono font-semibold text-[var(--text-bright)] tabular-nums">
                  {advice?.percentile_90d == null ? "—" : `${Number(advice.percentile_90d).toFixed(1)}%`}
                </div>
              </div>
            </div>

            <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-1 text-[11px]">
              <div className="flex justify-between gap-2">
                <span className="text-[var(--text-secondary)]">价差（卖 − 买）</span>
                <span className="font-mono">{fmtPct(advice?.spreadPct)}</span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-[var(--text-secondary)]">来回费用（买+卖+税）</span>
                <span className="font-mono">{fmtPct(advice?.roundTripFeePct)}</span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-[var(--text-secondary)]">近 7 天日均成交</span>
                <span className="font-mono">{advice?.dayVolume == null ? "—" : fmtNum(advice.dayVolume, 2)}</span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-[var(--text-secondary)]">安全日成交（10%）</span>
                <span className="font-mono">
                  {advice?.safe_daily_volume == null ? "—" : fmtNum(advice.safe_daily_volume, 1)}
                </span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-[var(--text-secondary)]">卖单队列</span>
                <span className="font-mono">
                  {advice?.orderVolume == null
                    ? "—"
                    : `${fmtNum(advice.orderVolume)} 件${
                        advice.turnDays == null ? "" : ` ≈ ${Number(advice.turnDays).toFixed(1)} 天`
                      }`}
                </span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-[var(--text-secondary)]">预计周转天数</span>
                <span className="font-mono">
                  {advice?.turnDays == null ? "—" : `${Number(advice.turnDays).toFixed(2)} 天`}
                </span>
              </div>
            </div>

            <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1.5">
              <div className="text-[11px] font-semibold text-[var(--text-secondary)]">买 / 卖建议（点击复制）</div>
              <div
                className="text-[var(--text-primary)] leading-relaxed cursor-pointer hover:text-[var(--text-bright)]"
                onClick={() => void copyText(advice?.buyAdvice || "", "买入建议")}
              >
                {advice?.buyAdvice || "—"}
              </div>
              <div
                className="text-[var(--text-primary)] leading-relaxed cursor-pointer hover:text-[var(--text-bright)]"
                onClick={() => void copyText(advice?.sellAdvice || "", "卖出建议")}
              >
                {advice?.sellAdvice || "—"}
              </div>
            </div>

            {Array.isArray(advice?.reasons) && advice.reasons.length > 0 && (
              <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1">
                <div className="text-[11px] font-semibold text-[var(--text-secondary)]">依据</div>
                <ul className="space-y-1 text-[11px] text-[var(--text-secondary)]">
                  {advice.reasons.map((r, i) => (
                    <li key={i}>· {r}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </div>
    </StandaloneToolWindowShell>
  );
};
