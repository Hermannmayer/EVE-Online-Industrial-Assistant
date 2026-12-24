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

type MainTab = "watchlist" | "pulse";
type PulseSubTab = "overview" | "plex" | "lp" | "macro" | "mer" | "ai";

const HUB_OPTIONS = [
  { value: 10000002, label: "Jita · 吉他 (The Forge)" },
  { value: 10000043, label: "Amarr · 艾玛 (Domain)" },
  { value: 10000032, label: "Dodixie · 杜迪克西 (Sinq Laison)" },
  { value: 10000030, label: "Rens · 伦斯 (Heimatar)" },
  { value: 10000028, label: "Hek · 赫克" },
];

const PULSE_TABS: Array<{ key: PulseSubTab; label: string }> = [
  { key: "overview", label: "产业链总览与异动" },
  { key: "plex", label: "PLEX / SP 农场" },
  { key: "lp", label: "LP 商店兑换率" },
  { key: "macro", label: "宏观矩阵" },
  { key: "mer", label: "经典 MER 指标" },
  { key: "ai", label: "AI 投资简报" },
];

export const MarketMonitorPage: React.FC = () => {
  const askAi = useShellStore((s) => s.askAi);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);
  const eventVersion = useShellStore((s) => s.eventVersion);

  const [mainTab, setMainTab] = useState<MainTab>("pulse");
  const [pulseTab, setPulseTab] = useState<PulseSubTab>("overview");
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
    if (mainTab === "pulse" && pulseTab === "overview") {
      void loadOverview();
    }
  }, [mainTab, pulseTab, regionId, days, refreshTick, sseVersion, loadOverview]);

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
        background: "var(--bg-page)",
        color: "var(--text-primary)",
      }}
    >
      {/* 顶栏主切换 */}
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "8px 14px",
          borderBottom: "1px solid var(--border-subtle)",
          background: "var(--bg-surface)",
          gap: 12,
          flexShrink: 0,
          flexWrap: "wrap",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 4 }}>
            <RhineButton
              size="compact"
              variant={mainTab === "pulse" ? "primary" : "ghost"}
              onClick={() => setMainTab("pulse")}
            >
              市场脉搏
            </RhineButton>
            <RhineButton
              size="compact"
              variant={mainTab === "watchlist" ? "primary" : "ghost"}
              onClick={() => setMainTab("watchlist")}
            >
              关注列表
            </RhineButton>
          </div>
          {mainTab === "pulse" && (
            <div
              style={{
                display: "flex",
                alignItems: "center",
                gap: 4,
                paddingLeft: 10,
                borderLeft: "1px solid var(--border-subtle)",
                flexWrap: "wrap",
              }}
            >
              {PULSE_TABS.map((t) => (
                <RhineButton
                  key={t.key}
                  size="compact"
                  variant={pulseTab === t.key ? "primary" : "ghost"}
                  onClick={() => setPulseTab(t.key)}
                >
                  {t.label}
                </RhineButton>
              ))}
            </div>
          )}
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          {mainTab === "pulse" && (
            <>
              <select
                value={regionId}
                onChange={(e) => setRegionId(Number(e.target.value) || 10000002)}
                style={{
                  height: 28,
                  minWidth: 185,
                  padding: "0 8px",
                  borderRadius: 4,
                  border: "1px solid var(--border-default)",
                  background: "var(--bg-input)",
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
              {pulseTab === "overview" && (
                <select
                  value={days}
                  onChange={(e) => setDays(Number(e.target.value) || 90)}
                  style={{
                    height: 28,
                    padding: "0 8px",
                    borderRadius: 4,
                    border: "1px solid var(--border-default)",
                    background: "var(--bg-input)",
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
      <div style={{ flex: 1, minHeight: 0, overflow: mainTab === "watchlist" ? "hidden" : "auto" }}>
        {mainTab === "watchlist" ? (
          <WatchlistPane
            onOpenItemDetail={handleOpenDetail}
            onAskAi={handleAskAi}
            sseVersion={sseVersion}
          />
        ) : pulseTab === "overview" ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 12, padding: 12 }}>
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
        ) : pulseTab === "plex" ? (
          <div style={{ padding: 12 }}>
            <PlexSpPane
              regionId={regionId}
              refreshToken={refreshTick + sseVersion}
              onAskAi={handleAskAi}
            />
          </div>
        ) : pulseTab === "lp" ? (
          <div style={{ padding: 12 }}>
            <LpStorePane
              regionId={regionId}
              refreshToken={refreshTick + sseVersion}
              onSelectItem={(tid, name) => handleOpenDetail(tid, name)}
              onAskAi={handleAskAi}
            />
          </div>
        ) : pulseTab === "macro" ? (
          <div style={{ padding: 12 }}>
            <MacroMatrixPane
              regionId={regionId}
              refreshToken={refreshTick + sseVersion}
              onSelectItem={(tid, name) => handleOpenDetail(tid, name)}
            />
          </div>
        ) : pulseTab === "mer" ? (
          <div style={{ padding: 12 }}>
            <LegacyMerPane
              regionId={regionId}
              refreshToken={refreshTick + sseVersion}
              onSelectItem={(tid, name) => handleOpenDetail(tid, name)}
            />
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
