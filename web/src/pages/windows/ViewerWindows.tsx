/**
 * 10 个独立 OS 置顶查看器窗口页面（全部通过 useSearchParams 读取参数并直连后端 API）。
 */

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { dispatchAskAiFromToolWindow, formatBlueprintGameName } from "../../lib/desktop";
import { TRADE_HUBS } from "../../theme/tokens";
import { ItemIcon, RhineIcon } from "../../components/ui/RhineIcon";
import { RhineButton } from "../../components/ui/RhineControls";
import { RhineContextMenu, type RhineMenuItem } from "../../components/ui/RhineContextMenu";
import { StandaloneToolWindowShell, useCopyFeedback } from "./StandaloneToolWindowShell";

function fmtDurationSec(sec: number): string {
  const total = Math.max(0, Math.round(sec));
  if (total === 0) return "0s";
  const d = Math.floor(total / 86400);
  const h = Math.floor((total % 86400) / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const parts: string[] = [];
  if (d > 0) parts.push(`${d}天`);
  if (h > 0) parts.push(`${h}时`);
  if (m > 0) parts.push(`${m}分`);
  if (s > 0 && d === 0) parts.push(`${s}秒`);
  return parts.join("");
}

function fmtPrice(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  const n = Number(value);
  if (Math.abs(n) >= 1) {
    return n.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  return n.toFixed(6).replace(/0+$/, "").replace(/\.$/, "") || "0";
}

function fmtPct(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  return `${Number(value).toFixed(2)}%`;
}

function parseIntParam(raw: string | null, fallback = 0): number {
  const n = Number(raw);
  return Number.isFinite(n) ? Math.trunc(n) : fallback;
}

const INPUT_CLS =
  "h-7 px-2 text-[12px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]";

type SortDir = "asc" | "desc";

/** 通用表格排序状态与指示器 hook，空值排在末尾，字符串按中文 localeCompare 比较。 */
function useTableSort<K extends string>(defaultKey: K, defaultDir: SortDir = "desc") {
  const [sortKey, setSortKey] = useState<K>(defaultKey);
  const [sortDir, setSortDir] = useState<SortDir>(defaultDir);

  const toggleSort = useCallback(
    (key: K, preferDir: SortDir = "desc") => {
      if (sortKey === key) {
        setSortDir((d) => (d === "asc" ? "desc" : "asc"));
      } else {
        setSortKey(key);
        setSortDir(preferDir);
      }
    },
    [sortKey]
  );

  const indicator = useCallback(
    (key: K) =>
      sortKey === key ? (
        <span className="ml-0.5 text-[10px] text-[var(--primary)]">{sortDir === "asc" ? "▲" : "▼"}</span>
      ) : null,
    [sortKey, sortDir]
  );

  return { sortKey, sortDir, toggleSort, indicator };
}

function compareSortValues(
  a: number | string | null | undefined,
  b: number | string | null | undefined,
  dir: SortDir
): number {
  const aNil = a === null || a === undefined || (typeof a === "number" && Number.isNaN(a));
  const bNil = b === null || b === undefined || (typeof b === "number" && Number.isNaN(b));
  if (aNil && bNil) return 0;
  if (aNil) return 1;
  if (bNil) return -1;
  const factor = dir === "asc" ? 1 : -1;
  if (typeof a === "string" || typeof b === "string") {
    return String(a).localeCompare(String(b), "zh-CN") * factor;
  }
  return (a - b) * factor;
}

/** 将表头与二维行数据序列化为 RFC 4180 CSV 文本。 */
function toCsvText(headers: string[], rows: (string | number | null | undefined)[][]): string {
  const esc = (v: string | number | null | undefined) => {
    const s = v === null || v === undefined ? "" : String(v);
    return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [headers.map(esc).join(","), ...rows.map((r) => r.map(esc).join(","))].join("\n");
}

interface QuickPlanOption {
  id: number;
  product_type_id?: number;
  blueprint_type_id?: number;
  product_name?: string;
  bp_name?: string;
  runs?: number;
  me_level?: number;
  activity?: string;
  _synthetic?: boolean;
}

/** 独立查看窗顶栏紧凑计划切换器：切换后直接替换 URL 参数，无需重开新窗。 */
const PlanQuickSwitcher: React.FC<{
  value: string;
  mode: "plan" | "product" | "blueprint";
  onSelect: (plan: QuickPlanOption) => void;
}> = ({ value, mode, onSelect }) => {
  const [plans, setPlans] = useState<QuickPlanOption[]>([]);

  useEffect(() => {
    let alive = true;
    void apiGet<{ items?: QuickPlanOption[] }>("/api/industry/plans")
      .then((res) => {
        if (!alive) return;
        const list = (Array.isArray(res.items) ? res.items : []).filter((p) => !p._synthetic && p.id > 0);
        const filtered =
          mode === "blueprint"
            ? list.filter((p) => Number(p.blueprint_type_id ?? 0) > 0)
            : mode === "product"
            ? list.filter((p) => Number(p.product_type_id ?? 0) > 0)
            : list;
        setPlans(filtered);
      })
      .catch(() => {
        if (alive) setPlans([]);
      });
    return () => {
      alive = false;
    };
  }, [mode]);

  if (plans.length <= 1) return null;

  return (
    <select
      aria-label="切换计划"
      title="快速切换其他生产计划"
      value={value}
      onChange={(e) => {
        const picked = plans.find((p) => String(p.id) === e.target.value);
        if (picked) onSelect(picked);
      }}
      className="h-6 max-w-[190px] px-1.5 text-[11px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
    >
      <option value="">切换计划...</option>
      {plans.map((p) => {
        const label =
          mode === "blueprint"
            ? p.bp_name || p.product_name || `#${p.blueprint_type_id}`
            : p.product_name || p.bp_name || `#${p.id}`;
        return (
          <option key={p.id} value={String(p.id)}>
            #{p.id} {label}
          </option>
        );
      })}
    </select>
  );
};

/* ============================================================================
 * 1. PlanMaterialsWindow (/window/plan-materials?typeId=&runs=&me=&name=)
 * ========================================================================== */
interface PlanMatItem {
  type_id: number;
  name: string;
  required: number;
  stock: number;
  missing: number;
  unit_price: number;
}

export const PlanMaterialsWindow: React.FC = () => {
  const [sp, setSearchParams] = useSearchParams();
  const typeId = parseIntParam(sp.get("typeId"), 0);
  const runs = Math.max(1, parseIntParam(sp.get("runs"), 1));
  const me = Math.min(10, Math.max(0, parseIntParam(sp.get("me"), 0)));
  const itemName = sp.get("name") || (typeId ? `#${typeId}` : "未知物品");
  const toolKey = `plan-materials:${typeId}:${runs}:${me}`;
  const { copyNotice, copyText } = useCopyFeedback();

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [items, setItems] = useState<PlanMatItem[]>([]);
  const { sortKey, sortDir, toggleSort, indicator } = useTableSort<
    "name" | "required" | "stock" | "missing" | "unit_price"
  >("missing", "desc");

  const load = useCallback(async () => {
    if (!typeId) {
      setItems([]);
      return;
    }
    setLoading(true);
    setError("");
    try {
      const [itemRes, invRes] = await Promise.all([
        apiGet<{
          bom_materials?: {
            type_id: number;
            name?: string;
            zh_name?: string;
            quantity?: number;
            qty?: number;
            sell_price?: number;
            jita_sell?: number;
          }[];
        }>(`/api/query/item/${typeId}`),
        apiGet<{ items?: { type_id: number; quantity: number }[] }>("/api/inventory/items?limit=2000").catch(
          () => ({ items: [] })
        ),
      ]);
      const stockMap = new Map<number, number>();
      for (const it of invRes.items ?? []) {
        stockMap.set(it.type_id, (stockMap.get(it.type_id) ?? 0) + Number(it.quantity ?? 0));
      }
      const meFactor = 1 - me / 100;
      const list: PlanMatItem[] = (itemRes.bom_materials ?? []).map((m) => {
        const base = Math.max(1, Number(m.quantity ?? m.qty ?? 1));
        const req = Math.max(runs, Math.ceil(base * runs * meFactor));
        const stk = stockMap.get(m.type_id) ?? 0;
        return {
          type_id: m.type_id,
          name: m.zh_name || m.name || `#${m.type_id}`,
          required: req,
          stock: stk,
          missing: Math.max(0, req - stk),
          unit_price: Number(m.sell_price ?? m.jita_sell ?? 0),
        };
      });
      setItems(list);
    } catch (err) {
      setError(`加载制造材料失败：${String(err)}`);
      setItems([]);
    } finally {
      setLoading(false);
    }
  }, [typeId, runs, me]);

  useEffect(() => {
    void load();
  }, [load]);

  const missingItems = useMemo(() => items.filter((x) => x.missing > 0), [items]);
  const missingCost = useMemo(
    () => missingItems.reduce((s, x) => s + x.missing * x.unit_price, 0),
    [missingItems]
  );

  const sortedItems = useMemo(
    () => [...items].sort((a, b) => compareSortValues(a[sortKey], b[sortKey], sortDir)),
    [items, sortKey, sortDir]
  );

  return (
    <StandaloneToolWindowShell
      toolKey={toolKey}
      title="制造材料"
      subtitle={`${itemName} × ${runs} 流程 (ME ${me})`}
      headerActions={
        <PlanQuickSwitcher
          value=""
          mode="product"
          onSelect={(p) =>
            setSearchParams(
              {
                typeId: String(p.product_type_id ?? 0),
                runs: String(p.runs ?? 1),
                me: String(p.me_level ?? 0),
                name: p.product_name || "",
              },
              { replace: true }
            )
          }
        />
      }
      onRefresh={() => void load()}
      copyNotice={copyNotice}
      statusText={`共 ${items.length} 种 · 缺料 ${missingItems.length} 种 · 补购估值 ${fmtIsk(missingCost, 2)} ISK`}
      footerActions={
        <>
          <RhineButton
            size="compact"
            disabled={sortedItems.length === 0}
            onClick={() => {
              const csv = toCsvText(
                ["原料名称", "需求量", "机库库存", "缺口量", "单价"],
                sortedItems.map((m) => [m.name, m.required, m.stock, m.missing, m.unit_price])
              );
              void copyText(csv, `制造材料 CSV (${sortedItems.length} 行)`);
            }}
          >
            复制 CSV
          </RhineButton>
          <RhineButton
            size="compact"
            variant="primary"
            disabled={missingItems.length === 0}
            onClick={() => {
              const txt = missingItems.map((m) => `${m.name}\t${m.missing}`).join("\n");
              void copyText(txt, `缺料清单 (${missingItems.length} 种)`);
            }}
          >
            复制缺料清单
          </RhineButton>
        </>
      }
    >
      <div className="flex-1 min-h-0 flex flex-col p-3 gap-2 text-[12px]">
        <div className="flex items-center justify-between px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
          <span className="text-[var(--text-secondary)]">
            共 {items.length} 种原料 · 缺料 <b className="text-[var(--accent-red)]">{missingItems.length}</b> 种
          </span>
          <span className="font-mono text-[var(--primary)]">预计补购：{fmtIsk(missingCost, 2)} ISK</span>
        </div>

        {error && (
          <div className="px-2.5 py-1.5 text-[var(--accent-red)] bg-[var(--accent-red)]/10 border border-[var(--accent-red)]/40 rounded-[2px]">
            {error}
          </div>
        )}

        <div className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
          {loading ? (
            <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
              正在核算原料与机库余量...
            </div>
          ) : items.length === 0 ? (
            <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
              无底层制造原料记录
            </div>
          ) : (
            <table className="w-full text-left border-collapse">
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[11px] text-[var(--text-secondary)] border-b border-[var(--border)] select-none">
                <tr>
                  <th className="px-2.5 py-1.5 cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("name", "asc")}>
                    原料名称{indicator("name")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right w-28 cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("required")}>
                    需求量{indicator("required")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right w-28 cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("stock")}>
                    机库库存{indicator("stock")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right w-28 cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("missing")}>
                    缺口量{indicator("missing")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right w-28 cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("unit_price")}>
                    单价{indicator("unit_price")}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]/40">
                {sortedItems.map((m) => (
                  <tr key={m.type_id} className="hover:bg-[var(--row-hover-bg)]">
                    <td
                      className="px-2.5 py-1.5 text-[var(--text-bright)] cursor-pointer"
                      onDoubleClick={() => void copyText(m.name)}
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <ItemIcon typeId={m.type_id} size={18} />
                        <span className="truncate">{m.name}</span>
                      </div>
                    </td>
                    <td
                      className="px-2.5 py-1.5 text-right font-mono cursor-pointer"
                      onDoubleClick={() => void copyText(String(m.required))}
                    >
                      {fmtNum(m.required)}
                    </td>
                    <td
                      className="px-2.5 py-1.5 text-right font-mono text-[var(--accent-green)] cursor-pointer"
                      onDoubleClick={() => void copyText(String(m.stock))}
                    >
                      {fmtNum(m.stock)}
                    </td>
                    <td
                      className={`px-2.5 py-1.5 text-right font-mono cursor-pointer ${
                        m.missing > 0 ? "text-[var(--accent-red)] font-semibold" : "text-[var(--text-secondary)]"
                      }`}
                      onDoubleClick={() => void copyText(m.missing > 0 ? String(m.missing) : "")}
                    >
                      {m.missing > 0 ? fmtNum(m.missing) : "已备足"}
                    </td>
                    <td
                      className="px-2.5 py-1.5 text-right font-mono text-[var(--text-secondary)] cursor-pointer"
                      onDoubleClick={() => void copyText(String(m.unit_price))}
                    >
                      {m.unit_price > 0 ? fmtIsk(m.unit_price, 2) : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </StandaloneToolWindowShell>
  );
};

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

interface SuggestItem {
  type_id: number;
  zh_name?: string;
  en_name?: string;
  name?: string;
  icon_url?: string;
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

/* ============================================================================
 * 3. CompareItemsWindow (/window/compare?items=&mode=&hub=)
 * ========================================================================== */
type CompareMode = "manufacturing" | "trade" | "reaction";

interface CompareInputItem {
  type_id: number;
  name?: string;
}

interface CompareColumn {
  title: string;
  width: number;
  key: string;
}

interface CompareResultRow {
  type_id: number;
  name: string;
  icon_url?: string;
  status?: string;
  [key: string]: unknown;
}

interface CompareResponse {
  mode: CompareMode;
  hub: string;
  columns: CompareColumn[];
  rows: CompareResultRow[];
  valid_count: number;
  best: CompareResultRow | null;
  csv_text?: string;
}

const COMPARE_MODE_LABELS: { key: CompareMode; label: string }[] = [
  { key: "manufacturing", label: "制造" },
  { key: "trade", label: "贸易" },
  { key: "reaction", label: "反应" },
];

const COMPARE_STATUS_TEXT: Record<string, string> = {
  no_blueprint: "无蓝图",
  no_price: "无价格",
  no_materials: "无材料",
  no_depth: "市场无买单",
};

function formatCompareCell(key: string, value: unknown): string {
  if (value === null || value === undefined || value === "") return key === "status" ? "正常" : "—";
  if (key === "status") return COMPARE_STATUS_TEXT[String(value)] ?? String(value);
  if (key === "name") return String(value);
  if (typeof value === "number") {
    if (key === "margin") return `${value.toFixed(2)}%`;
    if (key === "score" || key === "runs_per_day") return value.toFixed(2);
    return fmtIsk(value, 2);
  }
  return String(value);
}

function parseCompareItemsParam(raw: string | null): CompareInputItem[] {
  if (!raw) return [];
  const trimmed = raw.trim();
  if (!trimmed) return [];
  try {
    const parsed = JSON.parse(trimmed);
    if (Array.isArray(parsed)) {
      return parsed
        .map((x): CompareInputItem | null => {
          if (typeof x === "number") return { type_id: x, name: `#${x}` };
          if (x && typeof x === "object" && "type_id" in x) {
            const tid = Number((x as { type_id: unknown }).type_id);
            const nm = String((x as { name?: unknown }).name ?? "");
            return Number.isFinite(tid) && tid > 0 ? { type_id: tid, name: nm || `#${tid}` } : null;
          }
          return null;
        })
        .filter((x): x is CompareInputItem => x !== null);
    }
  } catch {
    // fallback to comma-separated IDs
  }
  return trimmed
    .split(",")
    .map((s) => Number(s.trim()))
    .filter((n) => Number.isFinite(n) && n > 0)
    .map((tid) => ({ type_id: tid, name: `#${tid}` }));
}

export const CompareItemsWindow: React.FC = () => {
  const [sp] = useSearchParams();
  const initialModeRaw = sp.get("mode");
  const initialMode: CompareMode =
    initialModeRaw === "trade" || initialModeRaw === "reaction" ? initialModeRaw : "manufacturing";
  const initialHub = sp.get("hub") || "Jita";
  const [items, setItems] = useState<CompareInputItem[]>(() => parseCompareItemsParam(sp.get("items")));
  const [mode, setMode] = useState<CompareMode>(initialMode);
  const [hub, setHub] = useState<string>(initialHub);
  const [buyHub, setBuyHub] = useState<string>(initialHub);
  const [sellHub, setSellHub] = useState<string>(initialHub);
  const [buySide, setBuySide] = useState<"buy" | "sell">("sell");
  const [sellSide, setSellSide] = useState<"buy" | "sell">("sell");
  const [characters, setCharacters] = useState<string[]>([]);
  const [charName, setCharName] = useState("");
  const [me, setMe] = useState(0);
  const [te, setTe] = useState(0);
  const [tax, setTax] = useState(0);
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SuggestItem[]>([]);
  const [comparing, setComparing] = useState(false);
  const [error, setError] = useState("");
  const [statusText, setStatusText] = useState("");
  const [result, setResult] = useState<CompareResponse | null>(null);
  const [rowMenu, setRowMenu] = useState<{ x: number; y: number; row: CompareResultRow } | null>(null);
  const { copyNotice, copyText } = useCopyFeedback();

  useEffect(() => {
    void apiGet<{ names?: string[] }>("/api/system/characters")
      .then((res) => {
        const names = Array.isArray(res.names) ? res.names : [];
        setCharacters(names);
        setCharName((prev) => (prev && names.includes(prev) ? prev : names[0] ?? ""));
      })
      .catch(() => setCharacters([]));
  }, []);

  useEffect(() => {
    const kw = query.trim();
    if (!kw) {
      setHits([]);
      return;
    }
    const t = window.setTimeout(() => {
      void apiGet<SuggestItem[]>(`/api/query/suggest?q=${encodeURIComponent(kw)}&limit=12`)
        .then((res) => setHits(Array.isArray(res) ? res : []))
        .catch(() => setHits([]));
    }, 220);
    return () => window.clearTimeout(t);
  }, [query]);

  const addItem = (hit: SuggestItem) => {
    if (items.some((x) => x.type_id === hit.type_id)) {
      setQuery("");
      setHits([]);
      return;
    }
    const name = hit.zh_name || hit.name || hit.en_name || `#${hit.type_id}`;
    setItems((prev) => [...prev, { type_id: hit.type_id, name }]);
    setQuery("");
    setHits([]);
  };

  const runCompare = useCallback(async () => {
    if (items.length === 0) return;
    setComparing(true);
    setError("");
    setStatusText("正在计算对比结果...");
    try {
      const res = await apiSend<CompareResponse>("POST", "/api/query/compare", {
        items,
        mode,
        hub,
        buy_hub: mode === "trade" ? buyHub : hub,
        sell_hub: mode === "trade" ? sellHub : hub,
        buy_side: buySide,
        sell_side: sellSide,
        char_name: charName,
        me,
        te,
        tax,
      });
      setResult(res);
      const bestText = res.best ? ` · 最优项：${res.best.name}` : "";
      setStatusText(`对比完成：共 ${res.rows.length} 项（有效 ${res.valid_count} 项）${bestText}`);
    } catch (err) {
      setResult(null);
      setError(`对比计算失败：${String(err)}`);
      setStatusText("");
    } finally {
      setComparing(false);
    }
  }, [items, mode, hub, buyHub, sellHub, buySide, sellSide, charName, me, te, tax]);

  useEffect(() => {
    if (items.length > 0 && !result && !comparing && sp.get("items")) {
      void runCompare();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleDownloadCsv = () => {
    const csvText = result?.csv_text;
    if (!csvText) return;
    const blob = new Blob([`\uFEFF${csvText}`], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `compare_${mode}_${hub}.csv`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    setStatusText("已导出 CSV 文件");
  };

  const bestId = result?.best?.type_id ?? null;

  return (
    <StandaloneToolWindowShell
      toolKey="compare"
      title="批量对比"
      subtitle={`${items.length} 项物品 · ${COMPARE_MODE_LABELS.find((m) => m.key === mode)?.label ?? mode}`}
      onRefresh={items.length > 0 ? () => void runCompare() : undefined}
      copyNotice={copyNotice}
      statusText={statusText || `已添加 ${items.length} 项物品`}
      footerActions={
        <>
          <RhineButton
            size="compact"
            disabled={!result?.csv_text}
            onClick={() => result?.csv_text && void copyText(result.csv_text, "全部 CSV")}
          >
            复制 CSV
          </RhineButton>
          <RhineButton size="compact" disabled={!result?.csv_text} onClick={handleDownloadCsv}>
            导出 CSV
          </RhineButton>
        </>
      }
    >
      <div className="flex-1 min-h-0 flex flex-col p-3 gap-2 text-[12px]">
        <div className="flex items-center gap-2">
          <div className="relative flex-1">
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && hits.length > 0) addItem(hits[0]);
              }}
              placeholder="搜索物品名称或 Type ID 加入对比..."
              className={`${INPUT_CLS} w-full`}
            />
            {hits.length > 0 && (
              <div className="absolute left-0 right-0 top-full mt-1 z-30 max-h-48 overflow-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-xl">
                {hits.map((h) => (
                  <button
                    key={h.type_id}
                    type="button"
                    onClick={() => addItem(h)}
                    className="w-full text-left px-2.5 py-1.5 hover:bg-[var(--bg-hover)] flex items-center justify-between gap-2 cursor-pointer"
                  >
                    <span className="truncate text-[var(--text-bright)]">
                      {h.zh_name || h.name || h.en_name}
                    </span>
                    <span className="font-mono text-[10px] text-[var(--text-secondary)]">#{h.type_id}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
          <RhineButton size="compact" variant="primary" disabled={hits.length === 0} onClick={() => hits[0] && addItem(hits[0])}>
            添加
          </RhineButton>
          <RhineButton
            size="compact"
            disabled={items.length === 0}
            onClick={() => {
              setItems([]);
              setResult(null);
              setStatusText("");
            }}
          >
            清空
          </RhineButton>
        </div>

        {items.length > 0 && (
          <div className="flex flex-wrap gap-1.5 p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] max-h-20 overflow-auto">
            {items.map((it, idx) => (
              <span
                key={it.type_id}
                className="inline-flex items-center gap-1 px-2 py-0.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[11px]"
              >
                <span className="text-[var(--text-secondary)]">{idx + 1}.</span>
                <span className="truncate max-w-[160px]">{it.name || `#${it.type_id}`}</span>
                <button
                  type="button"
                  onClick={() => setItems((prev) => prev.filter((x) => x.type_id !== it.type_id))}
                  className="ml-0.5 text-[var(--text-secondary)] hover:text-[var(--accent-red)] cursor-pointer"
                >
                  ×
                </button>
              </span>
            ))}
          </div>
        )}

        <div className="flex items-center gap-2 flex-wrap p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
          <div className="inline-flex border border-[var(--border)] rounded-[2px] overflow-hidden">
            {COMPARE_MODE_LABELS.map((m) => (
              <button
                key={m.key}
                type="button"
                onClick={() => {
                  setMode(m.key);
                  setResult(null);
                }}
                className={`px-2.5 py-1 text-[11px] cursor-pointer ${
                  mode === m.key
                    ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-medium"
                    : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-bright)]"
                }`}
              >
                {m.label}
              </button>
            ))}
          </div>

          {mode === "trade" ? (
            <>
              <select value={buyHub} onChange={(e) => setBuyHub(e.target.value)} className={INPUT_CLS}>
                {TRADE_HUBS.map((h) => (
                  <option key={h.name} value={h.name}>买: {h.name}</option>
                ))}
              </select>
              <select
                value={buySide}
                onChange={(e) => setBuySide(e.target.value === "buy" ? "buy" : "sell")}
                className={INPUT_CLS}
              >
                <option value="sell">卖单价</option>
                <option value="buy">买单价</option>
              </select>
              <select value={sellHub} onChange={(e) => setSellHub(e.target.value)} className={INPUT_CLS}>
                {TRADE_HUBS.map((h) => (
                  <option key={h.name} value={h.name}>卖: {h.name}</option>
                ))}
              </select>
              <select
                value={sellSide}
                onChange={(e) => setSellSide(e.target.value === "buy" ? "buy" : "sell")}
                className={INPUT_CLS}
              >
                <option value="sell">卖单价</option>
                <option value="buy">买单价</option>
              </select>
            </>
          ) : (
            <select value={hub} onChange={(e) => setHub(e.target.value)} className={INPUT_CLS}>
              {TRADE_HUBS.map((h) => (
                <option key={h.name} value={h.name}>{h.label}</option>
              ))}
            </select>
          )}

          <select
            value={charName}
            onChange={(e) => setCharName(e.target.value)}
            className={`${INPUT_CLS} max-w-[140px]`}
          >
            <option value="">（默认角色）</option>
            {characters.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>

          {mode === "manufacturing" && (
            <>
              <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
                <span>ME</span>
                <input
                  type="number"
                  min={0}
                  max={10}
                  value={me}
                  onChange={(e) => setMe(Math.min(10, Math.max(0, Number(e.target.value) || 0)))}
                  className={`${INPUT_CLS} w-14 font-mono`}
                />
              </label>
              <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
                <span>TE</span>
                <input
                  type="number"
                  min={0}
                  max={20}
                  value={te}
                  onChange={(e) => setTe(Math.min(20, Math.max(0, Number(e.target.value) || 0)))}
                  className={`${INPUT_CLS} w-14 font-mono`}
                />
              </label>
            </>
          )}

          <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
            <span>税%</span>
            <input
              type="number"
              step="0.1"
              min={0}
              max={100}
              value={tax}
              onChange={(e) => setTax(Math.min(100, Math.max(0, Number(e.target.value) || 0)))}
              className={`${INPUT_CLS} w-16 font-mono`}
            />
          </label>

          <div className="ml-auto">
            <RhineButton size="compact" variant="primary" disabled={items.length === 0 || comparing} onClick={() => void runCompare()}>
              {comparing ? "计算中..." : "开始对比"}
            </RhineButton>
          </div>
        </div>

        {error && (
          <div className="px-2.5 py-1.5 text-[var(--accent-red)] bg-[var(--accent-red)]/10 border border-[var(--accent-red)]/40 rounded-[2px]">
            {error}
          </div>
        )}

        <div className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
          {!result ? (
            <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
              {items.length === 0 ? "添加物品后点击「开始对比」" : "点击「开始对比」生成横向对比矩阵"}
            </div>
          ) : (
            <table className="w-full text-left border-collapse">
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[11px] text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  {result.columns.map((col) => (
                    <th
                      key={col.key}
                      className={`px-2.5 py-1.5 whitespace-nowrap ${
                        col.key === "name" ? "text-left min-w-[180px]" : "text-right"
                      }`}
                    >
                      {col.title}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {result.rows.map((row, idx) => {
                  const isBest = bestId !== null && row.type_id === bestId && !row.status;
                  return (
                    <tr
                      key={row.type_id}
                      onContextMenu={(ev) => {
                        ev.preventDefault();
                        setRowMenu({ x: ev.clientX, y: ev.clientY, row });
                      }}
                      className={`border-b border-[var(--border)]/40 hover:bg-[var(--row-hover-bg)] ${
                        isBest ? "bg-[var(--accent-green)]/12" : idx % 2 === 1 ? "bg-[var(--row-stripe-bg)]" : ""
                      }`}
                    >
                      {result.columns.map((col) => {
                        const rawVal = row[col.key];
                        const formatted = formatCompareCell(col.key, rawVal);
                        if (col.key === "name") {
                          return (
                            <td
                              key={col.key}
                              className="px-2.5 py-1.5 cursor-pointer"
                              onDoubleClick={() => void copyText(row.name)}
                            >
                              <div className="flex items-center gap-2 min-w-0">
                                <ItemIcon typeId={row.type_id} url={row.icon_url} size={18} />
                                <span className="truncate text-[var(--text-bright)] font-medium">{row.name}</span>
                                {isBest && (
                                  <span className="px-1.5 py-0.5 text-[10px] rounded-[2px] bg-[var(--accent-green)]/20 text-[var(--accent-green)]">
                                    最优
                                  </span>
                                )}
                              </div>
                            </td>
                          );
                        }
                        const isProfitCol = col.key === "profit" || col.key === "gross_profit" || col.key === "margin";
                        const numVal = typeof rawVal === "number" ? rawVal : null;
                        const colorCls =
                          isProfitCol && numVal !== null
                            ? numVal > 0
                              ? "text-[var(--accent-green)]"
                              : numVal < 0
                              ? "text-[var(--accent-red)]"
                              : "text-[var(--text-primary)]"
                            : col.key === "status" && rawVal
                            ? "text-[var(--accent-yellow)]"
                            : "text-[var(--text-primary)]";
                        return (
                          <td
                            key={col.key}
                            className={`px-2.5 py-1.5 text-right font-mono tabular-nums whitespace-nowrap cursor-pointer ${colorCls}`}
                            onDoubleClick={() => void copyText(formatted)}
                          >
                            {formatted}
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
      </div>

      <RhineContextMenu
        open={Boolean(rowMenu)}
        x={rowMenu?.x ?? 0}
        y={rowMenu?.y ?? 0}
        onClose={() => setRowMenu(null)}
        items={
          rowMenu
            ? ([
                {
                  key: "copy-name",
                  label: "复制名称",
                  icon: "copy",
                  onClick: () => void copyText(rowMenu.row.name),
                },
                {
                  key: "copy-id",
                  label: `复制 Type ID (${rowMenu.row.type_id})`,
                  icon: "copy",
                  onClick: () => void copyText(String(rowMenu.row.type_id)),
                },
                {
                  key: "copy-row",
                  label: "复制本行 TSV",
                  icon: "file-text",
                  disabled: !result,
                  onClick: () => {
                    if (!result) return;
                    const line = result.columns
                      .map((c) => formatCompareCell(c.key, rowMenu.row[c.key]))
                      .join("\t");
                    void copyText(line, `行 TSV: ${rowMenu.row.name}`);
                  },
                },
                {
                  key: "copy-csv",
                  label: "复制全部 CSV",
                  icon: "copy",
                  disabled: !result?.csv_text,
                  onClick: () => result?.csv_text && void copyText(result.csv_text, "全部 CSV"),
                },
                { key: "div", divider: true },
                {
                  key: "remove",
                  label: "移除",
                  danger: true,
                  onClick: () => {
                    const tid = rowMenu.row.type_id;
                    setItems((prev) => prev.filter((x) => x.type_id !== tid));
                    setResult((prev) =>
                      prev ? { ...prev, rows: prev.rows.filter((r) => r.type_id !== tid) } : null
                    );
                  },
                },
              ] satisfies RhineMenuItem[])
            : []
        }
      />
    </StandaloneToolWindowShell>
  );
};

/* ============================================================================
 * 4. CostBreakdownWindow (/window/cost-breakdown?planId=&name=) — 原版双栏
 * ========================================================================== */
interface CostMaterialRow {
  type_id?: number;
  name?: string;
  base_qty?: number;
  reduction_pct?: number;
  total_qty?: number;
  unit_price?: number;
  make_cost?: number | null;
  subtotal?: number;
}

interface RawPenetrationMaterial {
  type_id: number;
  name: string;
  qty: number;
  buy_price: number;
  sell_price: number;
  buy_subtotal: number;
  sell_subtotal: number;
}

interface RawPenetrationDto {
  total_out_qty: number;
  mat_hub: string;
  raw_buy_cost: number;
  raw_sell_cost: number;
  total_cost_buy: number;
  profit_buy: number;
  margin_buy_pct: number;
  total_cost_sell: number;
  profit_sell: number;
  margin_sell_pct: number;
  materials: RawPenetrationMaterial[];
}

interface CostBreakdownDto {
  plan_id: number;
  product_name?: string;
  runs?: number;
  parallels?: number;
  total_mult?: number;
  material_cost?: number;
  total_cost?: number;
  job_cost?: number;
  install_cost?: number;
  research_cost?: number;
  market_fee?: number;
  broker_fee?: number;
  sales_tax?: number;
  revenue?: number;
  profit?: number;
  margin?: number;
  market_margin?: number;
  isk_per_hour?: number;
  hours?: number;
  score?: number;
  daily_output?: number;
  price_context?: {
    mat_hub?: string;
    price_type_mat?: string;
    price_type_prod?: string;
    mat_mult?: number;
    prod_mult?: number;
  };
  raw_penetration?: RawPenetrationDto | null;
  materials?: CostMaterialRow[];
  metrics?: Record<string, unknown>;
}

export const CostBreakdownWindow: React.FC = () => {
  const [sp, setSearchParams] = useSearchParams();
  const planId = parseIntParam(sp.get("planId"), 0);
  const nameParam = sp.get("name") || "";
  const toolKey = `cost-breakdown:${planId}`;
  const { copyNotice, copyText } = useCopyFeedback();

  const [data, setData] = useState<CostBreakdownDto | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [matPriceOverride, setMatPriceOverride] = useState<"" | "tiered" | "buy" | "sell">("");
  const [viewTab, setViewTab] = useState<"direct" | "raw">("direct");
  const { sortKey: rawSortKey, sortDir: rawSortDir, toggleSort: toggleRawSort, indicator: rawIndicator } =
    useTableSort<"name" | "qty" | "buy_price" | "sell_price" | "buy_subtotal" | "sell_subtotal">(
      "buy_subtotal",
      "desc"
    );

  const load = useCallback(async () => {
    if (!planId) return;
    setLoading(true);
    setError("");
    try {
      const qs = matPriceOverride ? `?price_type_mat=${matPriceOverride}` : "";
      const res = await apiGet<CostBreakdownDto>(`/api/industry/plans/${planId}/cost-breakdown${qs}`);
      setData(res);
    } catch (err) {
      setError(String(err));
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [planId, matPriceOverride]);

  useEffect(() => {
    void load();
  }, [load]);

  const metrics = data?.metrics ?? {};
  const materials: CostMaterialRow[] = Array.isArray(data?.materials) ? data.materials : [];
  const jobCost = Number(data?.job_cost ?? metrics.job_cost ?? data?.install_cost ?? metrics.install_cost ?? 0);
  const brokerFee = Number(data?.broker_fee ?? metrics.broker_fee ?? 0);
  const salesTax = Number(data?.sales_tax ?? metrics.sales_tax ?? 0);
  const marketFee = Number(data?.market_fee ?? metrics.market_fee ?? brokerFee + salesTax);
  const researchCost = Number(data?.research_cost ?? 0);
  const revenue = Number(data?.revenue ?? metrics.revenue ?? metrics.sell_value ?? 0);
  const matCost = Number(data?.material_cost ?? metrics.material_cost ?? 0);
  const totalCost = Number(data?.total_cost ?? matCost + jobCost + marketFee + researchCost);
  const rawPen = data?.raw_penetration ?? null;
  const activePriceType = data?.price_context?.price_type_mat ?? (matPriceOverride || "sell");

  const sortedRawMaterials = useMemo(() => {
    const list = rawPen?.materials ?? [];
    return [...list].sort((a, b) => compareSortValues(a[rawSortKey], b[rawSortKey], rawSortDir));
  }, [rawPen, rawSortKey, rawSortDir]);

  const rawSaveVsDirect = rawPen ? matCost - rawPen.raw_buy_cost : 0;

  return (
    <StandaloneToolWindowShell
      toolKey={toolKey}
      title={`核算 — ${data?.product_name || nameParam || `#${planId}`}`}
      subtitle={`计划 #${planId} · 材料${activePriceType === "tiered" ? "智能分级" : activePriceType === "buy" ? "买单" : "卖单"}口径`}
      headerActions={
        <div className="flex items-center gap-1.5">
          <select
            aria-label="材料定价口径"
            title="切换材料定价口径（默认跟随顶栏设置）"
            value={matPriceOverride}
            onChange={(e) => setMatPriceOverride(e.target.value as "" | "tiered" | "buy" | "sell")}
            className="h-6 px-1.5 text-[11px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
          >
            <option value="">跟随顶栏({activePriceType === "tiered" ? "分级" : activePriceType === "buy" ? "买" : "卖"})</option>
            <option value="tiered">智能分级</option>
            <option value="buy">材料按买单</option>
            <option value="sell">材料按卖单(扫货)</option>
          </select>
          <PlanQuickSwitcher
            value={planId ? String(planId) : ""}
            mode="plan"
            onSelect={(p) =>
              setSearchParams({ planId: String(p.id), name: p.product_name || "" }, { replace: true })
            }
          />
        </div>
      }
      onRefresh={() => void load()}
      copyNotice={copyNotice}
      statusText={data ? `流程 ${fmtNum(data.runs)} · 并行 ${fmtNum(data.parallels)} · 总倍率 ${fmtNum(data.total_mult)} · 工时 ${Number(data.hours ?? 0).toFixed(2)}h` : undefined}
      footerActions={
        viewTab === "raw" && rawPen && sortedRawMaterials.length > 0 ? (
          <>
            <RhineButton
              size="compact"
              onClick={() => {
                const csv = toCsvText(
                  ["底层原料", "需求总量", "买单价", "卖单价", "买单小计", "卖单小计"],
                  sortedRawMaterials.map((m) => [m.name, m.qty, m.buy_price, m.sell_price, m.buy_subtotal, m.sell_subtotal])
                );
                void copyText(csv, `底料穿透 CSV (${sortedRawMaterials.length} 行)`);
              }}
            >
              复制 CSV
            </RhineButton>
            <RhineButton
              size="compact"
              variant="primary"
              onClick={() => {
                const txt = sortedRawMaterials.map((m) => `${m.name}\t${Math.ceil(m.qty)}`).join("\n");
                void copyText(txt, `底料 Multibuy (${sortedRawMaterials.length} 种)`);
              }}
            >
              一键复制底料 Multibuy
            </RhineButton>
          </>
        ) : undefined
      }
    >
      <div className="flex-1 min-h-0 flex p-3 gap-3 text-[12px]">
        {loading ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)]">正在核算成本明细...</div>
        ) : error ? (
          <div className="flex-1 flex items-center justify-center text-[var(--accent-red)]">{error}</div>
        ) : !data ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)]">暂无核算数据</div>
        ) : (
          <>
            {/* 左栏：直接材料明细表 / 递归底料穿透表 */}
            <div className="flex-1 min-w-0 flex flex-col border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-hidden">
              <div className="px-2.5 py-1.5 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[11px] font-semibold text-[var(--text-secondary)] flex items-center justify-between gap-2">
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => setViewTab("direct")}
                    className={`px-2 py-0.5 rounded-[2px] cursor-pointer ${
                      viewTab === "direct"
                        ? "bg-[var(--primary)] text-[var(--text-on-primary)]"
                        : "text-[var(--text-secondary)] hover:text-[var(--text-bright)]"
                    }`}
                  >
                    直接材料 ({materials.length})
                  </button>
                  {rawPen && (
                    <button
                      type="button"
                      onClick={() => setViewTab("raw")}
                      className={`px-2 py-0.5 rounded-[2px] cursor-pointer ${
                        viewTab === "raw"
                          ? "bg-[var(--primary)] text-[var(--text-on-primary)]"
                          : "text-[var(--text-secondary)] hover:text-[var(--text-bright)]"
                      }`}
                    >
                      递归底料穿透 · 买单 ({rawPen.materials.length})
                    </button>
                  )}
                </div>
                <span className="font-mono text-[10px]">双击单元格复制</span>
              </div>
              <div className="flex-1 min-h-0 overflow-auto">
                {viewTab === "raw" && rawPen ? (
                  <table className="w-full text-left border-collapse">
                    <thead className="sticky top-0 bg-[var(--bg-surface)] text-[11px] text-[var(--text-secondary)] border-b border-[var(--border)] select-none">
                      <tr>
                        <th className="px-2 py-1.5 cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleRawSort("name", "asc")}>
                          底层原料{rawIndicator("name")}
                        </th>
                        <th className="px-2 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleRawSort("qty")}>
                          需求总量{rawIndicator("qty")}
                        </th>
                        <th className="px-2 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleRawSort("buy_price")}>
                          买单价{rawIndicator("buy_price")}
                        </th>
                        <th className="px-2 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleRawSort("sell_price")}>
                          卖单价{rawIndicator("sell_price")}
                        </th>
                        <th className="px-2 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleRawSort("buy_subtotal")}>
                          买单小计{rawIndicator("buy_subtotal")}
                        </th>
                        <th className="px-2 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleRawSort("sell_subtotal")}>
                          卖单小计{rawIndicator("sell_subtotal")}
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border)]/40">
                      {sortedRawMaterials.map((m) => (
                        <tr key={m.type_id} className="hover:bg-[var(--row-hover-bg)]">
                          <td className="px-2 py-1.5 cursor-pointer" onDoubleClick={() => void copyText(m.name)}>
                            <div className="flex items-center gap-1.5 min-w-0">
                              <ItemIcon typeId={m.type_id} size={16} />
                              <span className="truncate text-[var(--text-bright)]">{m.name}</span>
                            </div>
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono cursor-pointer" onDoubleClick={() => void copyText(String(m.qty))}>
                            {fmtNum(m.qty)}
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono text-[var(--accent-green)] cursor-pointer" onDoubleClick={() => void copyText(String(m.buy_price))}>
                            {fmtIsk(m.buy_price, 2)}
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono text-[var(--text-secondary)] cursor-pointer" onDoubleClick={() => void copyText(String(m.sell_price))}>
                            {fmtIsk(m.sell_price, 2)}
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono cursor-pointer" onDoubleClick={() => void copyText(String(m.buy_subtotal))}>
                            {fmtIsk(m.buy_subtotal, 2)}
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono text-[var(--text-secondary)] cursor-pointer" onDoubleClick={() => void copyText(String(m.sell_subtotal))}>
                            {fmtIsk(m.sell_subtotal, 2)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : (
                  <table className="w-full text-left border-collapse">
                    <thead className="sticky top-0 bg-[var(--bg-surface)] text-[11px] text-[var(--text-secondary)] border-b border-[var(--border)]">
                      <tr>
                        <th className="px-2 py-1.5">材料</th>
                        <th className="px-2 py-1.5 text-right">基准</th>
                        <th className="px-2 py-1.5 text-right">降幅</th>
                        <th className="px-2 py-1.5 text-right">需求总量</th>
                        <th className="px-2 py-1.5 text-right">单价</th>
                        <th className="px-2 py-1.5 text-right">自制/件</th>
                        <th className="px-2 py-1.5 text-right">小计</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border)]/40">
                      {materials.map((m, i) => {
                        const nm = String(m.name ?? m.type_id ?? "—");
                        const tq = Number(m.total_qty ?? 0);
                        const up = Number(m.unit_price ?? 0);
                        const sub = Number(m.subtotal ?? 0);
                        return (
                          <tr key={m.type_id ?? i} className="hover:bg-[var(--row-hover-bg)]">
                            <td className="px-2 py-1.5 cursor-pointer" onDoubleClick={() => void copyText(nm)}>
                              <div className="flex items-center gap-1.5 min-w-0">
                                {m.type_id ? <ItemIcon typeId={m.type_id} size={16} /> : null}
                                <span className="truncate text-[var(--text-bright)]">{nm}</span>
                              </div>
                            </td>
                            <td
                              className="px-2 py-1.5 text-right font-mono text-[var(--text-secondary)] cursor-pointer"
                              onDoubleClick={() => void copyText(m.base_qty != null ? String(m.base_qty) : "")}
                            >
                              {m.base_qty != null ? fmtNum(m.base_qty) : "—"}
                            </td>
                            <td className="px-2 py-1.5 text-right font-mono text-[var(--accent-cyan)]">
                              {m.reduction_pct != null ? `-${Number(m.reduction_pct).toFixed(1)}%` : "—"}
                            </td>
                            <td
                              className="px-2 py-1.5 text-right font-mono cursor-pointer"
                              onDoubleClick={() => void copyText(String(tq))}
                            >
                              {fmtNum(tq)}
                            </td>
                            <td
                              className="px-2 py-1.5 text-right font-mono cursor-pointer"
                              onDoubleClick={() => void copyText(String(up))}
                            >
                              {fmtIsk(up, 2)}
                            </td>
                            <td
                              className="px-2 py-1.5 text-right font-mono text-[var(--text-secondary)] cursor-pointer"
                              onDoubleClick={() => void copyText(m.make_cost != null ? String(m.make_cost) : "")}
                            >
                              {m.make_cost != null ? fmtIsk(Number(m.make_cost), 2) : "—"}
                            </td>
                            <td
                              className="px-2 py-1.5 text-right font-mono cursor-pointer"
                              onDoubleClick={() => void copyText(String(sub))}
                            >
                              {fmtIsk(sub, 2)}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                )}
              </div>
            </div>

            {/* 右栏：作业费 / 市场费 / 汇总 / 底料穿透 四块卡片 */}
            <div className="w-68 shrink-0 flex flex-col gap-2.5 overflow-auto">
              <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1.5">
                <div className="text-[11px] font-semibold text-[var(--primary)]">作业费</div>
                <div className="flex justify-between text-[11px]">
                  <span className="text-[var(--text-secondary)]">安装/作业费</span>
                  <span className="font-mono cursor-pointer" onDoubleClick={() => void copyText(String(jobCost))}>
                    {fmtIsk(jobCost, 2)}
                  </span>
                </div>
                {researchCost > 0 && (
                  <div className="flex justify-between text-[11px]">
                    <span className="text-[var(--text-secondary)]">蓝图/科研费</span>
                    <span className="font-mono">{fmtIsk(researchCost, 2)}</span>
                  </div>
                )}
                <div className="flex justify-between text-[11px]">
                  <span className="text-[var(--text-secondary)]">工时</span>
                  <span className="font-mono">{Number(data.hours ?? 0).toFixed(2)} h</span>
                </div>
                <div className="flex justify-between text-[11px]">
                  <span className="text-[var(--text-secondary)]">日产 / 评分</span>
                  <span className="font-mono">
                    {fmtNum(data.daily_output)} / {Number(data.score ?? 0).toFixed(2)}
                  </span>
                </div>
              </div>

              <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1.5">
                <div className="text-[11px] font-semibold text-[var(--accent-yellow)]">市场费</div>
                <div className="flex justify-between text-[11px]">
                  <span className="text-[var(--text-secondary)]">经纪人费</span>
                  <span className="font-mono">{fmtIsk(brokerFee, 2)}</span>
                </div>
                <div className="flex justify-between text-[11px]">
                  <span className="text-[var(--text-secondary)]">销售税</span>
                  <span className="font-mono">{fmtIsk(salesTax, 2)}</span>
                </div>
                <div className="flex justify-between text-[11px] border-t border-[var(--border)]/50 pt-1">
                  <span className="text-[var(--text-secondary)]">市场费合计</span>
                  <span className="font-mono">{fmtIsk(marketFee, 2)}</span>
                </div>
              </div>

              <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1.5">
                <div className="text-[11px] font-semibold text-[var(--accent-green)]">汇总</div>
                <div className="flex justify-between text-[11px]">
                  <span className="text-[var(--text-secondary)]">材料成本</span>
                  <span className="font-mono">{fmtIsk(matCost, 2)}</span>
                </div>
                <div className="flex justify-between text-[11px]">
                  <span className="text-[var(--text-secondary)]">总成本</span>
                  <span className="font-mono">{fmtIsk(totalCost, 2)}</span>
                </div>
                {revenue > 0 && (
                  <div className="flex justify-between text-[11px]">
                    <span className="text-[var(--text-secondary)]">预计产出</span>
                    <span className="font-mono">{fmtIsk(revenue, 2)}</span>
                  </div>
                )}
                <div className="flex justify-between text-[12px] font-semibold border-t border-[var(--border)]/50 pt-1.5">
                  <span className="text-[var(--text-secondary)]">预估利润</span>
                  <span
                    className={`font-mono cursor-pointer ${
                      (data.profit ?? 0) >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
                    }`}
                    onDoubleClick={() => void copyText(String(data.profit ?? 0))}
                  >
                    {fmtIsk(data.profit, 2)}
                  </span>
                </div>
                <div className="flex justify-between text-[11px]">
                  <span className="text-[var(--text-secondary)]">利润率 / 市价</span>
                  <span className="font-mono text-[var(--accent-cyan)]">
                    {Number(data.margin ?? 0).toFixed(1)}% / {Number(data.market_margin ?? 0).toFixed(1)}%
                  </span>
                </div>
                <div className="flex justify-between text-[11px]">
                  <span className="text-[var(--text-secondary)]">ISK / 小时</span>
                  <span className="font-mono text-[var(--accent-yellow)]">{fmtIsk(data.isk_per_hour, 2)}</span>
                </div>
              </div>

              {rawPen && (
                <div className="p-3 bg-[var(--bg-surface)] border border-[var(--primary)]/50 rounded-[2px] space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-semibold text-[var(--primary)]">底料买单穿透</span>
                    <button
                      type="button"
                      onClick={() => setViewTab("raw")}
                      className="text-[10px] text-[var(--accent-cyan)] hover:underline cursor-pointer"
                    >
                      查看明细
                    </button>
                  </div>
                  <div className="flex justify-between text-[11px]">
                    <span className="text-[var(--text-secondary)]">底料买单成本</span>
                    <span className="font-mono">{fmtIsk(rawPen.raw_buy_cost, 2)}</span>
                  </div>
                  <div className="flex justify-between text-[11px]">
                    <span className="text-[var(--text-secondary)]">穿透总成本</span>
                    <span className="font-mono">{fmtIsk(rawPen.total_cost_buy, 2)}</span>
                  </div>
                  <div className="flex justify-between text-[12px] font-semibold border-t border-[var(--border)]/50 pt-1">
                    <span className="text-[var(--text-secondary)]">穿透净利润</span>
                    <span
                      className={`font-mono ${
                        rawPen.profit_buy >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
                      }`}
                    >
                      {fmtIsk(rawPen.profit_buy, 2)}
                    </span>
                  </div>
                  <div className="flex justify-between text-[11px]">
                    <span className="text-[var(--text-secondary)]">穿透利润率</span>
                    <span className="font-mono text-[var(--accent-cyan)]">{rawPen.margin_buy_pct.toFixed(1)}%</span>
                  </div>
                  <div className="flex justify-between text-[10px] text-[var(--text-secondary)]">
                    <span>较直接材料</span>
                    <span
                      className={`font-mono ${
                        rawSaveVsDirect >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
                      }`}
                    >
                      {rawSaveVsDirect >= 0 ? `省 ${fmtIsk(rawSaveVsDirect, 2)}` : `贵 ${fmtIsk(-rawSaveVsDirect, 2)}`}
                    </span>
                  </div>
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </StandaloneToolWindowShell>
  );
};

/* ============================================================================
 * 5. ResearchCostWindow (/window/research-cost?blueprintTypeId=&blueprintName=)
 * ========================================================================== */
const ACTIVITY_LABELS: Record<string, string> = {
  manufacturing: "制造",
  reaction: "反应",
  copying: "拷贝",
  invention: "发明",
  research_material: "ME 研究",
  research_time: "TE 研究",
  researching_material_efficiency: "ME 研究",
  researching_time_efficiency: "TE 研究",
};

interface ResearchCostResp {
  blueprint_type_id: number;
  solar_system_id?: number | null;
  kind?: string | null;
  cost_per_run?: number;
  activities?: Record<
    string,
    {
      base_time_sec?: number;
      estimated_time_sec?: number;
      max_production_limit?: number;
      from_level?: number;
      to_level?: number;
    }
  >;
}

export const ResearchCostWindow: React.FC = () => {
  const [sp, setSearchParams] = useSearchParams();
  const bpId = parseIntParam(sp.get("blueprintTypeId"), 0);
  const bpName = sp.get("blueprintName") || (bpId ? `#${bpId}` : "未知蓝图");
  const toolKey = `research-cost:${bpId}`;
  const { copyNotice, copyText } = useCopyFeedback();

  const [charName, setCharName] = useState("");
  const [currentLevel, setCurrentLevel] = useState("0");
  const [targetLevel, setTargetLevel] = useState("10");
  const [data, setData] = useState<ResearchCostResp | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const loadCost = useCallback(async (cName: string, cur: string, tgt: string) => {
    if (!bpId) return;
    setLoading(true);
    setError("");
    try {
      const qs = new URLSearchParams();
      if (cName.trim()) qs.set("char_name", cName.trim());
      qs.set("current_level", String(Math.max(0, Math.min(19, Number(cur) || 0))));
      qs.set("target_level", String(Math.max(1, Math.min(20, Number(tgt) || 10))));
      const res = await apiGet<ResearchCostResp>(`/api/industry/blueprints/${bpId}/research-cost?${qs.toString()}`);
      setData(res);
    } catch (err) {
      setData(null);
      setError(String(err));
    } finally {
      setLoading(false);
    }
  }, [bpId]);

  useEffect(() => {
    void loadCost(charName, currentLevel, targetLevel);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bpId]);

  const activities = data?.activities ? Object.entries(data.activities) : [];

  return (
    <StandaloneToolWindowShell
      toolKey={toolKey}
      title={`研究分析 — ${bpName}`}
      subtitle={`蓝图 #${bpId}`}
      headerActions={
        <PlanQuickSwitcher
          value=""
          mode="blueprint"
          onSelect={(p) =>
            setSearchParams(
              {
                blueprintTypeId: String(p.blueprint_type_id ?? 0),
                blueprintName: p.bp_name || p.product_name || "",
              },
              { replace: true }
            )
          }
        />
      }
      onRefresh={() => void loadCost(charName, currentLevel, targetLevel)}
      copyNotice={copyNotice}
      statusText={data?.solar_system_id ? `星系 #${data.solar_system_id}` : "蓝图研究/拷贝费用估算"}
    >
      <div className="flex-1 min-h-0 flex flex-col p-3 gap-3 text-[12px]">
        <div className="flex items-end gap-2.5 flex-wrap p-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
          <label className="flex flex-col gap-1 text-[11px] text-[var(--text-secondary)]">
            <span>人物</span>
            <input
              placeholder="可选"
              value={charName}
              onChange={(e) => setCharName(e.target.value)}
              className={`${INPUT_CLS} w-32`}
            />
          </label>
          <label className="flex flex-col gap-1 text-[11px] text-[var(--text-secondary)]">
            <span>当前级</span>
            <input
              type="number"
              min={0}
              max={19}
              value={currentLevel}
              onChange={(e) => setCurrentLevel(e.target.value)}
              className={`${INPUT_CLS} w-16 font-mono`}
            />
          </label>
          <label className="flex flex-col gap-1 text-[11px] text-[var(--text-secondary)]">
            <span>目标级</span>
            <input
              type="number"
              min={1}
              max={20}
              value={targetLevel}
              onChange={(e) => setTargetLevel(e.target.value)}
              className={`${INPUT_CLS} w-16 font-mono`}
            />
          </label>
          <RhineButton
            size="compact"
            variant="primary"
            disabled={loading || !bpId}
            onClick={() => void loadCost(charName, currentLevel, targetLevel)}
          >
            {loading ? "计算中..." : "重新估算"}
          </RhineButton>
        </div>

        {error && (
          <div className="px-2.5 py-1.5 text-[var(--accent-red)] bg-[var(--accent-red)]/10 border border-[var(--accent-red)]/40 rounded-[2px]">
            {error}
          </div>
        )}

        {loading ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)]">
            正在估算研究系统费用与耗时...
          </div>
        ) : !data ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)]">
            暂无该蓝图的研究/拷贝数据
          </div>
        ) : (
          <div className="flex-1 min-h-0 flex flex-col gap-3 overflow-auto">
            <div className="grid grid-cols-2 gap-2.5">
              <div
                className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] cursor-pointer"
                onDoubleClick={() => void copyText(String(data.cost_per_run ?? 0))}
              >
                <div className="text-[11px] text-[var(--text-secondary)]">估算单流程系统费用</div>
                <div className="text-[16px] font-semibold font-mono text-[var(--primary)]">
                  {fmtIsk(Number(data.cost_per_run ?? 0), 2)} ISK
                </div>
              </div>
              <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
                <div className="text-[11px] text-[var(--text-secondary)]">费用类别 / 星系</div>
                <div className="text-[14px] font-semibold text-[var(--text-bright)]">
                  {data.kind ? ACTIVITY_LABELS[data.kind] ?? data.kind : "默认"}{" "}
                  <span className="text-[11px] font-normal text-[var(--text-secondary)]">
                    {data.solar_system_id ? `#${data.solar_system_id}` : ""}
                  </span>
                </div>
              </div>
            </div>

            {activities.length > 0 && (
              <div className="border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-hidden">
                <table className="w-full text-left border-collapse">
                  <thead className="bg-[var(--bg-surface-light)] text-[11px] text-[var(--text-secondary)] border-b border-[var(--border)]">
                    <tr>
                      <th className="px-2.5 py-1.5">活动</th>
                      <th className="px-2.5 py-1.5 text-right">基础耗时</th>
                      <th className="px-2.5 py-1.5 text-right">预估耗时</th>
                      <th className="px-2.5 py-1.5 text-right">最大流程上限</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]/40">
                    {activities.map(([actKey, info]) => {
                      const label = ACTIVITY_LABELS[actKey] ?? actKey;
                      const base = fmtDurationSec(Number(info.base_time_sec ?? 0));
                      const est = fmtDurationSec(Number(info.estimated_time_sec ?? info.base_time_sec ?? 0));
                      const maxRuns = Number(info.max_production_limit ?? 0);
                      return (
                        <tr key={actKey} className="hover:bg-[var(--row-hover-bg)]">
                          <td className="px-2.5 py-1.5 cursor-pointer" onDoubleClick={() => void copyText(label)}>
                            <span className="text-[var(--text-bright)]">{label}</span>
                            {info.from_level != null && info.to_level != null && (
                              <span className="ml-1.5 text-[10px] text-[var(--text-secondary)]">
                                ({info.from_level}→{info.to_level})
                              </span>
                            )}
                          </td>
                          <td
                            className="px-2.5 py-1.5 text-right font-mono text-[var(--text-secondary)] cursor-pointer"
                            onDoubleClick={() => void copyText(base)}
                          >
                            {base}
                          </td>
                          <td
                            className="px-2.5 py-1.5 text-right font-mono text-[var(--accent-cyan)] cursor-pointer"
                            onDoubleClick={() => void copyText(est)}
                          >
                            {est}
                          </td>
                          <td
                            className="px-2.5 py-1.5 text-right font-mono cursor-pointer"
                            onDoubleClick={() => void copyText(maxRuns > 0 ? String(maxRuns) : "")}
                          >
                            {maxRuns > 0 ? fmtNum(maxRuns) : "—"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </div>
    </StandaloneToolWindowShell>
  );
};

/* ============================================================================
 * 6. MaterialsSummaryWindow (/window/summary/materials)
 * ========================================================================== */
interface MaterialSummaryRow {
  type_id: number;
  name: string;
  volume?: number;
  needed: number;
  in_stock: number;
  missing: number;
  unit_price: number;
  missing_cost: number;
}

export const MaterialsSummaryWindow: React.FC = () => {
  const { copyNotice, copyText } = useCopyFeedback();
  const [items, setItems] = useState<MaterialSummaryRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [onlyMissing, setOnlyMissing] = useState(false);
  const { sortKey, sortDir, toggleSort, indicator } = useTableSort<
    "name" | "needed" | "in_stock" | "missing" | "unit_price" | "missing_cost"
  >("missing_cost", "desc");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiGet<{ items?: MaterialSummaryRow[] }>("/api/industry/summary/materials");
      setItems(Array.isArray(res.items) ? res.items : []);
    } catch {
      setItems([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const gapItems = useMemo(() => items.filter((r) => Number(r.missing) > 0), [items]);
  const totalGapCost = useMemo(
    () => gapItems.reduce((s, r) => s + Number(r.missing_cost ?? 0), 0),
    [gapItems]
  );

  const displayItems = useMemo(() => {
    const kw = search.trim().toLowerCase();
    const filtered = items.filter((r) => {
      if (onlyMissing && Number(r.missing ?? 0) <= 0) return false;
      if (kw && !String(r.name ?? "").toLowerCase().includes(kw)) return false;
      return true;
    });
    return [...filtered].sort((a, b) => compareSortValues(a[sortKey], b[sortKey], sortDir));
  }, [items, search, onlyMissing, sortKey, sortDir]);

  return (
    <StandaloneToolWindowShell
      toolKey="summary-materials"
      title="填料总表"
      subtitle={`共 ${items.length} 种材料`}
      onRefresh={() => void load()}
      copyNotice={copyNotice}
      statusText={`缺料 ${gapItems.length} 种 · 缺口估值 ${fmtIsk(totalGapCost, 2)} ISK`}
      footerActions={
        <>
          <RhineButton
            size="compact"
            disabled={displayItems.length === 0}
            onClick={() => {
              const csv = toCsvText(
                ["材料", "需求", "库存", "缺口", "单价", "缺口估值"],
                displayItems.map((r) => [r.name, r.needed, r.in_stock, r.missing, r.unit_price, r.missing_cost])
              );
              void copyText(csv, `填料总表 CSV (${displayItems.length} 行)`);
            }}
          >
            复制 CSV
          </RhineButton>
          <RhineButton
            size="compact"
            variant="primary"
            disabled={gapItems.length === 0}
            onClick={() => {
              const text = gapItems.map((r) => `${r.name}* ${Math.ceil(r.missing)}`).join("\n");
              void copyText(text, `Multibuy (${gapItems.length} 种)`);
            }}
          >
            一键复制全部 ({gapItems.length})
          </RhineButton>
        </>
      }
    >
      <div className="flex-1 min-h-0 flex flex-col p-3 gap-2">
        {items.length > 0 && (
          <div className="flex items-center justify-between gap-2 shrink-0 text-[12px]">
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="搜索材料名..."
              className={`${INPUT_CLS} w-52`}
            />
            <label className="inline-flex items-center gap-1.5 text-[var(--text-secondary)] cursor-pointer select-none">
              <input
                type="checkbox"
                checked={onlyMissing}
                onChange={(e) => setOnlyMissing(e.target.checked)}
                className="accent-[var(--primary)]"
              />
              仅看缺料 ({gapItems.length})
            </label>
          </div>
        )}
        {loading ? (
          <div className="flex-1 flex items-center justify-center text-[12px] text-[var(--text-secondary)]">
            加载填料汇总中...
          </div>
        ) : items.length === 0 ? (
          <div className="flex-1 flex items-center justify-center text-[12px] text-[var(--text-secondary)]">
            暂无汇总记录
          </div>
        ) : (
          <div className="flex-1 min-h-0 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-auto">
            <table className="w-full text-[12px] border-collapse">
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[11px] text-[var(--text-secondary)] border-b border-[var(--border)] select-none">
                <tr>
                  <th className="px-2.5 py-1.5 text-left cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("name", "asc")}>
                    材料{indicator("name")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("needed")}>
                    需求{indicator("needed")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("in_stock")}>
                    库存{indicator("in_stock")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("missing")}>
                    缺口{indicator("missing")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("unit_price")}>
                    单价{indicator("unit_price")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("missing_cost")}>
                    缺口估值{indicator("missing_cost")}
                  </th>
                  <th className="px-2.5 py-1.5 text-center w-16">操作</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]/40">
                {displayItems.map((r) => {
                  const gap = Number(r.missing ?? 0);
                  return (
                    <tr key={r.type_id} className="hover:bg-[var(--row-hover-bg)]">
                      <td className="px-2.5 py-1.5 cursor-pointer" onDoubleClick={() => void copyText(r.name)}>
                        <div className="flex items-center gap-2 min-w-0">
                          <ItemIcon typeId={r.type_id} size={18} />
                          <span className="truncate text-[var(--text-bright)]">{r.name}</span>
                        </div>
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono cursor-pointer"
                        onDoubleClick={() => void copyText(String(r.needed))}
                      >
                        {fmtNum(r.needed)}
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono cursor-pointer"
                        onDoubleClick={() => void copyText(String(r.in_stock))}
                      >
                        {fmtNum(r.in_stock)}
                      </td>
                      <td
                        className={`px-2.5 py-1.5 text-right font-mono cursor-pointer ${
                          gap > 0 ? "text-[var(--accent-red)] font-semibold" : "text-[var(--accent-green)]"
                        }`}
                        onDoubleClick={() => void copyText(String(gap))}
                      >
                        {fmtNum(gap)}
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono cursor-pointer"
                        onDoubleClick={() => void copyText(String(r.unit_price))}
                      >
                        {fmtIsk(r.unit_price, 2)}
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono cursor-pointer"
                        onDoubleClick={() => void copyText(String(r.missing_cost))}
                      >
                        {fmtIsk(r.missing_cost, 2)}
                      </td>
                      <td className="px-2 py-1 text-center">
                        <button
                          type="button"
                          onClick={() => void copyText(`${r.name}\t${Math.ceil(gap)}`, `${r.name} 缺口`)}
                          className="inline-flex items-center gap-1 px-1.5 py-0.5 text-[11px] rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] hover:border-[var(--primary)]/60 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
                        >
                          <RhineIcon name="copy" size={11} />
                          <span>复制</span>
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </StandaloneToolWindowShell>
  );
};

/* ============================================================================
 * 7. OutputsSummaryWindow (/window/summary/outputs)
 * ========================================================================== */
export const OutputsSummaryWindow: React.FC = () => {
  const { copyNotice, copyText } = useCopyFeedback();
  const [items, setItems] = useState<Record<string, unknown>[]>([]);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [includeSubAndScience, setIncludeSubAndScience] = useState(false);
  const { sortKey, sortDir, toggleSort, indicator } = useTableSort<
    "name" | "qty" | "val" | "profit" | "margin" | "status"
  >("profit", "desc");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiGet<{ items?: Record<string, unknown>[] }>("/api/industry/summary/outputs");
      setItems(Array.isArray(res.items) ? res.items : []);
    } catch {
      setItems([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const normalized = useMemo(
    () =>
      items.map((r, i) => {
        const activity = String(r.activity ?? "manufacturing");
        const isScience =
          Boolean(r.is_science) ||
          ["copying", "invention", "research_material", "research_time"].includes(activity);
        return {
          key: i,
          tid: Number(r.product_type_id ?? r.type_id ?? 0),
          name: String(r.plan_name ?? r.product_name ?? r.name ?? "—"),
          qty: Number(r.total_qty ?? r.total_output ?? r.output_qty ?? 0),
          val: Number(r.plan_value ?? r.material_cost ?? 0),
          profit: Number(r.profit ?? 0),
          margin: Number(r.margin_pct ?? r.margin ?? 0),
          status: String(r.overflow_text || r.status || "—"),
          subLevel: Number(r.sub_level ?? 0),
          activity,
          isScience,
        };
      }),
    [items]
  );

  const finalItems = useMemo(
    () => normalized.filter((r) => r.subLevel === 0 && !r.isScience),
    [normalized]
  );
  const hiddenCount = normalized.length - finalItems.length;

  const displayItems = useMemo(() => {
    const base = includeSubAndScience ? normalized : finalItems;
    const kw = search.trim().toLowerCase();
    const filtered = kw ? base.filter((r) => r.name.toLowerCase().includes(kw)) : base;
    return [...filtered].sort((a, b) => compareSortValues(a[sortKey], b[sortKey], sortDir));
  }, [includeSubAndScience, normalized, finalItems, search, sortKey, sortDir]);

  const totalValue = useMemo(() => finalItems.reduce((s, r) => s + r.val, 0), [finalItems]);
  const totalProfit = useMemo(() => finalItems.reduce((s, r) => s + r.profit, 0), [finalItems]);

  return (
    <StandaloneToolWindowShell
      toolKey="summary-outputs"
      title="产出总表"
      subtitle={`最终成品 ${finalItems.length} 条${hiddenCount > 0 ? ` · 另有子项/科研 ${hiddenCount} 条` : ""}`}
      onRefresh={() => void load()}
      copyNotice={copyNotice}
      statusText={`最终成品总估值 ${fmtIsk(totalValue, 2)} ISK · 总预估利润 ${fmtIsk(totalProfit, 2)} ISK${
        hiddenCount > 0 && !includeSubAndScience ? `（已排除 ${hiddenCount} 条中间子项/科研）` : ""
      }`}
      footerActions={
        <RhineButton
          size="compact"
          disabled={displayItems.length === 0}
          onClick={() => {
            const csv = toCsvText(
              ["产品", "类型", "总产出", "产出估值", "预估利润", "利润率%", "状态"],
              displayItems.map((r) => [
                r.name,
                r.isScience ? "科研" : r.subLevel > 0 ? `子项L${r.subLevel}` : "成品",
                r.qty,
                r.val,
                r.profit,
                r.margin.toFixed(1),
                r.status,
              ])
            );
            void copyText(csv, `产出总表 CSV (${displayItems.length} 行)`);
          }}
        >
          复制 CSV
        </RhineButton>
      }
    >
      <div className="flex-1 min-h-0 flex flex-col p-3 gap-2">
        {items.length > 0 && (
          <div className="flex items-center justify-between gap-2 shrink-0 text-[12px]">
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="搜索产品名..."
              className={`${INPUT_CLS} w-52`}
            />
            {hiddenCount > 0 && (
              <label className="inline-flex items-center gap-1.5 text-[var(--text-secondary)] cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={includeSubAndScience}
                  onChange={(e) => setIncludeSubAndScience(e.target.checked)}
                  className="accent-[var(--primary)]"
                />
                包含中间子项与科研计划 ({hiddenCount})
              </label>
            )}
          </div>
        )}
        {loading ? (
          <div className="flex-1 flex items-center justify-center text-[12px] text-[var(--text-secondary)]">
            加载产出汇总中...
          </div>
        ) : items.length === 0 ? (
          <div className="flex-1 flex items-center justify-center text-[12px] text-[var(--text-secondary)]">
            暂无汇总记录
          </div>
        ) : (
          <div className="flex-1 min-h-0 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-auto">
            <table className="w-full text-[12px] border-collapse">
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[11px] text-[var(--text-secondary)] border-b border-[var(--border)] select-none">
                <tr>
                  <th className="px-2.5 py-1.5 text-left cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("name", "asc")}>
                    产品{indicator("name")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("qty")}>
                    总产出{indicator("qty")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("val")}>
                    产出估值{indicator("val")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("profit")}>
                    预估利润{indicator("profit")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("margin")}>
                    利润率{indicator("margin")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("status", "asc")}>
                    溢出 / 状态{indicator("status")}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]/40">
                {displayItems.map((r) => {
                  const { name, qty, val, profit, margin, status, tid, key, subLevel, isScience } = r;
                  return (
                    <tr key={key} className="hover:bg-[var(--row-hover-bg)]">
                      <td className="px-2.5 py-1.5 cursor-pointer" onDoubleClick={() => void copyText(name)}>
                        <div className="flex items-center gap-2 min-w-0">
                          {tid > 0 && <ItemIcon typeId={tid} size={18} />}
                          <span className="truncate text-[var(--text-bright)]">{name}</span>
                          {isScience && (
                            <span className="shrink-0 px-1 py-0.5 text-[10px] rounded-[2px] bg-[var(--accent-cyan)]/15 text-[var(--accent-cyan)]">
                              科研
                            </span>
                          )}
                          {!isScience && subLevel > 0 && (
                            <span className="shrink-0 px-1 py-0.5 text-[10px] rounded-[2px] bg-[var(--accent-orange)]/15 text-[var(--accent-orange)]">
                              子项 L{subLevel}
                            </span>
                          )}
                        </div>
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono cursor-pointer"
                        onDoubleClick={() => void copyText(String(qty))}
                      >
                        {fmtNum(qty)}
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono cursor-pointer"
                        onDoubleClick={() => void copyText(String(val))}
                      >
                        {fmtIsk(val, 2)}
                      </td>
                      <td
                        className={`px-2.5 py-1.5 text-right font-mono cursor-pointer ${
                          profit >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
                        }`}
                        onDoubleClick={() => void copyText(String(profit))}
                      >
                        {fmtIsk(profit, 2)}
                      </td>
                      <td
                        className={`px-2.5 py-1.5 text-right font-mono cursor-pointer ${
                          margin >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
                        }`}
                        onDoubleClick={() => void copyText(`${margin.toFixed(1)}%`)}
                      >
                        {margin.toFixed(1)}%
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right cursor-pointer"
                        onDoubleClick={() => void copyText(status)}
                      >
                        {status}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </StandaloneToolWindowShell>
  );
};

/* ============================================================================
 * 8. BlueprintsSummaryWindow (/window/summary/blueprints)
 * ========================================================================== */
interface BlueprintSummaryRow {
  blueprint_type_id: number;
  name: string;
  needed_runs: number;
  source?: string;
  bpo_count: number;
  bpc_count: number;
  total_runs: number;
  is_bpo: boolean;
  best_me: number;
  best_te: number;
  available_runs: number | null;
  available_runs_text: string;
}

export const BlueprintsSummaryWindow: React.FC = () => {
  const { copyNotice, copyText } = useCopyFeedback();
  const [items, setItems] = useState<BlueprintSummaryRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [onlyShort, setOnlyShort] = useState(false);
  const { sortKey, sortDir, toggleSort, indicator } = useTableSort<
    "name" | "needed_runs" | "total_runs" | "available_runs" | "best_me" | "status_rank" | "source"
  >("status_rank", "desc");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiGet<{ items?: BlueprintSummaryRow[] }>("/api/industry/summary/blueprints");
      setItems(Array.isArray(res.items) ? res.items : []);
    } catch {
      setItems([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const counts = useMemo(() => {
    let ok = 0;
    let short = 0;
    let missing = 0;
    for (const r of items) {
      if (r.is_bpo || (r.available_runs != null && r.available_runs >= r.needed_runs)) ok += 1;
      else if (r.bpc_count + r.bpo_count === 0 || (r.available_runs ?? 0) <= 0) missing += 1;
      else short += 1;
    }
    return { ok, short, missing };
  }, [items]);

  const displayItems = useMemo(() => {
    const kw = search.trim().toLowerCase();
    const withRank = items
      .map((r) => {
        const enough = r.is_bpo || (r.available_runs != null && r.available_runs >= r.needed_runs);
        const absent = r.bpo_count + r.bpc_count === 0 || (!r.is_bpo && (r.available_runs ?? 0) <= 0);
        const statusRank = enough ? 0 : absent ? 2 : 1;
        return { ...r, enough, absent, statusRank };
      })
      .filter((r) => {
        if (onlyShort && r.enough) return false;
        if (kw && !String(r.name ?? "").toLowerCase().includes(kw)) return false;
        return true;
      });
    return withRank.sort((a, b) => {
      if (sortKey === "status_rank") {
        const cmp = compareSortValues(a.statusRank, b.statusRank, sortDir);
        return cmp !== 0 ? cmp : compareSortValues(a.needed_runs, b.needed_runs, "desc");
      }
      if (sortKey === "available_runs") {
        return compareSortValues(
          a.is_bpo ? Number.POSITIVE_INFINITY : a.available_runs,
          b.is_bpo ? Number.POSITIVE_INFINITY : b.available_runs,
          sortDir
        );
      }
      return compareSortValues(a[sortKey], b[sortKey], sortDir);
    });
  }, [items, search, onlyShort, sortKey, sortDir]);

  return (
    <StandaloneToolWindowShell
      toolKey="summary-blueprints"
      title="所需蓝图清单"
      subtitle={`共 ${items.length} 张`}
      onRefresh={() => void load()}
      copyNotice={copyNotice}
      statusText={`足够 ${counts.ok} · 不足 ${counts.short} · 缺少 ${counts.missing}`}
      footerActions={
        <RhineButton
          size="compact"
          disabled={displayItems.length === 0}
          onClick={() => {
            const csv = toCsvText(
              ["蓝图", "需求流程", "BPO", "BPC", "可用流程", "最高ME", "最高TE", "状态", "来源"],
              displayItems.map((r) => [
                formatBlueprintGameName(r.name),
                r.needed_runs,
                r.bpo_count,
                r.bpc_count,
                r.available_runs_text,
                r.best_me,
                r.best_te,
                r.enough ? "足够" : r.absent ? "缺少" : "不足",
                r.source || "",
              ])
            );
            void copyText(csv, `蓝图清单 CSV (${displayItems.length} 行)`);
          }}
        >
          复制 CSV
        </RhineButton>
      }
    >
      <div className="flex-1 min-h-0 flex flex-col p-3 gap-2">
        {items.length > 0 && (
          <div className="flex items-center justify-between gap-2 shrink-0 text-[12px]">
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="搜索蓝图名..."
              className={`${INPUT_CLS} w-52`}
            />
            <label className="inline-flex items-center gap-1.5 text-[var(--text-secondary)] cursor-pointer select-none">
              <input
                type="checkbox"
                checked={onlyShort}
                onChange={(e) => setOnlyShort(e.target.checked)}
                className="accent-[var(--primary)]"
              />
              仅看不足 / 缺少 ({counts.short + counts.missing})
            </label>
          </div>
        )}
        {loading ? (
          <div className="flex-1 flex items-center justify-center text-[12px] text-[var(--text-secondary)]">
            加载所需蓝图清单...
          </div>
        ) : items.length === 0 ? (
          <div className="flex-1 flex items-center justify-center text-[12px] text-[var(--text-secondary)]">
            暂无汇总记录
          </div>
        ) : (
          <div className="flex-1 min-h-0 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-auto">
            <table className="w-full text-[12px] border-collapse">
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[11px] text-[var(--text-secondary)] border-b border-[var(--border)] select-none">
                <tr>
                  <th className="px-2.5 py-1.5 text-left cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("name", "asc")}>
                    蓝图{indicator("name")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("needed_runs")}>
                    需求流程{indicator("needed_runs")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("total_runs")}>
                    BPO / BPC{indicator("total_runs")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("available_runs")}>
                    可用流程{indicator("available_runs")}
                  </th>
                  <th className="px-2.5 py-1.5 text-right cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("best_me")}>
                    最高 ME/TE{indicator("best_me")}
                  </th>
                  <th className="px-2.5 py-1.5 text-center w-20 cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("status_rank")}>
                    状态{indicator("status_rank")}
                  </th>
                  <th className="px-2.5 py-1.5 text-left cursor-pointer hover:text-[var(--text-bright)]" onClick={() => toggleSort("source", "asc")}>
                    来源{indicator("source")}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]/40">
                {displayItems.map((r) => {
                  const enough = r.enough;
                  const absent = r.absent;
                  const statusLabel = enough ? "足够" : absent ? "缺少" : "不足";
                  const statusCls = enough
                    ? "text-[var(--accent-green)]"
                    : absent
                    ? "text-[var(--accent-red)] font-semibold"
                    : "text-[var(--accent-yellow)] font-semibold";
                  return (
                    <tr key={r.blueprint_type_id} className="hover:bg-[var(--row-hover-bg)]">
                      <td className="px-2.5 py-1.5 cursor-pointer" onDoubleClick={() => void copyText(r.name)}>
                        <div className="flex items-center gap-2 min-w-0">
                          <ItemIcon typeId={r.blueprint_type_id} size={18} />
                          <span className="truncate text-[var(--text-bright)]">{formatBlueprintGameName(r.name)}</span>
                        </div>
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono cursor-pointer"
                        onDoubleClick={() => void copyText(String(r.needed_runs))}
                      >
                        {fmtNum(r.needed_runs)}
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono cursor-pointer"
                        onDoubleClick={() => void copyText(`${r.bpo_count}/${r.bpc_count}`)}
                      >
                        {fmtNum(r.bpo_count)} / {fmtNum(r.bpc_count)}
                      </td>
                      <td
                        className="px-2.5 py-1.5 text-right font-mono cursor-pointer"
                        onDoubleClick={() => void copyText(r.available_runs_text)}
                      >
                        {r.available_runs_text}
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono text-[var(--text-secondary)]">
                        {r.best_me} / {r.best_te}
                      </td>
                      <td className={`px-2.5 py-1.5 text-center ${statusCls}`}>{statusLabel}</td>
                      <td
                        className="px-2.5 py-1.5 text-[var(--text-secondary)] truncate max-w-[160px] cursor-pointer"
                        onDoubleClick={() => void copyText(r.source || "")}
                      >
                        {r.source || "—"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </StandaloneToolWindowShell>
  );
};

/* ============================================================================
 * 9. CharUsageWindow (/window/char-usage) — 原版分格容量条
 * ========================================================================== */
interface OccupancyLine {
  line: string;
  label: string;
  active: number;
  max: number;
  cap: number;
}

interface OccupancyRow {
  name: string;
  statusText: string;
  statusToken: string;
  lines: OccupancyLine[];
}

const LINE_BAR_COLOR: Record<string, string> = {
  manufacturing: "var(--primary)",
  research: "var(--accent-cyan)",
  science: "var(--accent-cyan)",
  reaction: "var(--accent-green)",
};

export const CharUsageWindow: React.FC = () => {
  const { copyNotice, copyText } = useCopyFeedback();
  const [summary, setSummary] = useState("");
  const [rows, setRows] = useState<OccupancyRow[]>([]);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiGet<{ summary?: string; rows?: OccupancyRow[] }>("/api/industry/summary/char_usage");
      setSummary(res.summary ?? "");
      setRows(Array.isArray(res.rows) ? res.rows : []);
    } catch {
      setRows([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <StandaloneToolWindowShell
      toolKey="char-usage"
      title="人物占用情况"
      subtitle={summary || `${rows.length} 个角色`}
      onRefresh={() => void load()}
      copyNotice={copyNotice}
      statusText="口径：含进行中与已排产计划；单格代表 1 条产线，红格表示超配"
    >
      <div className="flex-1 min-h-0 overflow-auto p-3 space-y-2.5 text-[12px]">
        {loading ? (
          <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
            计算人物产线占用快照...
          </div>
        ) : rows.length === 0 ? (
          <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
            暂无人物产线配置
          </div>
        ) : (
          rows.map((r) => (
            <div
              key={r.name}
              className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2"
            >
              <div className="flex items-center justify-between gap-2">
                <span
                  className="font-semibold text-[var(--text-bright)] cursor-pointer"
                  onDoubleClick={() => void copyText(r.name)}
                >
                  {r.name}
                </span>
                <span
                  className={`px-1.5 py-0.5 text-[10px] rounded-[2px] border ${
                    r.statusToken === "ACCENT_RED"
                      ? "text-[var(--accent-red)] border-[var(--accent-red)]/50 bg-[var(--accent-red)]/10"
                      : r.statusToken === "ACCENT_GREEN"
                      ? "text-[var(--accent-green)] border-[var(--accent-green)]/50 bg-[var(--accent-green)]/10"
                      : "text-[var(--primary)] border-[var(--primary)]/50 bg-[var(--primary)]/10"
                  }`}
                >
                  {r.statusText}
                </span>
              </div>

              <div className="space-y-1.5">
                {r.lines.map((ln) => {
                  const totalSlots = Math.max(ln.max, ln.active, 1);
                  const capColor = LINE_BAR_COLOR[ln.line] ?? "var(--primary)";
                  const overloaded = ln.active > ln.max;
                  return (
                    <div
                      key={ln.line}
                      className="flex items-center gap-2 text-[11px]"
                      title={`${r.name} · ${ln.label}: ${ln.active}/${ln.max}${overloaded ? `（超配 ${ln.active - ln.max}，待下线）` : ""}`}
                    >
                      <span className="w-10 shrink-0 text-[var(--text-secondary)]">{ln.label}</span>
                      <div className="flex-1 flex items-center gap-1 min-w-0 flex-wrap">
                        {Array.from({ length: totalSlots }).map((_, idx) => {
                          const isFilled = idx < ln.active;
                          const isOverflow = idx >= ln.max;
                          return (
                            <span
                              key={idx}
                              className="h-3.5 min-w-[14px] flex-1 max-w-[28px] rounded-[1px] border"
                              style={{
                                backgroundColor: isOverflow
                                  ? "var(--accent-red)"
                                  : isFilled
                                  ? capColor
                                  : "var(--bg-dark)",
                                borderColor: isOverflow
                                  ? "var(--accent-red)"
                                  : isFilled
                                  ? capColor
                                  : "var(--border)",
                                opacity: isFilled || isOverflow ? 1 : 0.7,
                              }}
                            />
                          );
                        })}
                      </div>
                      <span
                        className={`w-16 shrink-0 text-right font-mono ${
                          overloaded ? "text-[var(--accent-red)] font-semibold" : "text-[var(--text-secondary)]"
                        }`}
                      >
                        {ln.active}/{ln.max}
                        {overloaded ? " !" : ""}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          ))
        )}
      </div>
    </StandaloneToolWindowShell>
  );
};

/* ============================================================================
 * 10. MaterialCoverageWindow (/window/material-coverage?hangarId=&hangarName=)
 * ========================================================================== */
interface MaterialCoverageItem {
  type_id?: number;
  name?: string;
  need?: number;
  owned?: number;
  missing?: number;
}

interface MaterialCoverageResp {
  hangar_id: number;
  hangar_name?: string;
  plans_summary?: string;
  items?: MaterialCoverageItem[];
  missing_kind?: number;
  missing_total?: number;
  coverage_pct?: number;
}

export const MaterialCoverageWindow: React.FC = () => {
  const [sp] = useSearchParams();
  const hangarId = parseIntParam(sp.get("hangarId"), 0);
  const hangarName = sp.get("hangarName") || "";
  const toolKey = `material-coverage:${hangarId}`;
  const { copyNotice, copyText } = useCopyFeedback();

  const [data, setData] = useState<MaterialCoverageResp | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    if (!hangarId) return;
    setLoading(true);
    setError("");
    try {
      const res = await apiGet<MaterialCoverageResp>(`/api/industry/hangars/${hangarId}/material-coverage`);
      setData(res);
    } catch (err) {
      setData(null);
      setError(String(err));
    } finally {
      setLoading(false);
    }
  }, [hangarId]);

  useEffect(() => {
    void load();
  }, [load]);

  const items = data?.items ?? [];
  const missingItems = useMemo(() => items.filter((it) => Number(it.missing ?? 0) > 0), [items]);
  const pct = Math.min(100, Math.max(0, Number(data?.coverage_pct ?? 100)));

  return (
    <StandaloneToolWindowShell
      toolKey={toolKey}
      title={`材料覆盖 — ${data?.hangar_name || hangarName || `#${hangarId}`}`}
      subtitle={`覆盖率 ${pct.toFixed(1)}%`}
      onRefresh={() => void load()}
      copyNotice={copyNotice}
      statusText={`缺失 ${fmtNum(data?.missing_kind ?? missingItems.length)} 种 · 总缺口 ${fmtNum(data?.missing_total)} 单位`}
      footerActions={
        <RhineButton
          size="compact"
          variant="primary"
          disabled={missingItems.length === 0}
          onClick={() => {
            const text = missingItems
              .map((it) => `${it.name || `#${it.type_id}`}* ${Math.ceil(Number(it.missing ?? 0))}`)
              .join("\n");
            void copyText(text, `缺口 Multibuy (${missingItems.length} 种)`);
          }}
        >
          复制缺口 (Multibuy)
        </RhineButton>
      }
    >
      <div className="flex-1 min-h-0 flex flex-col p-3 gap-2.5 text-[12px]">
        {loading ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)]">
            正在核算原料覆盖率...
          </div>
        ) : error ? (
          <div className="flex-1 flex items-center justify-center text-[var(--accent-red)]">{error}</div>
        ) : !data ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)]">
            暂无覆盖率数据
          </div>
        ) : (
          <>
            <div className="p-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[var(--text-secondary)] truncate">{data.plans_summary || "关联活跃计划 0 条"}</span>
                <span
                  className={`font-mono font-semibold shrink-0 ${
                    pct >= 100
                      ? "text-[var(--accent-green)]"
                      : pct >= 60
                      ? "text-[var(--accent-yellow)]"
                      : "text-[var(--accent-red)]"
                  }`}
                >
                  {pct.toFixed(1)}%
                </span>
              </div>
              <div className="h-2 bg-[var(--bg-dark)] border border-[var(--border)]/60 rounded-[1px] overflow-hidden">
                <div
                  className={`h-full ${
                    pct >= 100
                      ? "bg-[var(--accent-green)]"
                      : pct >= 60
                      ? "bg-[var(--accent-yellow)]"
                      : "bg-[var(--accent-red)]"
                  }`}
                  style={{ width: `${pct}%` }}
                />
              </div>
            </div>

            <div className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
              {items.length === 0 ? (
                <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
                  当前机库没有关联活跃生产计划所需的原料条目
                </div>
              ) : (
                <table className="w-full text-left border-collapse">
                  <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[11px] text-[var(--text-secondary)] border-b border-[var(--border)]">
                    <tr>
                      <th className="px-2.5 py-1.5">原料</th>
                      <th className="px-2.5 py-1.5 text-right w-28">需求</th>
                      <th className="px-2.5 py-1.5 text-right w-28">现有</th>
                      <th className="px-2.5 py-1.5 text-right w-28">缺口</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]/40">
                    {items.map((it, idx) => {
                      const nm = it.name || `#${it.type_id}`;
                      const missing = Number(it.missing ?? 0);
                      return (
                        <tr key={it.type_id ?? idx} className="hover:bg-[var(--row-hover-bg)]">
                          <td className="px-2.5 py-1.5 cursor-pointer" onDoubleClick={() => void copyText(nm)}>
                            <div className="flex items-center gap-2 min-w-0">
                              {it.type_id ? <ItemIcon typeId={it.type_id} size={18} /> : null}
                              <span className="truncate text-[var(--text-bright)]">{nm}</span>
                            </div>
                          </td>
                          <td
                            className="px-2.5 py-1.5 text-right font-mono cursor-pointer"
                            onDoubleClick={() => void copyText(String(it.need ?? 0))}
                          >
                            {fmtNum(it.need)}
                          </td>
                          <td
                            className="px-2.5 py-1.5 text-right font-mono text-[var(--accent-green)] cursor-pointer"
                            onDoubleClick={() => void copyText(String(it.owned ?? 0))}
                          >
                            {fmtNum(it.owned)}
                          </td>
                          <td
                            className={`px-2.5 py-1.5 text-right font-mono cursor-pointer ${
                              missing > 0 ? "text-[var(--accent-red)] font-semibold" : "text-[var(--text-secondary)]"
                            }`}
                            onDoubleClick={() => void copyText(missing > 0 ? String(missing) : "")}
                          >
                            {missing > 0 ? fmtNum(missing) : "已备足"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              )}
            </div>
          </>
        )}
      </div>
    </StandaloneToolWindowShell>
  );
};
