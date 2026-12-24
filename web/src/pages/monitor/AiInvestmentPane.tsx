/**
 * AI 投资简报子面板（1:1 复刻 QML AiInvestmentPane.qml）：
 * 对接 /api/pulse/ai-brief/*，含 0-token 告警横幅、3 作用域预览、交易画像编辑、生成简报与卡片操作、策略追问与 7 日历史复盘表。
 */

import React, { useCallback, useEffect, useMemo, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend, fmtIsk } from "../../lib/api";
import { copyToClipboard } from "../../lib/desktop";
import { RhineDataTable, type TableContextItem } from "../../components/table/RhineDataTable";
import { RhineBadge, RhineButton, RhineCard, RhineInput } from "../../components/ui/RhineControls";
import { RhineContextMenu, type RhineMenuItem } from "../../components/ui/RhineContextMenu";
import { useShellStore } from "../../stores/useShellStore";

type BriefScope = "market" | "watchlist" | "inventory";
type HistoryFilter = "all" | "hit" | "miss" | "observing";

interface AlertTrigger {
  kind?: string;
  severity?: string;
  type_id?: number;
  title?: string;
  detail?: string;
}

interface AlertsResponse {
  count: number;
  triggers: AlertTrigger[];
  summary: string;
}

interface PreviewResponse {
  scope: string;
  label: string;
  summary: string;
  region_id: number;
}

interface TradingProfile {
  capital: string;
  focus: string;
  risk: string;
}

interface BriefCard {
  category?: string;
  direction?: string;
  title?: string;
  reason?: string;
  evidence?: string;
  typeId?: number;
  type_id?: number;
  itemName?: string;
  item_name?: string;
  actionHint?: string;
  buyLine?: number | null;
  buy_line?: number | null;
  sellLine?: number | null;
  sell_line?: number | null;
  stopLoss?: number | null;
  stop_loss?: number | null;
  expectedRoiPct?: number | null;
  currentPriceText?: string;
  horizon?: string;
  confidence?: number;
  riskLevel?: string;
  diffBadge?: string;
}

interface GenerateResponse {
  scope: string;
  summary: string[];
  cards: BriefCard[];
  mode_label: string;
  degraded: boolean;
  updated_at: string;
  profile?: TradingProfile;
  error?: string;
}

interface BriefHistoryRow {
  createdAtText?: string;
  createdAt?: string;
  date?: string;
  scope?: string;
  category?: string;
  direction?: string;
  directionText?: string;
  title?: string;
  itemName?: string;
  name?: string;
  typeId?: number;
  type_id?: number;
  recPriceText?: string;
  curPriceText?: string;
  actualChangeText?: string;
  chgToken?: string;
  outcomeText?: string;
  outcomeToken?: string;
}

interface HistoryStats {
  total: number;
  judged: number;
  hits: number;
  misses: number;
  observing: number;
  winRateText: string;
  avgChgText: string;
}

interface HistoryResponse {
  items: BriefHistoryRow[];
  stats: HistoryStats;
  total: number;
}

const SCOPE_OPTIONS: Array<{ key: BriefScope; label: string }> = [
  { key: "market", label: "综合大盘" },
  { key: "watchlist", label: "我的关注" },
  { key: "inventory", label: "我的机库与产线" },
];

const CAPITAL_OPTIONS = [
  { key: "lt10b", label: "<10亿" },
  { key: "10-50b", label: "10–50亿" },
  { key: "50-200b", label: "50–200亿" },
  { key: "gt200b", label: ">200亿" },
] as const;

const FOCUS_OPTIONS = [
  { key: "manufacturing", label: "T1/T2 制造" },
  { key: "faction_lp", label: "势力与LP" },
  { key: "materials", label: "原料囤货" },
  { key: "hauling", label: "跨区搬砖" },
] as const;

const RISK_OPTIONS = [
  { key: "conservative", label: "稳健" },
  { key: "balanced", label: "均衡" },
  { key: "aggressive", label: "激进" },
] as const;

const QUICK_PROMPTS: Record<BriefScope, string[]> = {
  market: [
    "本周适合囤什么原料？",
    "当前大盘哪个产业链毛利扩张最明显？",
    "当前拔脑农场盈亏分析",
    "帮我挑高流动性 LP 变现品",
  ],
  watchlist: [
    "我关注的物品哪些接近买点？",
    "关注清单里哪些风险偏高需警惕？",
    "对比我关注标的的近期流动性与价差",
    "帮我规划关注物品的分批建仓/止盈",
  ],
  inventory: [
    "诊断我机库哪些货该优先清仓",
    "我的活跃制造计划原料成本有何变动？",
    "当前库存有哪些物料急需低位补料？",
    "机库现有材料最适合转产什么成品？",
  ],
};

