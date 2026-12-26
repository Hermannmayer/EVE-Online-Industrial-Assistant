/** AI 投资简报面板的状态、数据加载、请求发送与派生数据 Hook。 */

import { useCallback, useEffect, useMemo, useState } from "react";
import type { Dispatch, SetStateAction } from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import type { TableContextItem } from "../../../components/table/RhineDataTable";
import { useShellStore } from "../../../stores/useShellStore";
import { buildHistoryColumns, buildHistoryContextMenu } from "../components/aiInvestment/aiInvestmentColumns";
import {
  QUICK_PROMPT_KEYS,
  SCOPE_OPTIONS,
  cardItemName,
  cardTypeId,
  cleanItemName,
  numOpt,
} from "../components/aiInvestment/aiInvestmentUtils";
import type {
  AiInvestmentPaneProps,
  AlertsResponse,
  BriefCard,
  BriefHistoryRow,
  BriefScope,
  CardMenuState,
  GenerateResponse,
  HistoryFilter,
  HistoryResponse,
  HistoryStats,
  PreviewResponse,
  TradingProfile,
} from "../types/aiInvestment";

export interface AiInvestmentPaneModel {
  scope: BriefScope;
  setScope: Dispatch<SetStateAction<BriefScope>>;
  alerts: AlertsResponse;
  preview: PreviewResponse | null;
  profile: TradingProfile;
  savingProfile: boolean;
  generating: boolean;
  elapsedSec: number;
  brief: GenerateResponse | null;
  errorBanner: string;
  setErrorBanner: Dispatch<SetStateAction<string>>;
  customQuestion: string;
  setCustomQuestion: Dispatch<SetStateAction<string>>;
  watchedIds: Set<number>;
  cardMenu: CardMenuState | null;
  setCardMenu: Dispatch<SetStateAction<CardMenuState | null>>;
  historyExpanded: boolean;
  setHistoryExpanded: Dispatch<SetStateAction<boolean>>;
  historyFilter: HistoryFilter;
  setHistoryFilter: Dispatch<SetStateAction<HistoryFilter>>;
  historyItems: BriefHistoryRow[];
  historyStats: HistoryStats | null;
  loadingHistory: boolean;
  loadHistory: () => Promise<void>;
  updateProfile: (patch: Partial<TradingProfile>) => Promise<void>;
  handleGenerate: () => Promise<void>;
  handleAddWatchlist: (card: BriefCard) => Promise<void>;
  handleCopyMultibuy: (name: string) => void;
  handleAskCard: (card: BriefCard) => void;
  handleCreatePlanDraft: (card: BriefCard) => Promise<void>;
  filteredHistory: BriefHistoryRow[];
  historyColumns: ColumnDef<BriefHistoryRow, unknown>[];
  getHistoryContextMenu: (row: BriefHistoryRow) => TableContextItem<BriefHistoryRow>[];
  scopeLabel: string;
  summaryLines: string[];
  cards: BriefCard[];
  quickPrompts: string[];
}

