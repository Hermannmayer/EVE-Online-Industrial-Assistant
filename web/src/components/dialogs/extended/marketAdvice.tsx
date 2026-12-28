/** 单品 1-tick 市场挂单建议弹窗。 */

import React, { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, fmtNum } from "../../../lib/api";
import i18n from "../../../i18n";
import { TRADE_HUBS } from "../../../theme/tokens";
import { RhineButton, RhineInput, RhineSearchField } from "../../ui/RhineControls";
import { RhineDialog } from "../../ui/RhineDialog";

/* ============================================================================
 * 5. 单品 1-tick 市场建议弹窗 (MarketAdviceDialog) — 对接 GET /api/query/item/{type_id}/advice
 * ========================================================================== */
interface AdviceMetric {
  label: string;
  value: string;
}

interface ItemAdviceResp {
  typeId?: number;
  name?: string;
  region?: string;
  region_id?: number;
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
  metrics?: AdviceMetric[];
}

interface AdviceSuggestItem {
  type_id: number;
  zh_name?: string;
  en_name?: string;
  name?: string;
  icon_url?: string;
}

const HUB_LABEL_KEYS: Record<string, string> = {
  Jita: "dialogs.extended.marketAdvice.hubs.jita",
  Amarr: "dialogs.extended.marketAdvice.hubs.amarr",
  Dodixie: "dialogs.extended.marketAdvice.hubs.dodixie",
  Rens: "dialogs.extended.marketAdvice.hubs.rens",
  Hek: "dialogs.extended.marketAdvice.hubs.hek",
};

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

