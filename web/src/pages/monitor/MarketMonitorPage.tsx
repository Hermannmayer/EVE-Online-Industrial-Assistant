/**
 * 市场监测页（MarketMonitorPage）：统一整合关注列表（WatchlistPane）与市场脉搏全部 9 个子面板。
 */
import React, { useCallback, useEffect, useState } from "react";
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
import { LegacyMerPane } from "./LegacyMerPane";
import { AiInvestmentPane } from "./AiInvestmentPane";

type MonitorTab = "chains" | "watchlist" | "plex" | "lp" | "macro" | "ai";
type MacroSubTab = "matrix" | "mer";

const HUB_OPTIONS = [
  { value: 10000002, label: "Jita · 吉他 (The Forge)" },
  { value: 10000043, label: "Amarr · 艾玛 (Domain)" },
  { value: 10000032, label: "Dodixie · 多迪谢 (Sinq Laison)" },
  { value: 10000030, label: "Rens · 伦斯 (Heimatar)" },
  { value: 10000028, label: "Hek · 赫克" },
];

const MONITOR_TABS: Array<{ key: MonitorTab; label: string }> = [
  { key: "chains", label: "产业链大盘" },
  { key: "watchlist", label: "关注物品" },
  { key: "plex", label: "PLEX 与 SP" },
  { key: "lp", label: "LP 商店" },
  { key: "macro", label: "宏观风向" },
  { key: "ai", label: "AI 投资建议" },
];

export const MarketMonitorPage: React.FC = () => {
  const askAi = useShellStore((s) => s.askAi);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);
  const eventVersion = useShellStore((s) => s.eventVersion);

  const [activeTab, setActiveTab] = useState<MonitorTab>("chains");
  const [macroSubTab, setMacroSubTab] = useState<MacroSubTab>("matrix");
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

  const sseVersion =
    (eventVersion.watchlist_changed ?? 0) +
    (eventVersion.prices_updated ?? 0) +
    (eventVersion.plans_changed ?? 0);

  const loadOverview = useCallback(
    async (opts?: { chain?: string; query?: string }) => {
      setOverviewLoading(true);
      try {
        const qs = new URLSearchParams({
          region_id: String(regionId),
          days: String(days),
          chain_key: opts?.chain ?? chainKey,
          catalog_query: opts?.query ?? catalogQuery,
        });
        const data = await apiGet<PulseOverviewData>(`/api/pulse/overview?${qs.toString()}`);
        setOverview(data);
        if (!chainKey && data.selected_chain_key) {
          setChainKey(data.selected_chain_key);
        }
      } catch {
        setOverview(null);
      } finally {
        setOverviewLoading(false);
      }
    },
    [regionId, days, chainKey, catalogQuery],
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
              {t.label}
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
          <div style={{ display: "flex", flexDirection: "column", gap: 12, padding: 12 }}>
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
                  上方卡片展示各动态产业链近期的利润与成交额脉搏，点击切换板块；中间左侧支持查看板块走势与单品 K 线（Shift+拖拽框选可直接问 AI），右侧可筛选成品或上游原料；下方异动表右键支持「加入制造列表」与复制 Multibuy。行情与历史由顶部「数据同步」统一更新。
                </div>
              </div>
            ) : (
              <div style={{ display: "flex", justifyContent: "flex-end" }}>
                <RhineButton size="compact" variant="ghost" onClick={reopenGuide}>
                  这一页怎么用
                </RhineButton>
              </div>
            )}
            <PulseIndexCards
              cards={overview?.index_cards ?? overview?.indices ?? []}
              selectedKey={chainKey}
              onSelect={(k) => {
                setChainKey(k);
                void loadOverview({ chain: k });
              }}
            />
            <PulseChartPanel
              regionId={regionId}
              days={days}
              overview={overview}
              onSelectItem={(tid, name) => handleOpenDetail(tid, name)}
              onSelectChain={(k) => {
                setChainKey(k);
                void loadOverview({ chain: k });
              }}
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
        ) : activeTab === "macro" ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 10, padding: 12 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
              <RhineButton
                size="compact"
                variant={macroSubTab === "matrix" ? "primary" : "ghost"}
                onClick={() => setMacroSubTab("matrix")}
              >
                宏观矩阵
              </RhineButton>
              <RhineButton
                size="compact"
                variant={macroSubTab === "mer" ? "primary" : "ghost"}
                onClick={() => setMacroSubTab("mer")}
              >
                经典 MER 指标
              </RhineButton>
            </div>
            {macroSubTab === "matrix" ? (
              <MacroMatrixPane
                regionId={regionId}
                refreshToken={refreshTick + sseVersion}
                onSelectItem={(tid, name) => handleOpenDetail(tid, name)}
              />
            ) : (
              <LegacyMerPane
                regionId={regionId}
                refreshToken={refreshTick + sseVersion}
                onSelectItem={(tid, name) => handleOpenDetail(tid, name)}
              />
            )}
          </div>
        ) : (
          <div style={{ padding: 12 }}>
            <AiInvestmentPane
              regionId={regionId}
              refreshToken={refreshTick + sseVersion}
              onSelectItem={(tid, name) => handleOpenDetail(tid, name)}
              onAskAi={handleAskAi}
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
