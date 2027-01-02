/** 独立首屏「经营总览与财务损益中心」：常驻控制台 + 5 张固定 KPI + 3 个懒加载二级 Tab。 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiFetch, apiGet, apiSend } from "../../lib/api";
import type { paths } from "../../lib/api-types.generated";
import { HelpPopover } from "../../components/ui/HelpPopover";
import { RhineBadge, RhineButton, RhineSelect, RhineTabs } from "../../components/ui/RhineControls";
import { OnboardingChecklistCard } from "../../components/onboarding/OnboardingChecklistCard";
import { OrderChangeDialog } from "../../components/dialogs/QueryDialogs";
import { EsiReconcileWizardDialog } from "../../components/dialogs/config/EsiReconcileWizardDialog";
import { useShellStore } from "../../stores/useShellStore";
import { useQueryPage } from "../query/hooks/useQueryPage";
import { FinancialItemsTab } from "./components/FinancialItemsTab";
import { FinancialOverviewTab } from "./components/FinancialOverviewTab";
import { ManualLedgerEntryDialog } from "./components/ManualLedgerEntryDialog";
import type { FinancialOverviewResp } from "./types";

function fmtCompact(val: number): string {
  const abs = Math.abs(val);
  if (abs >= 1_000_000_000) return `${(val / 1_000_000_000).toFixed(2)}B`;
  if (abs >= 1_000_000) return `${(val / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) return `${(val / 1_000).toFixed(0)}K`;
  return val.toFixed(0);
}

type DashTab = "overview" | "items";

export const FinancialDashboardPage: React.FC<{ active?: boolean }> = ({ active = true }) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const setNav = useShellStore((s) => s.setNav);
  const openDialog = useShellStore((s) => s.openDialog);
  const query = useQueryPage(active);

  const [tab, setTab] = useState<DashTab>("overview");
  const [mountedTabs, setMountedTabs] = useState<Set<DashTab>>(() => new Set(["overview"]));
  const [chartModeOverride, setChartModeOverride] = useState<"pnl" | "asset" | null>(null);
  const [manualOpen, setManualOpen] = useState(false);
  const [reconcileOpen, setReconcileOpen] = useState(false);
  const [syncingAll, setSyncingAll] = useState(false);
  const expenseSectionRef = useRef<HTMLDivElement | null>(null);
  const opsSectionRef = useRef<HTMLDivElement | null>(null);
  const [owner, setOwner] = useState("all");
  const [rangeKey, setRangeKey] = useState<"7d" | "30d" | "90d" | "all">("30d");
  const [excludeInternal, setExcludeInternal] = useState(true);
  const [overview, setOverview] = useState<FinancialOverviewResp | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [refreshToken, setRefreshToken] = useState(0);
  const [corpWarnings, setCorpWarnings] = useState<string[]>([]);
  const [missingCorpScope, setMissingCorpScope] = useState(false);
  const [bridgeBannerDismissed, setBridgeBannerDismissed] = useState(false);
  const overviewReqRef = useRef(0);

  useEffect(() => {
    return () => {
      overviewReqRef.current += 1;
    };
  }, []);

  const loadOverview = useCallback(async () => {
    const reqId = ++overviewReqRef.current;
    try {
      const qs = new URLSearchParams({
        owner,
        range_key: rangeKey,
        exclude_internal: String(excludeInternal),
      });
      const res = await apiGet<FinancialOverviewResp>(`/api/financial/overview?${qs.toString()}`);
      if (reqId !== overviewReqRef.current) return;
      setOverview(res);
    } catch (err) {
      if (reqId !== overviewReqRef.current) return;
      pushToast(t("dashboard.loadFailed"), String(err), "error");
    }
  }, [owner, rangeKey, excludeInternal, pushToast, t]);

  useEffect(() => {
    if (!active) return;
    void loadOverview();
  }, [active, loadOverview, refreshToken]);

  const switchTab = (next: DashTab) => {
    setTab(next);
    setMountedTabs((prev) => {
      if (prev.has(next)) return prev;
      const copy = new Set(prev);
      copy.add(next);
      return copy;
    });
  };

  const handleSyncLedger = async () => {
    if (syncing) return;
    setSyncing(true);
    try {
      const res = await apiSend<{
        ok: boolean;
        transactions_added?: number;
        journals_added?: number;
        corp_warnings?: string[];
        missing_corp_wallet_scope?: boolean;
      }>("POST", "/api/financial/sync");
      setCorpWarnings(Array.isArray(res.corp_warnings) ? res.corp_warnings : []);
      setMissingCorpScope(Boolean(res.missing_corp_wallet_scope));
      pushToast(
        t("dashboard.syncDoneTitle"),
        t("dashboard.syncDoneBody", {
          tx: res.transactions_added ?? 0,
          j: res.journals_added ?? 0,
        }),
        res.ok ? "success" : "warning"
      );
      setRefreshToken((v) => v + 1);
      query.handleRefreshDashboard();
    } catch (err) {
      pushToast(t("dashboard.syncFailedTitle"), String(err), "error");
    } finally {
      setSyncing(false);
    }
  };

  const handleSyncAllEsi = async () => {
    if (syncingAll) return;
    setSyncingAll(true);
    try {
      const res = await apiSend<{ ok?: boolean; status?: string; summary?: string }>(
        "POST",
        "/api/system/esi/sync-all",
        { force: false }
      );
      pushToast(
        t("dashboard.syncAllEsiDoneTitle"),
        res.summary || t("dashboard.syncAllEsiDoneBody"),
        res.status === "partial" ? "warning" : res.ok === false ? "error" : "success"
      );
      setRefreshToken((v) => v + 1);
      query.handleRefreshDashboard();
    } catch (err) {
      pushToast(t("dashboard.syncFailedTitle"), String(err), "error");
    } finally {
      setSyncingAll(false);
    }
  };

  const handleToggleFuelExpense = async (checked: boolean) => {
    try {
      await apiSend("PATCH", "/api/financial/settings", { fuel_blocks_as_expense: checked });
      setRefreshToken((v) => v + 1);
    } catch (err) {
      pushToast(t("dashboard.settingsFailed"), String(err), "error");
    }
  };

  const handleGrantCorpWalletScope = async () => {
    try {
      const status = await apiGet<{
        accounts?: Array<{ character_name: string; granted_scopes?: string[] }>;
      }>("/api/system/esi/status");
      const target = status.accounts?.[0];
      if (!target) {
        pushToast(t("dashboard.grantCorpScopeTitle"), t("dashboard.noAuthorizedChar"), "warning");
        return;
      }
      const scopes = Array.from(
        new Set([...(target.granted_scopes || []), "esi-wallet.read_corporation_wallets.v1"])
      );
      await apiSend("POST", "/api/system/esi/authorize/start", {
        character_name: target.character_name,
        scopes,
        import_skills: false,
      });
      pushToast(
        t("dashboard.grantCorpScopeTitle"),
        t("dashboard.grantCorpScopeStarted", { name: target.character_name }),
        "info"
      );
    } catch (err) {
      pushToast(t("dashboard.grantCorpScopeTitle"), String(err), "error");
    }
  };

  const handleExportCsv = async () => {
    const qs = new URLSearchParams({
      owner,
      range_key: rangeKey,
      exclude_internal: String(excludeInternal),
    });
    const exportPath: keyof paths = "/api/financial/export.csv";
    try {
      const resp = await apiFetch(`${exportPath}?${qs.toString()}`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `financial-${owner}-${rangeKey}.csv`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      pushToast(t("dashboard.exportCsvFailed"), String(err), "error");
    }
  };

  const kpi = overview?.kpi;
  const esiConfigured = overview?.esi_configured !== false;
  const hasLedgerData = Boolean(
    (overview?.daily_series?.length ?? 0) > 0 || overview?.settings?.last_synced_at
  );
  const totalAssetRow = query.dashboard?.asset_summary?.find((r) => r.key === "total");
  const walletRow = query.dashboard?.asset_summary?.find((r) => r.key === "wallet");
  const ordersRow = query.dashboard?.asset_summary?.find((r) => r.key === "orders");
  const openOrdersCount =
    query.dashboard?.open_order_summary?.total_count ??
    ((query.dashboard?.buy_orders?.length ?? 0) + (query.dashboard?.sell_orders?.length ?? 0));
  const notFirstCount = [
    ...(query.dashboard?.buy_orders ?? []),
    ...(query.dashboard?.sell_orders ?? []),
  ].filter((o) => o.is_not_first).length;
  const exp = overview?.expense_breakdown;
  const cashMinusProfit = (kpi?.operating_cashflow ?? 0) - (kpi?.net_profit ?? 0);

  const focusExpenseSection = () => {
    switchTab("overview");
    window.setTimeout(() => expenseSectionRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }), 40);
  };
  const focusOpsSection = () => {
    switchTab("overview");
    window.setTimeout(() => opsSectionRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }), 40);
  };
  const ownerOptions = [
    { value: "all", label: t("dashboard.ownerAll") },
    ...(overview?.owners ?? []).map((o) => ({ value: o.key, label: o.label })),
  ];

  return (
    <div className="flex flex-col w-full h-full min-h-0 p-2.5 gap-2 bg-[var(--page-bg)] text-[var(--text-primary)]">
      <OnboardingChecklistCard />

      <div className="flex items-center justify-between gap-2 flex-wrap shrink-0 px-2 py-1.5 rounded-[var(--radius-panel)] border border-[var(--border)] bg-[var(--bg-surface)]">
        <div className="flex items-center gap-2 flex-wrap">
          <RhineSelect size="compact" value={owner} onChange={setOwner} options={ownerOptions} className="min-w-[170px]" />
          <div className="flex items-center gap-1">
            {(["7d", "30d", "90d", "all"] as const).map((rk) => (
              <RhineButton
                key={rk}
                size="compact"
                variant={rangeKey === rk ? "primary" : "ghost"}
                onClick={() => setRangeKey(rk)}
              >
                {t(`dashboard.range.${rk}`)}
              </RhineButton>
            ))}
          </div>
          <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)] cursor-pointer select-none">
            <input
              type="checkbox"
              checked={excludeInternal}
              onChange={(e) => setExcludeInternal(e.target.checked)}
              className="accent-[var(--primary)]"
            />
            <span>{t("dashboard.excludeInternal")}</span>
          </label>
          <HelpPopover label={t("dashboard.help.internalTitle")}>
            {t("dashboard.help.internalBody")}
          </HelpPopover>
          <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)] cursor-pointer select-none">
            <input
              type="checkbox"
              checked={Boolean(overview?.settings.fuel_blocks_as_expense)}
              onChange={(e) => void handleToggleFuelExpense(e.target.checked)}
              className="accent-[var(--primary)]"
            />
            <span>{t("dashboard.fuelAsExpense")}</span>
          </label>
        </div>

        <div className="flex items-center gap-1.5 flex-wrap">
          {overview?.settings.last_synced_at && (
            <span className="text-[10px] text-[var(--text-secondary)] tabular-nums">
              {t("dashboard.lastSync", { time: overview.settings.last_synced_at })}
            </span>
          )}
          <RhineButton size="compact" onClick={() => setReconcileOpen(true)}>
            {t("dashboard.reconcileBtn")}
          </RhineButton>
          <RhineButton size="compact" onClick={() => setManualOpen(true)}>
            {t("dashboard.manual.openBtn")}
          </RhineButton>
          <RhineButton
            size="compact"
            disabled={syncingAll || !esiConfigured}
            onClick={() => void handleSyncAllEsi()}
          >
            {syncingAll ? t("dashboard.syncing") : t("dashboard.syncAllEsi")}
          </RhineButton>
          <RhineButton
            size="compact"
            variant={esiConfigured ? "primary" : "default"}
            disabled={syncing || !esiConfigured}
            onClick={() => void handleSyncLedger()}
          >
            {syncing ? t("dashboard.syncing") : t("dashboard.syncLedger")}
          </RhineButton>
          <RhineButton size="compact" onClick={() => void handleExportCsv()}>
            {t("dashboard.exportCsv")}
          </RhineButton>
        </div>
      </div>

      {!esiConfigured && (
        <div
          data-testid="esi-offline-banner"
          className="flex items-center justify-between gap-2 flex-wrap px-3 py-1.5 rounded-[var(--radius-panel)] border border-[var(--accent-yellow)]/50 bg-[var(--accent-yellow)]/10 text-[11px] shrink-0"
        >
          <div className="flex items-center gap-2 min-w-0">
            <RhineBadge tone="yellow">{t("dashboard.offline.badge")}</RhineBadge>
            <span className="text-[var(--text-primary)] truncate">{t("dashboard.offline.body")}</span>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            <RhineButton size="compact" variant="primary" onClick={() => openDialog("char-settings")}>
              {t("dashboard.offline.connectEsi")}
            </RhineButton>
            <RhineButton size="compact" onClick={() => setManualOpen(true)}>
              {t("dashboard.manual.openBtn")}
            </RhineButton>
            <RhineButton size="compact" onClick={() => void query.handlePasteWalletJournal()}>
              {t("query.openOrders.clipboardWallet")}
            </RhineButton>
          </div>
        </div>
      )}

      {esiConfigured && !hasLedgerData && !bridgeBannerDismissed && (
        <div className="flex items-center justify-between gap-2 px-3 py-1.5 rounded-[var(--radius-panel)] border border-[var(--accent-cyan)]/45 bg-[var(--accent-cyan)]/10 text-[11px] shrink-0">
          <div className="flex items-center gap-2 min-w-0">
            <RhineBadge tone="cyan">{t("dashboard.bridge.badge")}</RhineBadge>
            <span className="text-[var(--text-primary)] truncate">{t("dashboard.bridge.body")}</span>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            <RhineButton
              size="compact"
              variant="primary"
              disabled={syncing}
              onClick={() => void handleSyncLedger()}
            >
              {syncing ? t("dashboard.syncing") : t("dashboard.bridge.syncNow")}
            </RhineButton>
            <RhineButton
              size="compact"
              variant="ghost"
              onClick={() => setBridgeBannerDismissed(true)}
            >
              {t("dashboard.bridge.dismiss")}
            </RhineButton>
          </div>
        </div>
      )}

      {(missingCorpScope || corpWarnings.length > 0) && (
        <div className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-[2px] border border-[var(--accent-yellow)]/50 bg-[var(--accent-yellow)]/10 text-[11px] text-[var(--accent-yellow)] shrink-0">
          <span className="truncate">{corpWarnings[0] || t("dashboard.missingCorpScopeHint")}</span>
          {missingCorpScope && (
            <RhineButton size="compact" variant="primary" onClick={() => void handleGrantCorpWalletScope()}>
              {t("dashboard.grantCorpScopeBtn")}
            </RhineButton>
          )}
        </div>
      )}

      <div className="@container shrink-0">
      <div className="grid grid-cols-2 @min-[680px]:grid-cols-3 @min-[960px]:grid-cols-5 gap-2">
        <button
          type="button"
          onClick={() => {
            switchTab("overview");
            setChartModeOverride("asset");
          }}
          className="text-left px-3 py-2 rounded-[var(--radius-panel)] border border-[var(--border)] bg-[var(--bg-surface)] hover:border-[var(--primary)] transition-colors cursor-pointer"
        >
          <div className="text-[10px] text-[var(--text-secondary)]">{t("dashboard.kpi.netWorth")}</div>
          <div className="text-[15px] font-semibold tabular-nums mt-0.5">
            {totalAssetRow?.latest != null ? `${fmtCompact(totalAssetRow.latest)} ISK` : "—"}
          </div>
          <div className="text-[10px] text-[var(--text-secondary)] truncate tabular-nums">
            {totalAssetRow?.delta_text || "—"}
          </div>
          <div className="text-[9.5px] text-[var(--text-secondary)]/80 truncate tabular-nums mt-0.5">
            {t("dashboard.kpi.netWorthBreakdown", {
              wallet: fmtCompact(walletRow?.latest ?? query.dashboard?.wallet_balance ?? 0),
              orders: fmtCompact(ordersRow?.latest ?? query.dashboard?.open_order_summary?.total_value ?? 0),
            })}
          </div>
        </button>

        <div
          role="button"
          tabIndex={0}
          onClick={() => switchTab("items")}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              switchTab("items");
            }
          }}
          className="text-left px-3 py-2 rounded-[var(--radius-panel)] border border-[var(--border)] bg-[var(--bg-surface)] hover:border-[var(--primary)] transition-colors cursor-pointer"
        >
          <div className="flex items-center justify-between text-[10px] text-[var(--text-secondary)]">
            <span>{t("dashboard.kpi.netProfit")}</span>
            <HelpPopover label={t("dashboard.help.pnlTitle")}>{t("dashboard.help.pnlBody")}</HelpPopover>
          </div>
          <div
            className={`text-[15px] font-semibold tabular-nums mt-0.5 ${
              !hasLedgerData
                ? "text-[var(--text-secondary)]"
                : (kpi?.net_profit ?? 0) >= 0
                ? "text-[var(--accent-green)]"
                : "text-[var(--accent-red)]"
            }`}
          >
            {hasLedgerData ? `${fmtCompact(kpi?.net_profit ?? 0)} ISK` : "—"}
          </div>
          <div className="text-[10px] text-[var(--text-secondary)] tabular-nums truncate">
            {hasLedgerData ? (
              <>
                ROI {(kpi?.roi_pct ?? 0).toFixed(1)}%
                {(kpi?.unmatched_sales_isk ?? 0) > 0 && ` · ${t("dashboard.kpi.unmatchedBadge")}`}
              </>
            ) : (
              t("dashboard.kpi.syncRequired")
            )}
          </div>
          <div className="text-[9.5px] text-[var(--text-secondary)]/80 truncate tabular-nums mt-0.5">
            {hasLedgerData
              ? t("dashboard.kpi.profitBreakdown", {
                  rev: fmtCompact(kpi?.total_revenue ?? 0),
                  gross: fmtCompact(kpi?.gross_profit ?? 0),
                })
              : "—"}
          </div>
        </div>

        <button
          type="button"
          onClick={() => {
            switchTab("overview");
            setChartModeOverride("pnl");
          }}
          className="text-left px-3 py-2 rounded-[var(--radius-panel)] border border-[var(--border)] bg-[var(--bg-surface)] hover:border-[var(--primary)] transition-colors cursor-pointer"
        >
          <div className="text-[10px] text-[var(--text-secondary)]">{t("dashboard.kpi.cashflow")}</div>
          <div className={`text-[15px] font-semibold tabular-nums mt-0.5 ${hasLedgerData ? "" : "text-[var(--text-secondary)]"}`}>
            {hasLedgerData ? `${fmtCompact(kpi?.operating_cashflow ?? 0)} ISK` : "—"}
          </div>
          <div className="text-[10px] text-[var(--text-secondary)] truncate">
            {hasLedgerData ? t("dashboard.kpi.cashflowSub") : t("dashboard.kpi.syncRequired")}
          </div>
          <div className="text-[9.5px] text-[var(--text-secondary)]/80 truncate tabular-nums mt-0.5">
            {hasLedgerData
              ? t("dashboard.kpi.cashflowDelta", {
                  delta: `${cashMinusProfit >= 0 ? "+" : ""}${fmtCompact(cashMinusProfit)}`,
                })
              : "—"}
          </div>
        </button>

        <button
          type="button"
          onClick={focusExpenseSection}
          className="text-left px-3 py-2 rounded-[var(--radius-panel)] border border-[var(--border)] bg-[var(--bg-surface)] hover:border-[var(--primary)] transition-colors cursor-pointer"
        >
          <div className="text-[10px] text-[var(--text-secondary)]">{t("dashboard.kpi.feeRatio")}</div>
          <div className="flex items-center gap-1.5 mt-0.5">
            <span className="text-[15px] font-semibold tabular-nums">
              {(kpi?.tax_and_fee_ratio_pct ?? 0).toFixed(1)}%
            </span>
            {(kpi?.tax_and_fee_ratio_pct ?? 0) > 25 && (
              <RhineBadge tone="red">{t("dashboard.kpi.feeAlert")}</RhineBadge>
            )}
          </div>
          <div className="text-[10px] text-[var(--text-secondary)] tabular-nums truncate">
            {t("dashboard.kpi.brokerCount", { count: kpi?.broker_fee_count ?? 0 })}
          </div>
          <div className="text-[9.5px] text-[var(--text-secondary)]/80 truncate tabular-nums mt-0.5">
            {t("dashboard.kpi.feeBreakdown", {
              broker: fmtCompact(exp?.broker_fee ?? 0),
              tax: fmtCompact(exp?.sales_tax ?? 0),
              ind: fmtCompact(exp?.industry_tax ?? 0),
            })}
          </div>
        </button>

        <div
          role="button"
          tabIndex={0}
          onClick={focusOpsSection}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              focusOpsSection();
            }
          }}
          className="text-left px-3 py-2 rounded-[var(--radius-panel)] border border-[var(--border)] bg-[var(--bg-surface)] hover:border-[var(--primary)] transition-colors cursor-pointer"
        >
          <div className="flex items-center justify-between text-[10px] text-[var(--text-secondary)]">
            <span>{t("dashboard.kpi.ops")}</span>
            <HelpPopover label={t("dashboard.help.opsTitle")}>{t("dashboard.help.opsBody")}</HelpPopover>
          </div>
          <div className="flex items-center gap-1.5 mt-0.5">
            <span className="text-[15px] font-semibold tabular-nums">
              {t("dashboard.kpi.activeOrders", { count: openOrdersCount })}
            </span>
            {notFirstCount > 0 && (
              <RhineBadge tone="red">{t("dashboard.kpi.outbidCount", { count: notFirstCount })}</RhineBadge>
            )}
          </div>
          <div className="text-[10px] text-[var(--text-secondary)] truncate">
            {query.dashboard?.occupancy?.summary || t("dashboard.kpi.opsSub")}
          </div>
        </div>
      </div>
      </div>

      <div className="shrink-0">
        <RhineTabs
          variant="segmented"
          value={tab}
          onChange={switchTab}
          items={[
            { key: "overview", label: t("dashboard.tabs.overview") },
            { key: "items", label: t("dashboard.tabs.items") },
          ]}
        />
      </div>

      <div className="flex-1 min-h-0">
        {mountedTabs.has("overview") && (
          <div className={tab === "overview" ? "w-full h-full min-h-0" : "hidden"}>
            <FinancialOverviewTab
              overview={overview}
              dashboard={query.dashboard}
              assetRangeKey={query.rangeKey}
              hiddenSeries={query.hiddenSeries}
              assetChartOption={query.assetChartOption}
              onAssetRangeChange={query.handleRangeChange}
              onToggleSeries={query.handleToggleSeries}
              onOpenItemsTab={() => switchTab("items")}
              setNav={setNav}
              chartModeOverride={chartModeOverride}
              onChartModeOverrideChange={setChartModeOverride}
              expenseSectionRef={expenseSectionRef}
              opsSectionRef={opsSectionRef}
              openOrders={{
                dashboard: query.dashboard,
                esiSyncBusy: query.esiSyncBusy,
                orderStatusMsg: query.orderStatusMsg,
                walletInput: query.walletInput,
                onWalletInputChange: query.handleWalletInputChange,
                onWalletBlur: query.handleWalletBlur,
                onRecordWallet: query.handleRecordWallet,
                onToggleCorpWallet: query.handleToggleCorpWallet,
                onSyncEsi: query.handleSyncEsi,
                onReadOrders: query.handleOpenOrderChange,
                onPasteWalletJournal: query.handlePasteWalletJournal,
                onDiagnoseOrders: query.handleDiagnoseOrders,
                onSelectItem: (typeId) => {
                  try {
                    window.sessionStorage.setItem("eve_pending_query_type_id", String(typeId));
                  } catch {
                    // ignore storage quota or privacy mode errors
                  }
                  setNav("query");
                },
              }}
            />
          </div>
        )}
        {mountedTabs.has("items") && (
          <div className={tab === "items" ? "w-full h-full min-h-0" : "hidden"}>
            <FinancialItemsTab
              owner={owner}
              rangeKey={rangeKey}
              excludeInternal={excludeInternal}
              refreshToken={refreshToken}
              onMutated={() => setRefreshToken((v) => v + 1)}
            />
          </div>
        )}
      </div>

      <ManualLedgerEntryDialog
        open={manualOpen}
        onOpenChange={setManualOpen}
        onSaved={() => setRefreshToken((v) => v + 1)}
      />

      <EsiReconcileWizardDialog
        open={reconcileOpen}
        onOpenChange={setReconcileOpen}
        onReconciled={() => {
          setRefreshToken((v) => v + 1);
          query.handleRefreshDashboard();
        }}
      />

      <OrderChangeDialog
        open={query.orderChangeOpen}
        onOpenChange={query.setOrderChangeOpen}
        onApplied={query.handleOrderChangeApplied}
        onError={query.handleOrderChangeError}
      />
    </div>
  );
};