function fmtAdvicePrice(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  const n = Number(value);
  if (Math.abs(n) >= 1) {
    return n.toLocaleString(i18n.resolvedLanguage || i18n.language || "zh-CN", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
  }
  return n.toFixed(6).replace(/0+$/, "").replace(/\.$/, "") || "0";
}

function fmtAdvicePct(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  return `${Number(value).toFixed(2)}%`;
}

export const MarketAdviceDialog: React.FC<{
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onAskAi?: (prompt: string) => void;
  typeId?: number | null;
  itemName?: string;
  region?: string;
  brokerPct?: number | null;
  salesTaxPct?: number | null;
  minDailyVolume?: number;
}> = ({
  open,
  onOpenChange,
  onAskAi,
  typeId = null,
  itemName = "",
  region = "Jita",
  brokerPct = null,
  salesTaxPct = null,
  minDailyVolume = 10,
}) => {
  const { t } = useTranslation();
  const [activeTypeId, setActiveTypeId] = useState<number | null>(typeId ?? null);
  const [activeName, setActiveName] = useState<string>(itemName);
  const [hub, setHub] = useState<string>(region || "Jita");
  const [brokerInput, setBrokerInput] = useState<string>(brokerPct == null ? "" : String(brokerPct));
  const [taxInput, setTaxInput] = useState<string>(salesTaxPct == null ? "" : String(salesTaxPct));
  const [minVolInput, setMinVolInput] = useState<string>(String(minDailyVolume));
  const [searchQuery, setSearchQuery] = useState("");
  const [searchHits, setSearchHits] = useState<AdviceSuggestItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [advice, setAdvice] = useState<ItemAdviceResp | null>(null);

  useEffect(() => {
    if (!open) return;
    setActiveTypeId(typeId ?? null);
    setActiveName(itemName || "");
    setHub(region || "Jita");
    setBrokerInput(brokerPct == null ? "" : String(brokerPct));
    setTaxInput(salesTaxPct == null ? "" : String(salesTaxPct));
    setMinVolInput(String(minDailyVolume));
    setSearchQuery("");
    setSearchHits([]);
    setError("");
    if (!typeId) setAdvice(null);
  }, [open, typeId, itemName, region, brokerPct, salesTaxPct, minDailyVolume]);

  const adviceReqIdRef = useRef(0);
  const searchReqIdRef = useRef(0);

  useEffect(() => {
    if (!open) {
      adviceReqIdRef.current += 1;
      searchReqIdRef.current += 1;
    }
    return () => {
      adviceReqIdRef.current += 1;
      searchReqIdRef.current += 1;
    };
  }, [open]);

  const fetchAdvice = async (
    targetTid: number,
    targetHub: string,
    brokerRaw: string,
    taxRaw: string,
    minVolRaw: string
  ) => {
    const reqId = ++adviceReqIdRef.current;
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
      if (reqId !== adviceReqIdRef.current) return;
      setAdvice(res);
      if (res.name) setActiveName(res.name);
    } catch (err) {
      if (reqId !== adviceReqIdRef.current) return;
      setAdvice(null);
      setError(t("dialogs.extended.marketAdvice.fetchFailed", { error: String(err) }));
    } finally {
      if (reqId === adviceReqIdRef.current) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    if (!open || !activeTypeId) return;
    void fetchAdvice(activeTypeId, hub, brokerInput, taxInput, minVolInput);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, activeTypeId, hub]);

  const handleSearch = async (q: string) => {
    const reqId = ++searchReqIdRef.current;
    const kw = q.trim();
    if (!kw) {
      setSearchHits([]);
      return;
    }
    try {
      const res = await apiGet<AdviceSuggestItem[]>(`/api/query/suggest?q=${encodeURIComponent(kw)}&limit=12`);
      if (reqId === searchReqIdRef.current) {
        setSearchHits(Array.isArray(res) ? res : []);
      }
    } catch {
      if (reqId === searchReqIdRef.current) {
        setSearchHits([]);
      }
    }
  };

  const hasAdvice = Boolean(advice && advice.verdict);
  const displayName = advice?.name || activeName || (activeTypeId ? `#${activeTypeId}` : "");

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("dialogs.extended.marketAdvice.title")}
      subtitle={
        activeTypeId
          ? `${displayName} · #${activeTypeId} · ${hub}`
          : t("dialogs.extended.marketAdvice.subtitleEmpty")
      }
      width={720}
      height={580}
      error={error}
      footer={
        <>
          {onAskAi && (
            <RhineButton
              onClick={() => {
                onOpenChange(false);
                if (activeTypeId && hasAdvice) {
                  onAskAi(
                    t("dialogs.extended.marketAdvice.aiPromptItem", {
                      name: displayName,
                      id: activeTypeId,
                      hub,
                      conclusion: advice?.title || advice?.verdict,
                      buyPrice: fmtAdvicePrice(advice?.suggestedBuyPrice),
                      sellPrice: fmtAdvicePrice(advice?.suggestedSellPrice),
                      spread: fmtAdvicePct(advice?.spreadPct),
                      netSpread: fmtAdvicePct(advice?.net_spread_pct),
                      dayVolume: advice?.dayVolume ?? t("dialogs.extended.marketAdvice.unknown"),
                      safeVolume: advice?.safe_daily_volume ?? t("dialogs.extended.marketAdvice.unknown"),
                      percentile: advice?.percentile_90d ?? t("dialogs.extended.marketAdvice.unknown"),
                    })
                  );
                } else {
                  onAskAi(t("dialogs.extended.marketAdvice.aiPromptDefault"));
                }
              }}
            >
              {t("dialogs.extended.marketAdvice.askAi")}
            </RhineButton>
          )}
          <RhineButton variant="primary" onClick={() => onOpenChange(false)}>
            {t("dialogs.extended.marketAdvice.close")}
          </RhineButton>
        </>
      }
    >
      <div className="flex flex-col h-full gap-3" style={{ fontSize: "var(--fs-base)" }}>
        {/* 参数与物品切换 */}
        <div className="space-y-2 p-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
          <div className="flex items-center gap-2 flex-wrap">
            <div className="relative flex-1 min-w-[200px]">
              <RhineSearchField
                value={searchQuery}
                onChange={setSearchQuery}
                onDebouncedChange={(q) => void handleSearch(q)}
                placeholder={
                  activeTypeId
                    ? t("dialogs.extended.marketAdvice.searchPlaceholderActive")
                    : t("dialogs.extended.marketAdvice.searchPlaceholder")
                }
                className="w-full"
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
                        <img
                          src={hit.icon_url || `/api/icons/${hit.type_id}.png`}
                          alt=""
                          className="w-4 h-4 shrink-0 object-contain"
                          onError={(e) => {
                            (e.currentTarget as HTMLImageElement).style.visibility = "hidden";
                          }}
                        />
                        <span className="truncate text-[var(--text-bright)]">
                          {hit.zh_name || hit.name || hit.en_name}
                        </span>
                      </span>
                      <span className="font-mono text-[var(--text-secondary)] shrink-0" style={{ fontSize: "var(--fs-xs)" }}>
                        #{hit.type_id}
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </div>
            <label className="inline-flex items-center gap-1.5 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
              <span>{t("dialogs.extended.marketAdvice.hub")}</span>
              <select
                value={hub}
                onChange={(e) => setHub(e.target.value)}
                className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
                style={{ fontSize: "var(--fs-sm)" }}
              >
                {TRADE_HUBS.map((h) => (
                  <option key={h.name} value={h.name}>
                    {t(HUB_LABEL_KEYS[h.name] ?? "dialogs.extended.marketAdvice.hub")}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="flex items-center gap-2 flex-wrap">
            <RhineInput
              label={t("dialogs.extended.marketAdvice.brokerFeeLabel")}
              type="number"
              step="0.1"
              min={0}
              max={20}
              placeholder={t("dialogs.extended.marketAdvice.defaultPlaceholder")}
              value={brokerInput}
              onChange={(e) => setBrokerInput(e.target.value)}
              className="w-24"
            />
            <RhineInput
              label={t("dialogs.extended.marketAdvice.salesTaxLabel")}
              type="number"
              step="0.1"
              min={0}
              max={20}
              placeholder={t("dialogs.extended.marketAdvice.defaultPlaceholder")}
              value={taxInput}
              onChange={(e) => setTaxInput(e.target.value)}
              className="w-24"
            />
            <RhineInput
              label={t("dialogs.extended.marketAdvice.thinMarketLabel")}
              type="number"
              min={0}
              value={minVolInput}
              onChange={(e) => setMinVolInput(e.target.value)}
              className="w-20"
            />
            <RhineButton
              size="compact"
              variant="primary"
              disabled={!activeTypeId || loading}
              onClick={() => {
                if (activeTypeId) void fetchAdvice(activeTypeId, hub, brokerInput, taxInput, minVolInput);
              }}
            >
              {loading
                ? t("dialogs.extended.marketAdvice.calculating")
                : t("dialogs.extended.marketAdvice.recalculate")}
            </RhineButton>
          </div>
        </div>

        {/* 主体 */}
        {!activeTypeId ? (
          <div className="flex-1 flex flex-col items-center justify-center gap-1.5 text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px] p-8 text-center">
            <span>{t("dialogs.extended.marketAdvice.emptyTitle")}</span>
            <span style={{ fontSize: "var(--fs-sm)" }}>
              {t("dialogs.extended.marketAdvice.emptyHint")}
            </span>
          </div>
        ) : loading ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)]">
            {t("dialogs.extended.marketAdvice.loading")}
          </div>
        ) : !hasAdvice ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)] border border-dashed border-[var(--border)] rounded-[2px] p-8 text-center">
            {t("dialogs.extended.marketAdvice.noData")}
          </div>
        ) : (
          <div className="flex-1 min-h-0 overflow-auto space-y-2.5 pr-1">
            {/* 头部 + Verdict */}
            <div className="flex items-center justify-between gap-2 px-3 py-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
              <div className="flex items-center gap-2 min-w-0">
                <img
                  src={`/api/icons/${activeTypeId}.png`}
                  alt=""
                  className="w-7 h-7 shrink-0 object-contain"
                  onError={(e) => {
                    (e.currentTarget as HTMLImageElement).style.visibility = "hidden";
                  }}
                />
                <div className="min-w-0">
                  <div className="font-semibold text-[var(--text-bright)] truncate">{displayName}</div>
                  <div className="font-mono text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                    #{activeTypeId} · {advice?.region || hub}
                  </div>
                </div>
              </div>
              <div className="font-bold shrink-0" style={{ color: adviceTokenColor(advice?.token), fontSize: "var(--fs-md)" }}>
                {advice?.title || advice?.verdict}
              </div>
            </div>

            {/* 1-tick 建议价高亮 */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              <div className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                  {t("dialogs.extended.marketAdvice.suggestedBuyLabel")}
                </div>
                <div className="font-mono font-semibold text-[var(--accent-green)] tabular-nums">
                  {fmtAdvicePrice(advice?.suggestedBuyPrice)}
                </div>
              </div>
              <div className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                  {t("dialogs.extended.marketAdvice.suggestedSellLabel")}
                </div>
                <div className="font-mono font-semibold text-[var(--accent-red)] tabular-nums">
                  {fmtAdvicePrice(advice?.suggestedSellPrice)}
                </div>
              </div>
              <div className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                  {t("dialogs.extended.marketAdvice.netGrossSpreadLabel")}
                </div>
                <div
                  className={`font-mono font-semibold tabular-nums ${
                    (advice?.net_spread_pct ?? 0) > 0 ? "text-[var(--accent-green)]" : "text-[var(--text-primary)]"
                  }`}
                >
                  {fmtAdvicePct(advice?.net_spread_pct)} / {fmtAdvicePct(advice?.spreadPct)}
                </div>
              </div>
              <div className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                  {t("dialogs.extended.marketAdvice.percentileLabel")}
                </div>
                <div className="font-mono font-semibold text-[var(--text-bright)] tabular-nums">
                  {advice?.percentile_90d == null ? "—" : `${Number(advice.percentile_90d).toFixed(1)}%`}
                </div>
              </div>
            </div>

            {/* 关键数字 */}
            <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1.5">
              <div className="font-semibold text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                {t("dialogs.extended.marketAdvice.keyFigures")}
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-1" style={{ fontSize: "var(--fs-sm)" }}>
                <div className="flex justify-between gap-2">
                  <span className="text-[var(--text-secondary)]">
                    {t("dialogs.extended.marketAdvice.spreadLabel")}
                  </span>
                  <span className="font-mono text-[var(--text-primary)]">{fmtAdvicePct(advice?.spreadPct)}</span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-[var(--text-secondary)]">
                    {t("dialogs.extended.marketAdvice.roundTripFeesLabel")}
                  </span>
                  <span className="font-mono text-[var(--text-primary)]">{fmtAdvicePct(advice?.roundTripFeePct)}</span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-[var(--text-secondary)]">
                    {t("dialogs.extended.marketAdvice.avgDailyVolumeLabel")}
                  </span>
                  <span className="font-mono text-[var(--text-primary)]">
                    {advice?.dayVolume == null ? "—" : fmtNum(advice.dayVolume, 2)}
                  </span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-[var(--text-secondary)]">
                    {t("dialogs.extended.marketAdvice.safeDailyVolumeLabel")}
                  </span>
                  <span className="font-mono text-[var(--text-primary)]">
                    {advice?.safe_daily_volume == null ? "—" : fmtNum(advice.safe_daily_volume, 1)}
                  </span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-[var(--text-secondary)]">
                    {t("dialogs.extended.marketAdvice.sellQueueLabel")}
                  </span>
                  <span className="font-mono text-[var(--text-primary)]">
                    {advice?.orderVolume == null
                      ? "—"
                      : t("dialogs.extended.marketAdvice.orderQueueValue", {
                          volume: fmtNum(advice.orderVolume),
                          turnover:
                            advice.turnDays == null
                              ? ""
                              : t("dialogs.extended.marketAdvice.orderQueueTurnover", {
                                  days: Number(advice.turnDays).toFixed(1),
                                }),
                        })}
                  </span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-[var(--text-secondary)]">
                    {t("dialogs.extended.marketAdvice.turnoverDaysLabel")}
                  </span>
                  <span className="font-mono text-[var(--text-primary)]">
                    {advice?.turnDays == null
                      ? "—"
                      : t("dialogs.extended.marketAdvice.turnoverDaysValue", {
                          days: Number(advice.turnDays).toFixed(2),
                        })}
                  </span>
                </div>
              </div>
            </div>

            {/* 买 / 卖建议 */}
            <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1.5">
              <div className="font-semibold text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                {t("dialogs.extended.marketAdvice.buySellAdvice")}
              </div>
              <div className="text-[var(--text-primary)] leading-relaxed">{advice?.buyAdvice || "—"}</div>
              <div className="text-[var(--text-primary)] leading-relaxed">{advice?.sellAdvice || "—"}</div>
            </div>

            {/* 依据 */}
            {Array.isArray(advice?.reasons) && advice.reasons.length > 0 && (
              <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1">
                <div className="font-semibold text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                  {t("dialogs.extended.marketAdvice.rationale")}
                </div>
                <ul className="space-y-1 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                  {advice.reasons.map((r, i) => (
                    <li key={i} className="leading-relaxed">
                      · {r}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* 口径 + 免责声明 */}
            <div className="text-[var(--text-secondary)] px-1" style={{ fontSize: "var(--fs-xs)" }}>
              {t("dialogs.extended.marketAdvice.disclaimer", {
                caliber: advice?.caliber || t("dialogs.extended.marketAdvice.defaultCaliber"),
              })}
            </div>
          </div>
        )}
      </div>
    </RhineDialog>
  );
};
