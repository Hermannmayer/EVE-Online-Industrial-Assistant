/**
 * 市场监测页（MarketMonitorPage）：统一整合关注列表（WatchlistPane）与市场脉搏全部 9 个子面板。
 */
import React, { useCallback, useEffect, useRef, useState } from "react";
import { apiGet } from "../../lib/api";
import { useShellStore } from "../../stores/useShellStore";
import { RhineButton } from "../../components/ui/RhineControls";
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
  { value: 10000002, label: "Jita · 吉他 (The Forge)" },
  { value: 10000043, label: "Amarr · 艾玛 (Domain)" },
  { value: 10000032, label: "Dodixie · 多迪谢 (Sinq Laison)" },
  { value: 10000030, label: "Rens · 伦斯 (Heimatar)" },
  { value: 10000042, label: "Hek · 赫克" },
];

const MONITOR_TABS: Array<{ key: MonitorTab; label: string }> = [
  { key: "chains", label: "产业链大盘" },
  { key: "watchlist", label: "关注物品" },
  { key: "plex", label: "PLEX 与 SP" },
  { key: "lp", label: "LP 商店" },
  { key: "macro", label: "宏观风向" },
];

export const MarketMonitorPage: React.FC = () => {
  const askAi = useShellStore((s) => s.askAi);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);
  const eventVersion = useShellStore((s) => s.eventVersion);
  const aiAlertBadge = useShellStore((s) => s.aiAlertBadge);

  const [activeTab, setActiveTab] = useState<MonitorTab>("chains");
  const [alertSummary, setAlertSummary] = useState<{ count: number; summary: string }>({ count: 0, summary: "" });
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
  const [refreshTick, setRefreshTick] = useState<number>(0);
  const chainKeyRef = useRef<string>("");
  const chainReqSeqRef = useRef<number>(0);
  const chainCacheRef = useRef<
    Map<string, { chain: Record<string, unknown>; catalog: Array<Record<string, unknown>> }>
  >(new Map());

  useEffect(() => {
    chainKeyRef.current = chainKey;
  }, [chainKey]);

  const sseVersion =
    (eventVersion.watchlist_changed ?? 0) +
    (eventVersion.prices_updated ?? 0) +
    (eventVersion.plans_changed ?? 0);

  useEffect(() => {
    chainCacheRef.current.clear();
  }, [refreshTick, sseVersion]);

  useEffect(() => {
    let cancelled = false;
    void apiGet<{ count?: number; summary?: string }>(`/api/pulse/ai-brief/alerts?region_id=${regionId || 10000002}`)
      .then((res) => {
        if (!cancelled) {
          setAlertSummary({
            count: Number(res?.count ?? 0),
            summary: String(res?.summary ?? ""),
          });
        }
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [regionId, refreshTick, sseVersion]);

  const loadOverview = useCallback(
    async (opts?: { chain?: string; query?: string }) => {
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
        setOverview(data);
        const selKey = String(data.selected_chain_key || targetChain || "");
        if (selKey && data.active_chain && !opts?.query && !catalogQuery.trim()) {
          chainCacheRef.current.set(`${regionId}:${days}:${selKey}`, {
            chain: data.active_chain,
            catalog: Array.isArray(data.catalog) ? data.catalog : [],
          });
        }
        if (!chainKeyRef.current && data.selected_chain_key) {
          chainKeyRef.current = data.selected_chain_key;
          setChainKey(data.selected_chain_key);
        }
      } catch {
        setOverview(null);
      } finally {
        setOverviewLoading(false);
      }
    },
    [regionId, days, catalogQuery],
  );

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

  const handleSearchCatalog = useCallback(
    (q: string) => {
      setCatalogQuery(q);
      void loadOverview({ query: q });
    },
    [loadOverview],
  );

  const handleOpenDetail = useCallback((typeId: number, name: string, targetRegionId?: number) => {
    if (targetRegionId && targetRegionId > 0) {
      setRegionId(targetRegionId);
    }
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
      {/* 顶栏主切换（对齐 QML 扁平 6 一级 Tab） */}
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "8px 14px",
          borderBottom: "1px solid var(--border)",
          background: "var(--bg-surface)",
          gap: 12,
          flexShrink: 0,
          flexWrap: "wrap",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 4, flexWrap: "wrap" }}>
          {MONITOR_TABS.map((t) => (
            <RhineButton
              key={t.key}
              size="compact"
              variant={activeTab === t.key ? "primary" : "ghost"}
              onClick={() => setActiveTab(t.key)}
            >
              <span>{t.label}</span>
              {t.key === "chains" && aiAlertBadge > 0 && (
                <span
                  className="ml-1 inline-flex items-center justify-center min-w-[16px] h-[16px] px-1 rounded-full bg-[var(--accent-red)] text-white font-bold tabular-nums"
                  style={{ fontSize: "calc(10px * var(--font-scale, 1))", lineHeight: 1 }}
                >
                  {aiAlertBadge > 99 ? "99+" : aiAlertBadge}
                </span>
              )}
            </RhineButton>
          ))}
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          {activeTab !== "watchlist" && (
            <>
              <select
                value={regionId}
                onChange={(e) => setRegionId(Number(e.target.value) || 10000002)}
                style={{
                  height: 28,
                  minWidth: 185,
                  padding: "0 8px",
                  borderRadius: 2,
                  border: "1px solid var(--border)",
                  background: "var(--bg-surface-light)",
                  color: "var(--text-primary)",
                  fontSize: "var(--fs-sm)",
                }}
              >
                {HUB_OPTIONS.map((h) => (
                  <option key={h.value} value={h.value}>
                    {h.label}
                  </option>
                ))}
              </select>
              {activeTab === "chains" && (
                <select
                  value={days}
                  onChange={(e) => setDays(Number(e.target.value) || 90)}
                  style={{
                    height: 28,
                    padding: "0 8px",
                    borderRadius: 2,
                    border: "1px solid var(--border)",
                    background: "var(--bg-surface-light)",
                    color: "var(--text-primary)",
                    fontSize: "var(--fs-sm)",
                  }}
                >
                  <option value={30}>近 30 天</option>
                  <option value={90}>近 90 天</option>
                  <option value={180}>近 180 天</option>
                  <option value={365}>近 365 天</option>
                </select>
              )}
              <RhineButton
                size="compact"
                onClick={() => setRefreshTick((n) => n + 1)}
                disabled={overviewLoading}
              >
                刷新
              </RhineButton>
            </>
          )}
        </div>
      </div>

      {/* 主体内容 */}
      <div style={{ flex: 1, minHeight: 0, overflow: activeTab === "watchlist" ? "hidden" : "auto" }}>
        {activeTab === "watchlist" ? (
          <WatchlistPane
            onOpenItemDetail={handleOpenDetail}
            onAskAi={handleAskAi}
            sseVersion={sseVersion}
          />
        ) : activeTab === "chains" ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 12, padding: 12, minHeight: "100%" }}>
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
                    这一页怎么用
                  </span>
                  <RhineButton size="compact" onClick={dismissGuide}>
                    知道了
                  </RhineButton>
                </div>
                <div style={{ fontSize: "var(--fs-sm)", color: "var(--text-secondary)", lineHeight: 1.4 }}>
                  上方卡片展示各动态产业链近期的利润与成交额脉搏，点击切换板块；中间左侧支持查看板块走势与单品 K 线（Shift+拖拽框选可直接问 AI），右侧可筛选成品或上游原料；下方异动表右键支持「加入制造列表」与复制 Multibuy。行情与历史由顶部「数据同步中心」统一更新。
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
                    background: alertSummary.count > 0 ? "color-mix(in srgb, var(--accent-yellow) 10%, var(--bg-surface))" : "var(--bg-surface)",
                    fontSize: "var(--fs-sm)",
                  }}
                >
                  <span style={{ color: alertSummary.count > 0 ? "var(--accent-yellow)" : "var(--accent-green)", fontWeight: 600 }}>
                    {alertSummary.count > 0 ? `异动雷达 · ${alertSummary.count} 条` : "异动雷达 · 平稳"}
                  </span>
                  <span style={{ color: "var(--text-secondary)", flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {alertSummary.summary || "点击右侧按钮可携带当前星域上下文直接唤起 AI 助手深度诊断"}
                  </span>
                  <RhineButton
                    size="compact"
                    variant="primary"
                    onClick={() =>
                      handleAskAi(
                        `请分析当前星域（region_id=${regionId}）的大盘产业链毛利扩张机会、异动原料与风险提示，并给出可执行建议。`,
                        [{ id: `region:${regionId}`, label: `星域 #${regionId}`, type: "region" }]
                      )
                    }
                  >
                    AI 诊断大盘
                  </RhineButton>
                  <RhineButton
                    size="compact"
                    onClick={() =>
                      handleAskAi(
                        `请结合我的机库库存、活跃生产计划与当前星域（region_id=${regionId}）行情，诊断哪些物料需要补料或哪些成品建议优先出货。`,
                        [{ id: `region:${regionId}`, label: `星域 #${regionId}`, type: "region" }]
                      )
                    }
                  >
                    AI 诊断机库与产线
                  </RhineButton>
                </div>
                <RhineButton size="compact" variant="ghost" onClick={reopenGuide}>
                  这一页怎么用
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
              onSelectItem={(tid, name) => handleOpenDetail(tid, name)}
            />
          </div>
        ) : activeTab === "plex" ? (
          <div style={{ padding: 12 }}>
            <PlexSpPane
              regionId={regionId}
              refreshToken={refreshTick + sseVersion}
              onAskAi={handleAskAi}
            />
          </div>
        ) : activeTab === "lp" ? (
          <div style={{ padding: 12 }}>
            <LpStorePane
              regionId={regionId}
              refreshToken={refreshTick + sseVersion}
              onSelectItem={(tid, name) => handleOpenDetail(tid, name)}
              onAskAi={handleAskAi}
            />
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 10, padding: 12 }}>
            <MacroMatrixPane
              regionId={regionId}
              refreshToken={refreshTick + sseVersion}
              onSelectItem={(tid, name) => handleOpenDetail(tid, name)}
              onJumpToChain={(ck) => {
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
        regionId={regionId}
        onClose={() => setDrawerOpen(false)}
        onSelectItem={(tid, name) => handleOpenDetail(tid, name)}
        onAskAi={handleAskAi}
      />
    </div>
  );
};