function cleanItemName(name: string): string {
  return name.replace(/\*+$/g, "").trim();
}

function cardTypeId(card: BriefCard): number {
  return Number(card.typeId ?? card.type_id ?? 0) || 0;
}

function cardItemName(card: BriefCard): string {
  return String(card.itemName || card.item_name || card.title || cardTypeId(card) || "").trim();
}

function numOpt(v: unknown): number | null {
  const n = Number(v);
  return v !== null && v !== undefined && Number.isFinite(n) && n > 0 ? n : null;
}

function directionBadge(dir: string | undefined): { label: string; tone: "green" | "red" | "purple" | "neutral" } | null {
  const d = String(dir || "").toLowerCase();
  if (d === "long") return { label: "做多", tone: "green" };
  if (d === "short") return { label: "看空", tone: "red" };
  if (d === "arb") return { label: "套利", tone: "purple" };
  if (d === "neutral") return { label: "观望", tone: "neutral" };
  return null;
}

function categoryTone(cat: string | undefined): "cyan" | "yellow" | "green" | "purple" | "red" | "primary" {
  const s = String(cat || "");
  if (s.includes("产线") || s.includes("制造")) return "cyan";
  if (s.includes("止盈") || s.includes("清仓") || s.includes("库存")) return "yellow";
  if (s.includes("建仓") || s.includes("囤货") || s.includes("进料") || s.includes("机会")) return "green";
  if (s.includes("套利") || s.includes("周期") || s.includes("LP")) return "purple";
  if (s.includes("风险")) return "red";
  return "primary";
}

function riskTone(risk: string | undefined): "red" | "yellow" | "green" | "neutral" {
  const s = String(risk || "").toLowerCase();
  if (s.includes("高") || s === "high") return "red";
  if (s.includes("中") || s === "med" || s === "medium") return "yellow";
  if (s.includes("低") || s === "low") return "green";
  return "neutral";
}

function historyRowTid(row: BriefHistoryRow): number {
  return Number(row.typeId ?? row.type_id ?? 0) || 0;
}