export function useAiInvestment({
  regionId,
  refreshToken = 0,
  onSelectItem,
  onAskAi,
}: AiInvestmentPaneProps): AiInvestmentPaneModel {
  const { t } = useTranslation();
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
  const [cardMenu, setCardMenu] = useState<CardMenuState | null>(null);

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
    }
  }, []);

  const loadHistory = useCallback(async () => {
    setLoadingHistory(true);
    try {
      const res = await apiGet<HistoryResponse>("/api/pulse/ai-brief/history?limit=30");
      setHistoryItems(res.items ?? []);
      setHistoryStats(res.stats ?? null);
    } catch {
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
        pushToast(t("monitor.ai.toastProfile"), t("monitor.ai.profileSaved"), "success");
      } catch (err) {
        pushToast(t("monitor.ai.toastProfile"), t("monitor.common.saveFailed", { error: String(err) }), "error");
      } finally {
        setSavingProfile(false);
      }
    },
    [profile, pushToast, t]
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
        t("monitor.ai.toastAiMarket"),
        res.degraded ? t("monitor.ai.generatedDegraded") : t("monitor.ai.generatedBrief"),
        res.degraded ? "info" : "success"
      );
    } catch (err) {
      const msg = String(err);
      setErrorBanner(msg);
      pushToast(t("monitor.ai.toastAiMarket"), t("monitor.ai.generateFailed", { error: msg }), "error");
    } finally {
      setGenerating(false);
    }
  }, [scope, loadHistory, pushToast, t]);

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
          note: t("monitor.ai.watchlistNote", { category: card.category || t("monitor.ai.categoryFallback") }),
        });
        setWatchedIds((prev) => new Set(prev).add(tid));
        pushToast(t("monitor.ai.toastWatchAlert"), t("monitor.ai.watchlistAdded", { name }), "success");
      } catch (err) {
        pushToast(t("monitor.ai.toastWatchAlert"), t("monitor.ai.watchlistAddFailed", { error: String(err) }), "error");
      }
    },
    [regionId, pushToast, t]
  );

  const handleCopyMultibuy = useCallback(
    (name: string) => {
      const clean = cleanItemName(name);
      if (!clean) return;
      void copyToClipboard(clean);
      pushToast(t("monitor.common.copiedMultibuy"), clean, "success");
    },
    [pushToast, t]
  );

  const handleAskCard = useCallback(
    (card: BriefCard) => {
      const tid = cardTypeId(card);
      const name = cardItemName(card);
      const prompt = t("monitor.ai.askCardPrompt", { name, reason: card.reason || card.title || "" });
      const pills = tid > 0 ? [{ id: String(tid), label: name, type: "item" }] : undefined;
      onAskAi?.(prompt, pills);
    },
    [onAskAi, t]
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
        pushToast(t("monitor.ai.createPlanDraft"), t("monitor.ai.planDraftCreated", { name }), "success");
      } catch (err) {
        pushToast(t("monitor.ai.createPlanDraft"), t("monitor.ai.planDraftFailed", { error: String(err) }), "error");
      }
    },
    [pushToast, t]
  );

  const filteredHistory = useMemo(() => {
    if (historyFilter === "all") return historyItems;
    return historyItems.filter((row) => {
      const txt = String(row.outcomeText || "");
      const tok = String(row.outcomeToken || "");
      if (historyFilter === "hit") return tok ? tok === "ACCENT_GREEN" : txt === "命中";
      if (historyFilter === "miss") return tok ? tok === "ACCENT_RED" : txt === "未命中";
      return tok ? tok !== "ACCENT_GREEN" && tok !== "ACCENT_RED" : txt !== "命中" && txt !== "未命中";
    });
  }, [historyItems, historyFilter]);

  const historyColumns = useMemo<ColumnDef<BriefHistoryRow, unknown>[]>(
    () => buildHistoryColumns(t, onSelectItem),
    [t, onSelectItem]
  );

  const getHistoryContextMenu = useCallback(
    (row: BriefHistoryRow): TableContextItem<BriefHistoryRow>[] =>
      buildHistoryContextMenu(t, row, onSelectItem, handleCopyMultibuy),
    [t, onSelectItem, handleCopyMultibuy]
  );

  const scopeLabel = t(SCOPE_OPTIONS.find((s) => s.key === scope)?.labelKey ?? "monitor.ai.scopeMarket");
  const summaryLines = brief?.summary ?? [];
  const cards = brief?.cards ?? [];

  return {
    scope,
    setScope,
    alerts,
    preview,
    profile,
    savingProfile,
    generating,
    elapsedSec,
    brief,
    errorBanner,
    setErrorBanner,
    customQuestion,
    setCustomQuestion,
    watchedIds,
    cardMenu,
    setCardMenu,
    historyExpanded,
    setHistoryExpanded,
    historyFilter,
    setHistoryFilter,
    historyItems,
    historyStats,
    loadingHistory,
    loadHistory,
    updateProfile,
    handleGenerate,
    handleAddWatchlist,
    handleCopyMultibuy,
    handleAskCard,
    handleCreatePlanDraft,
    filteredHistory,
    historyColumns,
    getHistoryContextMenu,
    scopeLabel,
    summaryLines,
    cards,
    quickPrompts: QUICK_PROMPT_KEYS[scope].map((key) => t(key)),
  };
}
