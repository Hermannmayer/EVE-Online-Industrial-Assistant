/**
 * 市场监测页（MarketMonitorPage）：统一整合关注列表（WatchlistPane）与市场脉搏全部 9 个子面板。
 */
import React, { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../../lib/api";
import { useActiveSignal } from "../../hooks/useActiveSignal";
import { useShellStore } from "../../stores/useShellStore";
import { RhineButton, RhineSelect, RhineTabs } from "../../components/ui/RhineControls";
import { WatchlistPane } from "./WatchlistPane";
import {
  PulseChartPanel,
  PulseDetailDrawer,
  PulseIndexCards,
  PulseMoverTables,
  type PulseOverviewData,
} from "./PulseCorePanes";
import { PlexSpPane } from "./PlexSpPane";
import { LpStorePane } from "./LpStorePane";
import { MacroMatrixPane } from "./MacroMatrixPane";

type MonitorTab = "chains" | "watchlist" | "plex" | "lp" | "macro";

const HUB_OPTIONS = [
  { value: 10000002, labelKey: "monitor.page.hubJita" },
  { value: 10000043, labelKey: "monitor.page.hubAmarr" },
  { value: 10000032, labelKey: "monitor.page.hubDodixie" },
  { value: 10000030, labelKey: "monitor.page.hubRens" },
  { value: 10000042, labelKey: "monitor.page.hubHek" },
];

const MONITOR_TABS: Array<{ key: MonitorTab; labelKey: string }> = [
  { key: "chains", labelKey: "monitor.page.tabChains" },
  { key: "watchlist", labelKey: "monitor.page.tabWatchlist" },
  { key: "plex", labelKey: "monitor.page.tabPlex" },
  { key: "lp", labelKey: "monitor.page.tabLp" },
  { key: "macro", labelKey: "monitor.page.tabMacro" },
];

export const MarketMonitorPage: React.FC<{ active?: boolean }> = ({ active = true }) => {
  const { t } = useTranslation();
  const askAi = useShellStore((s) => s.askAi);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);
  const rawSseVersion = useShellStore(
    (s) =>
      (s.eventVersion.watchlist_changed ?? 0) +
      (s.eventVersion.prices_updated ?? 0) +
      (s.eventVersion.plans_changed ?? 0)
  );
  const sseVersion = useActiveSignal(rawSseVersion, active);
  const setAiAlertBadge = useShellStore((s) => s.setAiAlertBadge);

  const [activeTab, setActiveTab] = useState<MonitorTab>("chains");
  const mountedTabsRef = useRef<Set<MonitorTab>>(new Set([activeTab]));
  mountedTabsRef.current.add(activeTab);
  const mountedTabs = mountedTabsRef.current;
  const [guideVisible, setGuideVisible] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem("eve_pulse_guide_dismissed") !== "1";
    } catch {
      return true;
    }
  });
  const dismissGuide = useCallback(() => {
    setGuideVisible(false);
    try {
      window.localStorage.setItem("eve_pulse_guide_dismissed", "1");
    } catch {
      // ignore storage errors
    }
  }, []);
  const reopenGuide = useCallback(() => {
    setGuideVisible(true);
    try {
      window.localStorage.removeItem("eve_pulse_guide_dismissed");
    } catch {
      // ignore storage errors
    }
  }, []);
  const [regionId, setRegionId] = useState<number>(10000002);
  const [days, setDays] = useState<number>(90);
  const [chainKey, setChainKey] = useState<string>("");
  const [catalogQuery, setCatalogQuery] = useState<string>("");
  const [overview, setOverview] = useState<PulseOverviewData | null>(null);
  const [overviewLoading, setOverviewLoading] = useState<boolean>(false);
  const [drawerOpen, setDrawerOpen] = useState<boolean>(false);
  const [drawerTypeId, setDrawerTypeId] = useState<number | null>(null);
  const [drawerName, setDrawerName] = useState<string>("");
  const [drawerRegionId, setDrawerRegionId] = useState<number | null>(null);
  const [radarState, setRadarState] = useState<{ count: number; summary: string }>({ count: 0, summary: "" });
  const [refreshTick, setRefreshTick] = useState<number>(0);
  const chainKeyRef = useRef<string>("");
  const chainReqSeqRef = useRef<number>(0);
  const overviewReqRef = useRef<number>(0);
  const chainCacheRef = useRef<
    Map<string, { chain: Record<string, unknown>; catalog: Array<Record<string, unknown>> }>
  >(new Map());

  useEffect(() => {
    chainKeyRef.current = chainKey;
  }, [chainKey]);

  useEffect(() => {
    chainCacheRef.current.clear();
  }, [refreshTick, sseVersion]);

  useEffect(() => {
    setAiAlertBadge(0);
  }, [setAiAlertBadge]);

  useEffect(() => {
    let cancelled = false;
    void apiGet<{ count?: number; summary?: string }>(`/api/pulse/ai-brief/alerts?region_id=${regionId}`)
      .then((res) => {
        if (!cancelled) {
          setRadarState({ count: Number(res.count || 0), summary: String(res.summary || "") });
        }
      })
      .catch(() => {
        if (!cancelled) setRadarState({ count: 0, summary: "" });
      });
    return () => {
      cancelled = true;
    };
  }, [regionId, refreshTick, sseVersion]);

  const loadOverview = useCallback(
    async (opts?: { chain?: string; query?: string }) => {
      const reqId = ++overviewReqRef.current;
      setOverviewLoading(true);
      try {
        const targetChain = opts?.chain ?? chainKeyRef.current;
        const qs = new URLSearchParams({
          region_id: String(regionId),
          days: String(days),
          chain_key: targetChain,
          catalog_query: opts?.query ?? catalogQuery,
        });
        const data = await apiGet<PulseOverviewData>(`/api/pulse/overview?${qs.toString()}`);
        if (reqId !== overviewReqRef.current) return;
        setOverview(data);
        const selKey = String(data.selected_chain_key || targetChain || "");
        if (selKey && data.active_chain && !opts?.query && !catalogQuery.trim()) {
          chainCacheRef.current.set(`${regionId}:${days}:${selKey}`, {
            chain: data.active_chain,
            catalog: Array.isArray(data.catalog) ? data.catalog : [],
          });
        }
        if (data.selected_chain_key && data.selected_chain_key !== chainKeyRef.current) {
          chainKeyRef.current = data.selected_chain_key;
          setChainKey(data.selected_chain_key);
        }
      } catch {
        if (reqId !== overviewReqRef.current) return;
        setOverview(null);
      } finally {
        if (reqId === overviewReqRef.current) setOverviewLoading(false);
      }
    },
    [regionId, days, catalogQuery],
  );

  useEffect(() => {
    return () => {
      overviewReqRef.current += 1;
    };
  }, []);

  const handleSelectChain = useCallback(
    (k: string) => {
      const nextKey = String(k || "").trim();
      if (!nextKey) return;
      chainKeyRef.current = nextKey;
      setChainKey(nextKey);

      const cacheKey = `${regionId}:${days}:${nextKey}`;
      const cached = chainCacheRef.current.get(cacheKey);

      setOverview((prev) => {
        if (!prev) return prev;
        if (cached) {
          return {
            ...prev,
            selected_chain_key: nextKey,
            active_chain: cached.chain,
            catalog: cached.catalog,
          };
        }
        const summary = Array.isArray(prev.chains)
          ? prev.chains.find((c) => String(c.key || "") === nextKey) ?? null
          : null;
        if (!summary) {
          return { ...prev, selected_chain_key: nextKey };
        }
        return {
          ...prev,
          selected_chain_key: nextKey,
          active_chain: summary,
          catalog: Array.isArray(summary.components)
            ? (summary.components as Array<Record<string, unknown>>)
            : prev.catalog,
        };
      });

      if (cached && Array.isArray(cached.chain.dates) && cached.chain.dates.length > 0) {
        return;
      }

      const seq = ++chainReqSeqRef.current;
      const qs = new URLSearchParams({
        region_id: String(regionId),
        days: String(days),
      });
      void apiGet<{
        ok?: boolean;
        chain?: Record<string, unknown>;
        catalog?: Array<Record<string, unknown>>;
      }>(`/api/pulse/chain/${encodeURIComponent(nextKey)}?${qs.toString()}`)
        .then((res) => {
          const chainData = res?.chain;
          if (!chainData) return;
          const catData = Array.isArray(res.catalog) ? res.catalog : [];
          chainCacheRef.current.set(cacheKey, { chain: chainData, catalog: catData });
          if (chainReqSeqRef.current !== seq || chainKeyRef.current !== nextKey) return;
          setOverview((prev) => {
            if (!prev) return prev;
            return {
              ...prev,
              selected_chain_key: nextKey,
              active_chain: chainData,
              catalog: catData,
            };
          });
        })
        .catch(() => {
          // 轻量接口失败时保留已即时切换的本地摘要，不清空大盘
        });
    },
    [regionId, days],
  );

  useEffect(() => {
    if (activeTab === "chains") {
      void loadOverview();
    }
  }, [activeTab, regionId, days, refreshTick, sseVersion, loadOverview]);

  const handleSearchCatalog = useCallback((q: string) => {
    setCatalogQuery(q);
  }, []);

  const handleOpenDetail = useCallback((typeId: number, name: string, targetRegionId?: number) => {
    setDrawerRegionId(targetRegionId && targetRegionId > 0 ? targetRegionId : null);
    setDrawerTypeId(typeId);
    setDrawerName(name);
    setDrawerOpen(true);
  }, []);

  const handleAskAi = useCallback(
    (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => {
      if (pills && pills.length > 0) {
        for (const p of pills) {
          addAiContextPill(p);
        }
      }
      askAi(prompt);
    },
    [addAiContextPill, askAi],
  );

  return (
    <div
      style={{
        display: "flex",
        flexDirection: "column",
        height: "100%",
        width: "100%",
        overflow: "hidden",
        background: "var(--page-bg)",
        color: "var(--text-primary)",
      }}
    >
      {/* 通栏等宽主切换 */}
      <RhineTabs
        variant="page"
        value={activeTab}
        onChange={setActiveTab}
        items={MONITOR_TABS.map((tab) => ({
          key: tab.key,
          label: t(tab.labelKey),
        }))}
      />

      {activeTab !== "watchlist" && (
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            padding: "6px 14px",
            borderBottom: "1px solid var(--border)",
            background: "var(--bg-surface)",
            gap: 8,
            flexShrink: 0,
            flexWrap: "wrap",
          }}
        >
          <span className="text-[11px] text-[var(--text-secondary)] tabular-nums">
            {t(HUB_OPTIONS.find((h) => h.value === regionId)?.labelKey ?? "monitor.page.hubJita")}
            {activeTab === "chains" ? ` · ${t(`monitor.common.last${days}Days`)}` : ""}
          </span>
          <div className="flex items-center gap-2 flex-wrap">
          <RhineSelect
            value={String(regionId)}
            onChange={(val) => setRegionId(Number(val) || 10000002)}
            options={HUB_OPTIONS.map((h) => ({
              value: String(h.value),
              label: t(h.labelKey),
            }))}
            className="min-w-[185px]"
          />
          {activeTab === "chains" && (
            <RhineSelect
              value={String(days)}
              onChange={(val) => setDays(Number(val) || 90)}
              options={[
                { value: "30", label: t("monitor.common.last30Days") },
                { value: "90", label: t("monitor.common.last90Days") },
                { value: "180", label: t("monitor.common.last180Days") },
                { value: "365", label: t("monitor.common.last365Days") },
              ]}
              className="w-[120px]"
            />
          )}
          <RhineButton
            size="compact"
            onClick={() => setRefreshTick((n) => n + 1)}
            disabled={overviewLoading}
          >
            {t("monitor.common.refresh")}
          </RhineButton>
          </div>
        </div>
      )}

      {/* 主体内容（Keep-Alive：切回已访问子页签瞬切无重挂载） */}
      <div style={{ flex: 1, minHeight: 0, overflow: activeTab === "watchlist" ? "hidden" : "auto" }}>
        {mountedTabs.has("watchlist") && (
          <div className={activeTab === "watchlist" ? "w-full h-full min-h-0" : "hidden"}>
            <WatchlistPane
              active={activeTab === "watchlist"}
              onOpenItemDetail={handleOpenDetail}
              onAskAi={handleAskAi}
              sseVersion={sseVersion}
            />
          </div>
        )}
        {mountedTabs.has("chains") && (
          <div
            className={activeTab === "chains" ? "" : "hidden"}
            style={{ display: activeTab === "chains" ? "flex" : "none", flexDirection: "column", gap: 12, padding: 12, minHeight: "100%" }}
          >
            {guideVisible ? (
              <div
                style={{
                  padding: "8px 12px",
                  borderRadius: 2,
                  border: "1px solid var(--border)",
                  background: "var(--bg-surface-light)",
                  display: "flex",
                  flexDirection: "column",
                  gap: 4,
                }}
              >
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
                  <span style={{ fontWeight: 700, fontSize: "var(--fs-base)", color: "var(--text-bright)" }}>
                    {t("monitor.page.howToUse")}
                  </span>
                  <RhineButton size="compact" onClick={dismissGuide}>
                    {t("monitor.page.gotIt")}
                  </RhineButton>
                </div>
                <div style={{ fontSize: "var(--fs-sm)", color: "var(--text-secondary)", lineHeight: 1.4 }}>
                  {t("monitor.page.guideBody")}
                </div>
              </div>
            ) : (
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
                <div
                  style={{
                    flex: 1,
                    minWidth: 260,
                    display: "flex",
                    alignItems: "center",
                    gap: 8,
                    padding: "5px 10px",
                    borderRadius: 2,
                    border: "1px solid var(--border)",
                    background: "var(--bg-surface)",
                    fontSize: "var(--fs-sm)",
                  }}
                >
                  <span
                    style={{
                      color: radarState.count > 0 ? "var(--accent-yellow)" : "var(--accent-green)",
                      fontWeight: 600,
                    }}
                  >
                    {radarState.count > 0
                      ? t("monitor.page.moversRadarCount", { count: radarState.count })
                      : t("monitor.page.moversRadarCalm")}
                  </span>
                  <span
                    style={{ color: "var(--text-secondary)", flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}
                    title={radarState.summary || t("monitor.page.radarHint")}
                  >
                    {radarState.summary || t("monitor.page.radarHint")}
                  </span>
                  <RhineButton
                    size="compact"
                    variant="soft"
                    onClick={() =>
                      handleAskAi(
                        t("monitor.page.aiMarketPrompt", { regionId }),
                        [{ id: `region:${regionId}`, label: t("monitor.page.regionPill", { regionId }), type: "region" }]
                      )
                    }
                  >
                    {t("monitor.page.aiMarketButton")}
                  </RhineButton>
                  <RhineButton
                    size="compact"
                    variant="ghost"
                    onClick={() =>
                      handleAskAi(
                        t("monitor.page.aiHangarPrompt", { regionId }),
                        [{ id: `region:${regionId}`, label: t("monitor.page.regionPill", { regionId }), type: "region" }]
                      )
                    }
                  >
                    {t("monitor.page.aiHangarButton")}
                  </RhineButton>
                </div>
                <RhineButton size="compact" variant="ghost" onClick={reopenGuide}>
                  {t("monitor.page.howToUse")}
                </RhineButton>
              </div>
            )}
            <PulseIndexCards
              cards={overview?.chains ?? []}
              selectedKey={chainKey}
              onSelect={handleSelectChain}
              onAskAi={handleAskAi}
            />
            <PulseChartPanel
              regionId={regionId}
              days={days}
              overview={overview}
              onSelectItem={(tid, name) => handleOpenDetail(tid, name)}
              onSelectChain={handleSelectChain}
              onSearchCatalog={handleSearchCatalog}
              onAskAi={handleAskAi}
            />
            <PulseMoverTables
              regionId={regionId}
              refreshToken={refreshTick + sseVersion}
              isActive={activeTab === "chains"}
              onSelectItem={(tid, name) => handleOpenDetail(tid, name)}
            />
          </div>
        )}
        {mountedTabs.has("plex") && (
          <div className={activeTab === "plex" ? "" : "hidden"} style={{ padding: 12 }}>
            <PlexSpPane
              regionId={regionId}
              refreshToken={refreshTick + sseVersion}
              isActive={activeTab === "plex"}
              onAskAi={handleAskAi}
            />
          </div>
        )}
        {mountedTabs.has("lp") && (
          <div className={activeTab === "lp" ? "" : "hidden"} style={{ padding: 12 }}>
            <LpStorePane
              regionId={regionId}
              refreshToken={refreshTick + sseVersion}
              isActive={activeTab === "lp"}
              onSelectItem={(tid, name) => handleOpenDetail(tid, name)}
              onAskAi={handleAskAi}
            />
          </div>
        )}
        {mountedTabs.has("macro") && (
          <div
            className={activeTab === "macro" ? "" : "hidden"}
            style={{ display: activeTab === "macro" ? "flex" : "none", flexDirection: "column", gap: 10, padding: 12 }}
          >
            <MacroMatrixPane
              regionId={regionId}
              refreshToken={refreshTick + sseVersion}
              isActive={activeTab === "macro"}
              onSelectItem={(tid, name) => handleOpenDetail(tid, name)}
              onJumpToChain={(ck) => {
                if (ck === "plex_sp") {
                  setActiveTab("plex");
                  return;
                }
                setActiveTab("chains");
                handleSelectChain(ck);
              }}
            />
          </div>
        )}
      </div>

      {/* 全局详情抽屉 */}
      <PulseDetailDrawer
        open={drawerOpen}
        typeId={drawerTypeId}
        name={drawerName}
        regionId={drawerRegionId ?? regionId}
        initialDays={days}
        onClose={() => setDrawerOpen(false)}
        onSelectItem={(tid, name) => handleOpenDetail(tid, name, drawerRegionId ?? undefined)}
        onAskAi={handleAskAi}
      />
    </div>
  );
};