export const AiInvestmentPane: React.FC<{
  regionId: number;
  refreshToken?: number;
  onSelectItem?: (typeId: number, name: string) => void;
  onAskAi?: (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => void;
}> = ({ regionId, refreshToken = 0, onSelectItem, onAskAi }) => {
  const pushToast = useShellStore((s) => s.pushToast);

  const [scope, setScope] = useState<BriefScope>("market");
  const [alerts, setAlerts] = useState<AlertsResponse>({ count: 0, triggers: [], summary: "" });
  const [preview, setPreview] = useState<PreviewResponse | null>(null);
  const [profile, setProfile] = useState<TradingProfile>({
    capital: "10-50b",
    focus: "manufacturing",
    risk: "balanced",
  });
  const [savingProfile, setSavingProfile] = useState(false);

  const [generating, setGenerating] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [brief, setBrief] = useState<GenerateResponse | null>(null);
  const [errorBanner, setErrorBanner] = useState("");
  const [customQuestion, setCustomQuestion] = useState("");

  const [watchedIds, setWatchedIds] = useState<Set<number>>(new Set());
  const [cardMenu, setCardMenu] = useState<{ x: number; y: number; card: BriefCard } | null>(null);

  const [historyExpanded, setHistoryExpanded] = useState(true);
  const [historyFilter, setHistoryFilter] = useState<HistoryFilter>("all");
  const [historyItems, setHistoryItems] = useState<BriefHistoryRow[]>([]);
  const [historyStats, setHistoryStats] = useState<HistoryStats | null>(null);
  const [loadingHistory, setLoadingHistory] = useState(false);

  const loadAlerts = useCallback(async () => {
    try {
      const res = await apiGet<AlertsResponse>(`/api/pulse/ai-brief/alerts?region_id=${regionId || 10000002}`);
      setAlerts({
        count: Number(res.count || 0),
        triggers: res.triggers ?? [],
        summary: String(res.summary || ""),
      });
    } catch {
      // ignore alert error
    }
  }, [regionId]);

  const loadPreview = useCallback(async () => {
    try {
      const res = await apiGet<PreviewResponse>(
        `/api/pulse/ai-brief/preview?scope=${scope}&region_id=${regionId || 10000002}`
      );
      setPreview(res);
    } catch {
      setPreview(null);
    }
  }, [scope, regionId]);

  const loadProfile = useCallback(async () => {
    try {
      const res = await apiGet<TradingProfile>("/api/pulse/ai-brief/profile");
      setProfile({
        capital: res.capital || "10-50b",
        focus: res.focus || "manufacturing",
        risk: res.risk || "balanced",
      });
    } catch {
      // keep default profile
    }
  }, []);

  const loadWatchlist = useCallback(async () => {
    try {
      const res = await apiGet<{ items?: Array<{ type_id?: number }> }>("/api/pulse/watchlist");
      const ids = new Set<number>();
      for (const it of res.items ?? []) {
        const tid = Number(it.type_id ?? 0);
        if (tid > 0) ids.add(tid);
      }
      setWatchedIds(ids);
    } catch {
      // ignore watchlist error
    }
  }, []);

  const loadHistory = useCallback(async () => {
    setLoadingHistory(true);
    try {
      const res = await apiGet<HistoryResponse>("/api/pulse/ai-brief/history?limit=30");
      setHistoryItems(res.items ?? []);
      setHistoryStats(res.stats ?? null);
    } catch {
      // keep previous history
    } finally {
      setLoadingHistory(false);
    }
  }, []);

  useEffect(() => {
    void loadAlerts();
    void loadProfile();
    void loadWatchlist();
    void loadHistory();
  }, [loadAlerts, loadProfile, loadWatchlist, loadHistory, refreshToken]);

  useEffect(() => {
    void loadPreview();
  }, [loadPreview, refreshToken]);

  useEffect(() => {
    if (!generating) return;
    setElapsedSec(0);
    const timer = window.setInterval(() => setElapsedSec((s) => s + 1), 1000);
    return () => window.clearInterval(timer);
  }, [generating]);

  const updateProfile = useCallback(
    async (patch: Partial<TradingProfile>) => {
      const next = { ...profile, ...patch };
      setProfile(next);
      setSavingProfile(true);
      try {
        await apiSend("PATCH", "/api/pulse/ai-brief/profile", next);
        pushToast("交易画像", "已保存资金与风险偏好", "success");
      } catch (err) {
        pushToast("交易画像", `保存失败：${String(err)}`, "error");
      } finally {
        setSavingProfile(false);
      }
    },
    [profile, pushToast]
  );

  const handleGenerate = useCallback(async () => {
    setGenerating(true);
    setErrorBanner("");
    try {
      const res = await apiSend<GenerateResponse>("POST", "/api/pulse/ai-brief/generate", { scope });
      setBrief(res);
      if (res.error) setErrorBanner(res.error);
      void loadHistory();
      pushToast(
        "AI 市场研判",
        res.degraded ? "已生成本地规则研判（降级模式）" : "已生成结构化 AI 市场简报",
        res.degraded ? "info" : "success"
      );
    } catch (err) {
      const msg = String(err);
      setErrorBanner(msg);
      pushToast("AI 市场研判", `生成失败：${msg}`, "error");
    } finally {
      setGenerating(false);
    }
  }, [scope, loadHistory, pushToast]);

  const handleAddWatchlist = useCallback(
    async (card: BriefCard) => {
      const tid = cardTypeId(card);
      const name = cardItemName(card);
      if (tid <= 0) return;
      const buyTh = numOpt(card.buyLine ?? card.buy_line);
      const sellTh = numOpt(card.sellLine ?? card.sell_line);
      try {
        await apiSend("POST", "/api/pulse/watchlist", {
          type_id: tid,
          region_id: regionId || 10000002,
          ...(buyTh !== null ? { price_threshold_buy: buyTh } : {}),
          ...(sellTh !== null ? { price_threshold_sell: sellTh } : {}),
          note: `AI 简报预警 · ${card.category || "线索"}`,
        });
        setWatchedIds((prev) => new Set(prev).add(tid));
        pushToast("关注预警", `已将「${name}」加入关注并写入阈值`, "success");
      } catch (err) {
        pushToast("关注预警", `写入失败：${String(err)}`, "error");
      }
    },
    [regionId, pushToast]
  );

  const handleCopyMultibuy = useCallback(
    (name: string) => {
      const clean = cleanItemName(name);
      if (!clean) return;
      void copyToClipboard(clean);
      pushToast("已复制 Multibuy", clean, "success");
    },
    [pushToast]
  );

  const handleAskCard = useCallback(
    (card: BriefCard) => {
      const tid = cardTypeId(card);
      const name = cardItemName(card);
      const prompt = `请深入分析「${name}」的当前机会与风险：${card.reason || card.title || ""}`;
      const pills = tid > 0 ? [{ id: String(tid), label: name, type: "item" }] : undefined;
      onAskAi?.(prompt, pills);
    },
    [onAskAi]
  );

  const handleCreatePlanDraft = useCallback(
    async (card: BriefCard) => {
      const tid = cardTypeId(card);
      const name = cleanItemName(cardItemName(card));
      if (tid <= 0) return;
      try {
        await apiSend("POST", "/api/industry/plans", {
          product_type_id: tid,
          product_name: name,
          runs: 1,
          parallels: 1,
        });
        pushToast("生成制造草案", `已为「${name}」创建制造计划草案`, "success");
      } catch (err) {
        pushToast("生成制造草案", `创建失败：${String(err)}`, "error");
      }
    },
    [pushToast]
  );

  const filteredHistory = useMemo(() => {
    if (historyFilter === "all") return historyItems;
    return historyItems.filter((row) => {
      const txt = String(row.outcomeText || "");
      const tok = String(row.outcomeToken || "");
      if (historyFilter === "hit") return tok === "ACCENT_GREEN" || txt.includes("命中");
      if (historyFilter === "miss") return tok === "ACCENT_RED" || txt.includes("未命中");
      return tok !== "ACCENT_GREEN" && tok !== "ACCENT_RED" && !txt.includes("命中") && !txt.includes("未命中");
    });
  }, [historyItems, historyFilter]);

  const historyColumns = useMemo<ColumnDef<BriefHistoryRow, unknown>[]>(
    () => [
      {
        header: "时间",
        accessorKey: "createdAtText",
        size: 135,
        cell: (c) => (
          <span className="text-[var(--text-secondary)]">
            {String(c.row.original.createdAtText || c.row.original.date || "—")}
          </span>
        ),
      },
      {
        header: "方向 / 分类",
        id: "directionText",
        size: 110,
        cell: (c) => {
          const label = String(c.row.original.directionText || c.row.original.category || "—");
          return <RhineBadge tone={categoryTone(label)}>{label}</RhineBadge>;
        },
      },
      {
        header: "物品",
        accessorKey: "itemName",
        size: 200,
        meta: { stretch: true },
        cell: (c) => {
          const r = c.row.original;
          const tid = historyRowTid(r);
          const nm = String(r.itemName || r.name || "—");
          return (
            <button
              type="button"
              disabled={tid <= 0}
              onClick={(e) => {
                e.stopPropagation();
                if (tid > 0) onSelectItem?.(tid, nm);
              }}
              className={`text-left truncate max-w-full ${
                tid > 0 ? "text-[var(--text-bright)] hover:text-[var(--primary)] cursor-pointer" : "text-[var(--text-primary)]"
              }`}
            >
              {nm}
            </button>
          );
        },
      },
      {
        header: "推荐价 → 现价",
        id: "price_compare",
        size: 170,
        meta: { align: "right" },
        cell: (c) => (
          <span className="tabular-nums text-[var(--text-primary)]">
            {c.row.original.recPriceText || "—"} → {c.row.original.curPriceText || "—"}
          </span>
        ),
      },
      {
        header: "实际涨跌",
        accessorKey: "actualChangeText",
        size: 95,
        meta: { align: "right" },
        cell: (c) => {
          const str = String(c.row.original.actualChangeText || "—");
          const tok = String(c.row.original.chgToken || "");
          const cls =
            tok === "ACCENT_GREEN" || str.startsWith("+")
              ? "text-[var(--accent-green)]"
              : tok === "ACCENT_RED" || str.startsWith("-")
              ? "text-[var(--accent-red)]"
              : "text-[var(--text-secondary)]";
          return <span className={`font-semibold tabular-nums ${cls}`}>{str}</span>;
        },
      },
      {
        header: "复盘结果",
        accessorKey: "outcomeText",
        size: 92,
        meta: { align: "right" },
        cell: (c) => {
          const txt = String(c.row.original.outcomeText || "—");
          const tok = String(c.row.original.outcomeToken || "");
          const tone = tok === "ACCENT_GREEN" ? "green" : tok === "ACCENT_RED" ? "red" : "neutral";
          return <RhineBadge tone={tone}>{txt}</RhineBadge>;
        },
      },
    ],
    [onSelectItem]
  );

  const getHistoryContextMenu = useCallback(
    (row: BriefHistoryRow): TableContextItem<BriefHistoryRow>[] => {
      const tid = historyRowTid(row);
      const nm = String(row.itemName || row.name || "");
      return [
        { label: "看 K 线 / 详情", disabled: tid <= 0, onClick: () => onSelectItem?.(tid, nm) },
        { label: "复制 Multibuy", disabled: !nm, onClick: () => handleCopyMultibuy(nm) },
      ];
    },
    [onSelectItem, handleCopyMultibuy]
  );

  const scopeLabel = SCOPE_OPTIONS.find((s) => s.key === scope)?.label ?? "综合大盘";
  const summaryLines = brief?.summary ?? [];
  const cards = brief?.cards ?? [];

  return (
    <div className="flex flex-col gap-2.5 h-full min-h-0 overflow-y-auto pr-0.5">
      {/* 0-Token 事件驱动告警横幅 */}
      {alerts.count > 0 && (
        <div className="shrink-0 bg-[var(--bg-surface-light)] border border-[var(--accent-red)] rounded-[2px] px-3 py-2 flex flex-col gap-1.5">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <div className="flex items-center gap-2 min-w-0">
              <span className="inline-block w-2 h-2 rounded-full bg-[var(--accent-red)] shrink-0" />
              <RhineBadge tone="red">0-Token 告警 · {alerts.count}</RhineBadge>
              <span className="font-semibold text-[var(--text-bright)]" style={{ fontSize: "var(--fs-sm)" }}>
                {alerts.summary || `检测到 ${alerts.count} 条触发信号，可立即生成研判分析`}
              </span>
            </div>
            <RhineButton
              size="compact"
              variant="primary"
              disabled={generating}
              onClick={() => void handleGenerate()}
            >
              立即生成研判
            </RhineButton>
          </div>
          {alerts.triggers.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {alerts.triggers.map((t, i) => (
                <RhineBadge key={i} tone={t.severity === "high" ? "red" : "yellow"}>
                  {t.title || t.detail || t.kind}
                </RhineBadge>
              ))}
            </div>
          )}
        </div>
      )}

      {/* 顶部控制栏：3 作用域切换 + 生成按钮 + 状态徽标 */}
      <div className="shrink-0 flex items-center flex-wrap gap-2">
        <div className="flex items-center gap-1">
          {SCOPE_OPTIONS.map((opt) => (
            <RhineButton
              key={opt.key}
              size="compact"
              variant={scope === opt.key ? "primary" : "default"}
              onClick={() => setScope(opt.key)}
            >
              {opt.label}
            </RhineButton>
          ))}
        </div>

        <RhineButton
          variant="primary"
          disabled={generating}
          onClick={() => void handleGenerate()}
        >
          {generating ? `研判生成中…（${elapsedSec}s）` : "生成 AI 市场研判"}
        </RhineButton>

        <RhineBadge tone={brief?.degraded ? "yellow" : brief ? "green" : "neutral"}>
          {brief
            ? `${brief.mode_label}${brief.updated_at ? ` · ${brief.updated_at}` : ""}`
            : "待生成"}
        </RhineBadge>

        {alerts.count === 0 && (
          <RhineBadge tone="neutral" className="ml-auto">
            当前无 0-Token 告警
          </RhineBadge>
        )}
      </div>

      {/* 错误 / 降级提示条 */}
      {errorBanner && (
        <div
          className="shrink-0 bg-[var(--bg-surface-light)] border border-[var(--accent-red)] rounded-[2px] px-3 py-1.5 flex items-center justify-between gap-2"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          <span className="text-[var(--accent-red)]">研判生成提示：{errorBanner}</span>
          <div className="flex items-center gap-1 shrink-0">
            <RhineButton size="compact" variant="primary" disabled={generating} onClick={() => void handleGenerate()}>
              重试
            </RhineButton>
            <RhineButton size="compact" onClick={() => setErrorBanner("")}>
              关闭
            </RhineButton>
          </div>
        </div>
      )}

      {/* 实时作用域预览条 + 免责声明 */}
      <div
        className="shrink-0 bg-[var(--bg-surface-light)] border border-[var(--primary)]/70 rounded-[2px] px-3 py-1.5 flex items-center justify-between gap-2 flex-wrap"
        style={{ fontSize: "var(--fs-sm)" }}
      >
        <span className="text-[var(--text-primary)]">
          {preview?.summary || `范围：${scopeLabel}`}
        </span>
        <span className="text-[var(--text-secondary)]">研判基于本地快照生成，仅供参考。</span>
      </div>

      {/* 交易画像编辑卡 */}
      <RhineCard
        title="交易画像偏好"
        extra={
          savingProfile ? (
            <RhineBadge tone="cyan">保存中...</RhineBadge>
          ) : (
            <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
              点击即自动保存
            </span>
          )
        }
        className="shrink-0"
      >
        <div className="px-3 py-2 flex flex-wrap items-center gap-x-5 gap-y-2" style={{ fontSize: "var(--fs-sm)" }}>
          <div className="flex items-center gap-1">
            <span className="text-[var(--text-secondary)] mr-1">流动资金：</span>
            {CAPITAL_OPTIONS.map((opt) => (
              <RhineButton
                key={opt.key}
                size="compact"
                variant={profile.capital === opt.key ? "primary" : "default"}
                onClick={() => void updateProfile({ capital: opt.key })}
              >
                {opt.label}
              </RhineButton>
            ))}
          </div>

          <div className="flex items-center gap-1">
            <span className="text-[var(--text-secondary)] mr-1">主攻方向：</span>
            {FOCUS_OPTIONS.map((opt) => (
              <RhineButton
                key={opt.key}
                size="compact"
                variant={profile.focus === opt.key ? "primary" : "default"}
                onClick={() => void updateProfile({ focus: opt.key })}
              >
                {opt.label}
              </RhineButton>
            ))}
          </div>

          <div className="flex items-center gap-1">
            <span className="text-[var(--text-secondary)] mr-1">风险偏好：</span>
            {RISK_OPTIONS.map((opt) => (
              <RhineButton
                key={opt.key}
                size="compact"
                variant={profile.risk === opt.key ? "primary" : "default"}
                onClick={() => void updateProfile({ risk: opt.key })}
              >
                {opt.label}
              </RhineButton>
            ))}
          </div>
        </div>
      </RhineCard>

      {/* 今日 AI 市场简报 */}
      <RhineCard title="今日 AI 市场简报" className="shrink-0">
        <div className="px-3 py-2 flex flex-col gap-1.5" style={{ fontSize: "var(--fs-base)" }}>
          {summaryLines.length === 0 ? (
            <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
              尚未生成研判，点击上方「生成 AI 市场研判」。
            </span>
          ) : (
            summaryLines.map((line, i) => (
              <div key={i} className="text-[var(--text-primary)] leading-relaxed">
                • {line}
              </div>
            ))
          )}
        </div>
      </RhineCard>

      {/* 结构化机会与风险卡片 */}
      <RhineCard
        title={`机会与风险清单（${cards.length}）`}
        extra={brief?.degraded ? <RhineBadge tone="yellow">本地规则降级</RhineBadge> : undefined}
        className="shrink-0"
      >
        <div className="p-2.5 flex flex-col gap-2">
          {cards.length === 0 ? (
            <div className="py-6 text-center text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
              暂无机会与风险卡片。
            </div>
          ) : (
            cards.map((card, idx) => {
              const tid = cardTypeId(card);
              const name = cardItemName(card);
              const dir = directionBadge(card.direction);
              const buyLine = numOpt(card.buyLine ?? card.buy_line);
              const sellLine = numOpt(card.sellLine ?? card.sell_line);
              const stopLoss = numOpt(card.stopLoss ?? card.stop_loss);
              const roi =
                card.expectedRoiPct !== null && card.expectedRoiPct !== undefined && Number.isFinite(Number(card.expectedRoiPct))
                  ? Number(card.expectedRoiPct)
                  : null;
              const watched = tid > 0 && watchedIds.has(tid);

              return (
                <div
                  key={`${tid}-${idx}`}
                  onContextMenu={(ev) => {
                    ev.preventDefault();
                    setCardMenu({ x: ev.clientX, y: ev.clientY, card });
                  }}
                  className="bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] p-2.5 flex flex-col gap-1.5 hover:border-[var(--primary)]/50 transition-colors"
                >
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <div className="flex items-center gap-2 min-w-0">
                      <RhineBadge tone={categoryTone(card.category)}>{card.category || "线索"}</RhineBadge>
                      <span className="font-semibold text-[var(--text-bright)] truncate" style={{ fontSize: "var(--fs-base)" }}>
                        {card.title || name}
                      </span>
                    </div>
                    <div className="flex items-center gap-1 shrink-0">
                      {tid > 0 && (
                        <RhineButton size="compact" onClick={() => onSelectItem?.(tid, name)}>
                          K线
                        </RhineButton>
                      )}
                      {tid > 0 && (
                        <RhineButton
                          size="compact"
                          variant={watched ? "primary" : "default"}
                          onClick={() => void handleAddWatchlist(card)}
                        >
                          {watched ? "✓ 已关注" : "+关注预警"}
                        </RhineButton>
                      )}
                      {onAskAi && (
                        <RhineButton size="compact" onClick={() => handleAskCard(card)}>
                          推入 AI 问答
                        </RhineButton>
                      )}
                      {name && (
                        <RhineButton size="compact" onClick={() => handleCopyMultibuy(name)}>
                          复制 Multibuy
                        </RhineButton>
                      )}
                    </div>
                  </div>

                  {/* 结构化标签 */}
                  <div className="flex flex-wrap items-center gap-1.5">
                    {dir && <RhineBadge tone={dir.tone}>{dir.label}</RhineBadge>}
                    {card.horizon && <RhineBadge tone="neutral">{card.horizon}</RhineBadge>}
                    {card.confidence !== undefined && card.confidence > 0 && (
                      <RhineBadge tone={card.confidence >= 75 ? "cyan" : "neutral"}>
                        置信 {card.confidence}%
                      </RhineBadge>
                    )}
                    {card.riskLevel && (
                      <RhineBadge tone={riskTone(card.riskLevel)}>
                        {card.riskLevel.includes("风险") ? card.riskLevel : `${card.riskLevel}风险`}
                      </RhineBadge>
                    )}
                    {card.diffBadge && <RhineBadge tone="cyan">{card.diffBadge}</RhineBadge>}
                  </div>

                  {/* 价格与风控条 */}
                  {(buyLine !== null || sellLine !== null || stopLoss !== null || roi !== null || card.currentPriceText) && (
                    <div
                      className="flex flex-wrap items-center gap-3 px-2 py-1 bg-[var(--bg-surface)] border border-[var(--border)]/60 rounded-[2px] tabular-nums"
                      style={{ fontSize: "var(--fs-sm)" }}
                    >
                      {card.currentPriceText && (
                        <span className="text-[var(--text-primary)]">现价 {card.currentPriceText}</span>
                      )}
                      {buyLine !== null && (
                        <span className="text-[var(--accent-green)] font-semibold">
                          进场/进料 {fmtIsk(buyLine, 2)}
                        </span>
                      )}
                      {sellLine !== null && (
                        <span className="text-[var(--accent-cyan)] font-semibold">
                          止盈目标 {fmtIsk(sellLine, 2)}
                        </span>
                      )}
                      {stopLoss !== null && (
                        <span className="text-[var(--accent-red)]">止损 {fmtIsk(stopLoss, 2)}</span>
                      )}
                      {roi !== null && (
                        <span
                          className={`font-semibold ${
                            roi >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"
                          }`}
                        >
                          预期 ROI {roi >= 0 ? "+" : ""}
                          {roi.toFixed(1)}%
                        </span>
                      )}
                    </div>
                  )}

                  {card.reason && (
                    <div className="text-[var(--text-primary)]" style={{ fontSize: "var(--fs-sm)" }}>
                      {card.reason}
                    </div>
                  )}
                  {card.evidence && (
                    <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                      依据：{card.evidence}
                    </div>
                  )}
                  {card.actionHint && (
                    <div className="text-[var(--accent-cyan)] font-semibold" style={{ fontSize: "var(--fs-sm)" }}>
                      建议动作：{card.actionHint}
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>
      </RhineCard>

      {/* 快捷策略追问 */}
      <RhineCard title={`策略追问 · ${scopeLabel}`} className="shrink-0">
        <div className="p-2.5 flex flex-col gap-2">
          <div className="flex flex-wrap gap-1.5">
            {QUICK_PROMPTS[scope].map((q) => (
              <RhineButton
                key={q}
                size="compact"
                onClick={() => onAskAi?.(q)}
              >
                {q}
              </RhineButton>
            ))}
          </div>
          <div className="flex items-center gap-2">
            <RhineInput
              className="flex-1"
              value={customQuestion}
              onChange={(e) => setCustomQuestion(e.target.value)}
              placeholder="输入自定义追问，回车推送到 AI 助手深入分析…"
              onKeyDown={(e) => {
                if (e.key === "Enter" && customQuestion.trim()) {
                  onAskAi?.(customQuestion.trim());
                  setCustomQuestion("");
                }
              }}
            />
            <RhineButton
              size="compact"
              variant="primary"
              disabled={!customQuestion.trim()}
              onClick={() => {
                if (!customQuestion.trim()) return;
                onAskAi?.(customQuestion.trim());
                setCustomQuestion("");
              }}
            >
              推送 AI
            </RhineButton>
          </div>
        </div>
      </RhineCard>

      {/* 7 日历史复盘表 */}
      <RhineCard
        title={`历史研判 7 日复盘（${historyItems.length} 条）`}
        extra={
          <div className="flex items-center gap-1.5">
            <RhineButton size="compact" disabled={loadingHistory} onClick={() => void loadHistory()}>
              {loadingHistory ? "刷新中..." : "刷新复盘"}
            </RhineButton>
            <RhineButton size="compact" onClick={() => setHistoryExpanded((v) => !v)}>
              {historyExpanded ? "收起" : "展开"}
            </RhineButton>
          </div>
        }
        className="shrink-0"
      >
        {historyExpanded && (
          <div className="flex flex-col">
            <div
              className="px-2.5 py-2 border-b border-[var(--border)]/60 flex flex-wrap items-center justify-between gap-2 tabular-nums"
              style={{ fontSize: "var(--fs-sm)" }}
            >
              <div className="flex flex-wrap items-center gap-3">
                <span className="text-[var(--accent-cyan)] font-semibold">
                  胜率 {historyStats?.winRateText ?? "—"}
                </span>
                <span className="text-[var(--accent-green)]">命中 {historyStats?.hits ?? 0}</span>
                <span className="text-[var(--accent-red)]">未命中 {historyStats?.misses ?? 0}</span>
                <span className="text-[var(--text-secondary)]">观察中 {historyStats?.observing ?? 0}</span>
                <span className="text-[var(--text-primary)]">
                  平均涨跌 {historyStats?.avgChgText ?? "—"}
                </span>
              </div>

              <div className="flex items-center gap-1">
                {([
                  { key: "all", label: "全部" },
                  { key: "hit", label: "命中" },
                  { key: "miss", label: "未命中" },
                  { key: "observing", label: "观察中" },
                ] as const).map((f) => (
                  <RhineButton
                    key={f.key}
                    size="compact"
                    variant={historyFilter === f.key ? "primary" : "default"}
                    onClick={() => setHistoryFilter(f.key)}
                  >
                    {f.label}
                  </RhineButton>
                ))}
              </div>
            </div>

            <div className="h-[300px]">
              <RhineDataTable
                data={filteredHistory}
                columns={historyColumns}
                persistKey="pulse.ai_brief.history"
                emptyText={historyItems.length === 0 ? "暂无历史复盘记录。" : "当前筛选条件下无匹配的复盘记录。"}
                getRowId={(r, i) => `${historyRowTid(r)}-${r.createdAtText || i}-${i}`}
                onRowDoubleClick={(r) => {
                  const tid = historyRowTid(r);
                  if (tid > 0) onSelectItem?.(tid, String(r.itemName || r.name || tid));
                }}
                getContextMenu={getHistoryContextMenu}
              />
            </div>
          </div>
        )}
      </RhineCard>

      {/* AI 推荐卡片右键菜单 */}
      <RhineContextMenu
        open={Boolean(cardMenu)}
        x={cardMenu?.x ?? 0}
        y={cardMenu?.y ?? 0}
        onClose={() => setCardMenu(null)}
        items={
          cardMenu
            ? (() => {
                const c = cardMenu.card;
                const tid = cardTypeId(c);
                const name = cardItemName(c);
                const watched = tid > 0 && watchedIds.has(tid);
                return [
                  {
                    key: "alert-line",
                    label: "写入预警线",
                    icon: "bell",
                    disabled: tid <= 0,
                    onClick: () => void handleAddWatchlist(c),
                  },
                  {
                    key: "plan-draft",
                    label: "生成制造草案",
                    icon: "factory",
                    disabled: tid <= 0,
                    onClick: () => void handleCreatePlanDraft(c),
                  },
                  {
                    key: "kline",
                    label: "看 K 线",
                    icon: "chart-line",
                    disabled: tid <= 0,
                    onClick: () => onSelectItem?.(tid, name),
                  },
                  {
                    key: "watch",
                    label: watched ? "更新关注预警" : "加关注",
                    icon: "star",
                    disabled: tid <= 0,
                    onClick: () => void handleAddWatchlist(c),
                  },
                  { key: "div-1", divider: true },
                  {
                    key: "copy-mb",
                    label: "复制 Multibuy",
                    icon: "copy",
                    disabled: !name,
                    onClick: () => handleCopyMultibuy(name),
                  },
                  ...(onAskAi
                    ? [
                        {
                          key: "ask-ai",
                          label: "问 AI",
                          icon: "lightbulb",
                          onClick: () => handleAskCard(c),
                        },
                      ]
                    : []),
                ] satisfies RhineMenuItem[];
              })()
            : []
        }
      />
    </div>
  );
};
