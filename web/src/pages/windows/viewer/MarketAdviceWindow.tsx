/**
 * 市场挂单建议查看窗口（/window/market-advice）。
 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { apiGet, fmtNum } from "../../../lib/api";
import { dispatchAskAiFromToolWindow } from "../../../lib/desktop";
import { TRADE_HUBS } from "../../../theme/tokens";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { RhineButton, RhineSelect } from "../../../components/ui/RhineControls";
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
  const { t } = useTranslation();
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

  const adviceReqRef = useRef(0);
  const fetchAdvice = useCallback(
    async (
      targetTid: number,
      targetHub: string,
      brokerRaw: string,
      taxRaw: string,
      minVolRaw: string
    ) => {
      const reqId = ++adviceReqRef.current;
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
        if (reqId !== adviceReqRef.current) return;
        setAdvice(res);
        if (res.name) setActiveName(res.name);
      } catch (err) {
        if (reqId !== adviceReqRef.current) return;
        setAdvice(null);
        setError(t("windows.viewer.marketAdvice.loadFailed", { error: String(err) }));
      } finally {
        if (reqId === adviceReqRef.current) setLoading(false);
      }
    },
    [t]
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
    let cancelled = false;
    const timer = window.setTimeout(() => {
      void apiGet<SuggestItem[]>(`/api/query/suggest?q=${encodeURIComponent(kw)}&limit=12`)
        .then((res) => {
          if (!cancelled) setSearchHits(Array.isArray(res) ? res : []);
        })
        .catch(() => {
          if (!cancelled) setSearchHits([]);
        });
    }, 220);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [searchQuery]);

  const hasAdvice = Boolean(advice && advice.verdict);
  const displayName =
    advice?.name || activeName || (activeTypeId ? `#${activeTypeId}` : t("windows.common.selectItem"));
  const toolKey = `market-advice:${activeTypeId || "search"}`;

  const handleAskAi = () => {
    if (activeTypeId && hasAdvice) {
      dispatchAskAiFromToolWindow(
        t("windows.viewer.marketAdvice.aiPromptItem", {
          name: displayName,
          typeId: activeTypeId,
          hub,
          verdict: advice?.title || advice?.verdict,
          buyPrice: fmtPrice(advice?.suggestedBuyPrice),
          sellPrice: fmtPrice(advice?.suggestedSellPrice),
          spreadPct: fmtPct(advice?.spreadPct),
          netSpreadPct: fmtPct(advice?.net_spread_pct),
          dayVolume: advice?.dayVolume ?? t("windows.viewer.marketAdvice.unknown"),
          safeDailyVolume: advice?.safe_daily_volume ?? t("windows.viewer.marketAdvice.unknown"),
          percentile90d: advice?.percentile_90d ?? t("windows.viewer.marketAdvice.unknown"),
        })
      );
    } else {
      dispatchAskAiFromToolWindow(t("windows.viewer.marketAdvice.aiPromptWatchlist"));
    }
  };

  return (
    <StandaloneToolWindowShell
      toolKey={toolKey}
      title={t("windows.common.marketAdviceTitle", { name: displayName })}
      subtitle={activeTypeId ? `#${activeTypeId} · ${hub}` : t("windows.viewer.marketAdvice.subtitle")}
      onRefresh={
        activeTypeId
          ? () => void fetchAdvice(activeTypeId, hub, brokerInput, taxInput, minVolInput)
          : undefined
      }
      copyNotice={copyNotice}
      statusText={advice?.caliber || t("windows.viewer.marketAdvice.statusDefault")}
      footerActions={
        <RhineButton size="compact" variant="primary" onClick={handleAskAi}>
          {t("windows.viewer.marketAdvice.askAi")}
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
                placeholder={
                  activeTypeId
                    ? t("windows.viewer.marketAdvice.switchPlaceholder")
                    : t("windows.viewer.marketAdvice.searchPlaceholder")
                }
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
              <span>{t("windows.viewer.marketAdvice.hub")}</span>
              <RhineSelect
                size="compact"
                value={hub}
                onChange={setHub}
                options={TRADE_HUBS.map((h) => ({
                  value: h.name,
                  label: t(`windows.common.hubs.${h.name}`, { defaultValue: h.label }),
                }))}
                className="min-w-[110px]"
              />
            </label>
          </div>
          <div className="flex items-center gap-2 flex-wrap">
            <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
              <span>{t("windows.viewer.marketAdvice.broker")}</span>
              <input
                type="number"
                step="0.1"
                min={0}
                max={20}
                placeholder={t("windows.viewer.marketAdvice.defaultPlaceholder")}
                value={brokerInput}
                onChange={(e) => setBrokerInput(e.target.value)}
                className={`${INPUT_CLS} w-20 font-mono`}
              />
            </label>
            <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
              <span>{t("windows.viewer.marketAdvice.salesTax")}</span>
              <input
                type="number"
                step="0.1"
                min={0}
                max={20}
                placeholder={t("windows.viewer.marketAdvice.defaultPlaceholder")}
                value={taxInput}
                onChange={(e) => setTaxInput(e.target.value)}
                className={`${INPUT_CLS} w-20 font-mono`}
              />
            </label>
            <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
              <span>{t("windows.viewer.marketAdvice.thinThreshold")}</span>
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
              {loading ? t("windows.common.calculating") : t("windows.viewer.marketAdvice.recalc")}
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
            {t("windows.viewer.marketAdvice.emptyPrompt")}
          </div>
        ) : loading ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)]">
            {t("windows.viewer.marketAdvice.loading")}
          </div>
        ) : !hasAdvice ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px]">
            {t("windows.viewer.marketAdvice.noData")}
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
                onClick={() =>
                  void copyText(
                    fmtPrice(advice?.suggestedBuyPrice),
                    t("windows.viewer.marketAdvice.copySuggestedBuyPrice")
                  )
                }
                title={t("windows.viewer.marketAdvice.copyBuyTitle")}
              >
                <div className="text-[10px] text-[var(--text-secondary)]">
                  {t("windows.viewer.marketAdvice.suggestedBuy")}
                </div>
                <div className="font-mono font-semibold text-[var(--accent-green)] tabular-nums">
                  {fmtPrice(advice?.suggestedBuyPrice)}
                </div>
              </div>
              <div
                className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] cursor-pointer hover:border-[var(--primary)]/50"
                onClick={() =>
                  void copyText(
                    fmtPrice(advice?.suggestedSellPrice),
                    t("windows.viewer.marketAdvice.copySuggestedSellPrice")
                  )
                }
                title={t("windows.viewer.marketAdvice.copySellTitle")}
              >
                <div className="text-[10px] text-[var(--text-secondary)]">
                  {t("windows.viewer.marketAdvice.suggestedSell")}
                </div>
                <div className="font-mono font-semibold text-[var(--accent-red)] tabular-nums">
                  {fmtPrice(advice?.suggestedSellPrice)}
                </div>
              </div>
              <div className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[10px] text-[var(--text-secondary)]">
                  {t("windows.viewer.marketAdvice.netGrossSpread")}
                </div>
                <div
                  className={`font-mono font-semibold tabular-nums ${
                    (advice?.net_spread_pct ?? 0) > 0 ? "text-[var(--accent-green)]" : "text-[var(--text-primary)]"
                  }`}
                >
                  {fmtPct(advice?.net_spread_pct)} / {fmtPct(advice?.spreadPct)}
                </div>
              </div>
              <div className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[10px] text-[var(--text-secondary)]">
                  {t("windows.viewer.marketAdvice.percentile90")}
                </div>
                <div className="font-mono font-semibold text-[var(--text-bright)] tabular-nums">
                  {advice?.percentile_90d == null ? "—" : `${Number(advice.percentile_90d).toFixed(1)}%`}
                </div>
              </div>
            </div>

            <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-1 text-[11px]">
              <div className="flex justify-between gap-2">
                <span className="text-[var(--text-secondary)]">
                  {t("windows.viewer.marketAdvice.spreadRow")}
                </span>
                <span className="font-mono">{fmtPct(advice?.spreadPct)}</span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-[var(--text-secondary)]">
                  {t("windows.viewer.marketAdvice.roundTrip")}
                </span>
                <span className="font-mono">{fmtPct(advice?.roundTripFeePct)}</span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-[var(--text-secondary)]">
                  {t("windows.viewer.marketAdvice.avg7d")}
                </span>
                <span className="font-mono">{advice?.dayVolume == null ? "—" : fmtNum(advice.dayVolume, 2)}</span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-[var(--text-secondary)]">
                  {t("windows.viewer.marketAdvice.safeDaily")}
                </span>
                <span className="font-mono">
                  {advice?.safe_daily_volume == null ? "—" : fmtNum(advice.safe_daily_volume, 1)}
                </span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-[var(--text-secondary)]">
                  {t("windows.viewer.marketAdvice.sellQueue")}
                </span>
                <span className="font-mono">
                  {advice?.orderVolume == null
                    ? "—"
                    : t("windows.viewer.marketAdvice.sellOrderVolume", { qty: fmtNum(advice.orderVolume) }) +
                      (advice.turnDays == null
                        ? ""
                        : t("windows.viewer.marketAdvice.approxDays", {
                            days: Number(advice.turnDays).toFixed(1),
                          }))}
                </span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-[var(--text-secondary)]">
                  {t("windows.viewer.marketAdvice.turnoverDays")}
                </span>
                <span className="font-mono">
                  {advice?.turnDays == null
                    ? "—"
                    : t("windows.viewer.marketAdvice.days", { days: Number(advice.turnDays).toFixed(2) })}
                </span>
              </div>
            </div>

            <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1.5">
              <div className="text-[11px] font-semibold text-[var(--text-secondary)]">
                {t("windows.viewer.marketAdvice.adviceTitle")}
              </div>
              <div
                className="text-[var(--text-primary)] leading-relaxed cursor-pointer hover:text-[var(--text-bright)]"
                onClick={() =>
                  void copyText(advice?.buyAdvice || "", t("windows.viewer.marketAdvice.copyBuyAdvice"))
                }
              >
                {advice?.buyAdvice || "—"}
              </div>
              <div
                className="text-[var(--text-primary)] leading-relaxed cursor-pointer hover:text-[var(--text-bright)]"
                onClick={() =>
                  void copyText(advice?.sellAdvice || "", t("windows.viewer.marketAdvice.copySellAdvice"))
                }
              >
                {advice?.sellAdvice || "—"}
              </div>
            </div>

            {Array.isArray(advice?.reasons) && advice.reasons.length > 0 && (
              <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1">
                <div className="text-[11px] font-semibold text-[var(--text-secondary)]">
                  {t("windows.viewer.marketAdvice.rationale")}
                </div>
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
