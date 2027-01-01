/** 管理查询页钱包输入、关注、军团钱包、ESI 同步、行情刷新与挂单 AI 诊断操作。 */

import type { Dispatch, SetStateAction } from "react";
import { useTranslation } from "react-i18next";
import { apiSend } from "../../../lib/api";
import { readFromClipboard } from "../../../lib/desktop";
import { useShellStore } from "../../../stores/useShellStore";
import { formatWalletDisplay } from "../format";
import type { DashboardRangeKey, DashboardResp, ItemDetailResp } from "../types";

interface UseQueryOrderActionsOptions {
  rangeKey: DashboardRangeKey;
  selectedId: number | null;
  region: string;
  detail: ItemDetailResp | null;
  dashboard: DashboardResp | null;
  isSyncBusy: boolean;
  esiSyncBusy: boolean;
  walletInput: string;
  setOrderStatusMsg: Dispatch<SetStateAction<string>>;
  setWalletInput: Dispatch<SetStateAction<string>>;
  setEsiSyncBusy: Dispatch<SetStateAction<boolean>>;
  loadDashboard: (rk?: string, force?: boolean) => Promise<void>;
}

export function useQueryOrderActions({
  rangeKey,
  selectedId,
  region,
  detail,
  dashboard,
  isSyncBusy,
  esiSyncBusy,
  walletInput,
  setOrderStatusMsg,
  setWalletInput,
  setEsiSyncBusy,
  loadDashboard,
}: UseQueryOrderActionsOptions) {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);
  const askAi = useShellStore((s) => s.askAi);

  const handleToggleCorpWallet = async (checked: boolean) => {
    try {
      await apiSend("POST", `/api/query/dashboard/corp-wallet?enabled=${checked ? "true" : "false"}`);
      setOrderStatusMsg(
        checked ? t("query.orderActions.corpWalletOn") : t("query.orderActions.corpWalletOff")
      );
      await loadDashboard(rangeKey, true);
    } catch (err) {
      pushToast(t("query.orderActions.corpWalletToggleFailed"), String(err), "error");
    }
  };

  const handleRecordWallet = async () => {
    if (!walletInput.trim()) return;
    try {
      const res = await apiSend<{ ok: boolean; error?: string; wallet_text?: string }>(
        "POST",
        "/api/query/orders/wallet-paste",
        { amount_text: walletInput.trim(), apply: true }
      );
      if (!res.ok) {
        pushToast(
          t("query.orderActions.recordFailed"),
          res.error || t("query.orderActions.invalidAmount"),
          "warning"
        );
        return;
      }
      setOrderStatusMsg(t("query.orderActions.walletRecordedStatus", { amount: res.wallet_text }));
      setWalletInput(formatWalletDisplay(res.wallet_text ?? walletInput));
      pushToast(t("query.orderActions.walletRecordedTitle"), `${res.wallet_text} ISK`, "success");
      await loadDashboard(rangeKey, true);
    } catch (err) {
      pushToast(t("query.orderActions.recordFailed"), String(err), "error");
    }
  };

  const handlePasteWalletJournal = async () => {
    const raw = await readFromClipboard();
    if (!raw.trim()) {
      pushToast(
        t("query.orderActions.clipboardEmptyTitle"),
        t("query.orderActions.clipboardEmptyMessage"),
        "warning"
      );
      return;
    }
    try {
      const res = await apiSend<{ ok: boolean; error?: string; wallet_text?: string; latest_time?: string }>(
        "POST",
        "/api/query/orders/wallet-paste",
        { raw_text: raw, apply: true }
      );
      if (!res.ok) {
        pushToast(
          t("query.orderActions.parseFailedTitle"),
          res.error || t("query.orderActions.parseFailedMessage"),
          "warning"
        );
        return;
      }
      setOrderStatusMsg(
        t("query.orderActions.clipboardWalletStatus", {
          amount: res.wallet_text,
          time: res.latest_time || "",
        })
      );
      pushToast(
        t("query.orderActions.clipboardWalletUpdated"),
        `${res.wallet_text} ISK`,
        "success"
      );
      await loadDashboard(rangeKey, true);
    } catch (err) {
      pushToast(t("query.orderActions.importFailed"), String(err), "error");
    }
  };

  const handleAddToWatchlist = async () => {
    if (!selectedId) return;
    try {
      await apiSend("POST", "/api/pulse/watchlist", {
        type_id: selectedId,
        region,
        note: t("query.orderActions.watchlistNote"),
      });
      pushToast(
        t("query.orderActions.watchAddedTitle"),
        `${detail?.item.zh_name || selectedId} (${region})`,
        "success"
      );
    } catch (err) {
      pushToast(t("query.orderActions.watchAddFailed"), String(err), "error");
    }
  };

  const handleWalletInputChange = (value: string) => setWalletInput(value);
  const handleWalletBlur = () => setWalletInput((v) => formatWalletDisplay(v));

  const handleSyncEsi = async () => {
    if (esiSyncBusy) return;
    setEsiSyncBusy(true);
    try {
      await apiSend("POST", "/api/query/orders/esi-sync", {
        include_corp: Boolean(dashboard?.corp_wallet_setting),
      });
      setOrderStatusMsg(t("query.orderActions.esiSyncStartedStatus"));
      pushToast(
        t("query.orderActions.esiSyncTitle"),
        t("query.orderActions.esiSyncStartedToast"),
        "info"
      );
    } catch (err) {
      setOrderStatusMsg(t("query.orderActions.esiSyncFailedStatus", { error: String(err) }));
      pushToast(t("query.orderActions.esiSyncFailedTitle"), String(err), "error");
    } finally {
      setEsiSyncBusy(false);
    }
  };

  const handleRefreshPrices = async () => {
    if (isSyncBusy) return;
    try {
      await apiSend("POST", "/api/system/data-sync/prices?force=true");
      setOrderStatusMsg(t("query.orderActions.priceRefreshStartedStatus"));
      pushToast(t("query.common.refreshMarket"), t("query.orderActions.priceRefreshStartedToast"), "info");
    } catch (err) {
      setOrderStatusMsg(t("query.orderActions.priceRefreshFailedStatus", { error: String(err) }));
      pushToast(t("query.orderActions.priceRefreshFailedTitle"), String(err), "error");
    }
  };

  const handleDiagnoseOrders = () => {
    const orderSummary = dashboard?.open_order_summary;
    const sellOrders = dashboard?.sell_orders ?? [];
    const buyOrders = dashboard?.buy_orders ?? [];
    addAiContextPill({
      id: "orders:overview",
      label: t("query.orderActions.aiOrderPill", {
        count: orderSummary?.total_count ?? sellOrders.length + buyOrders.length,
      }),
      type: "open_orders",
      data: {
        total_count: orderSummary?.total_count ?? sellOrders.length + buyOrders.length,
        sell_count: orderSummary?.sell_count ?? sellOrders.length,
        buy_count: orderSummary?.buy_count ?? buyOrders.length,
        total_value: orderSummary?.total_value ?? 0,
        esi_orders_synced_at: orderSummary?.esi_orders_synced_at ?? "",
        wallet_balance: dashboard?.wallet_balance ?? 0,
        sell_sample: sellOrders.slice(0, 15),
        buy_sample: buyOrders.slice(0, 15),
      },
    });
    askAi(
      t("query.orderActions.diagnosePrompt", {
        total: orderSummary?.total_count ?? sellOrders.length + buyOrders.length,
        sell: orderSummary?.sell_count ?? sellOrders.length,
        buy: orderSummary?.buy_count ?? buyOrders.length,
      })
    );
  };

  return {
    handleToggleCorpWallet,
    handleRecordWallet,
    handlePasteWalletJournal,
    handleAddToWatchlist,
    handleWalletInputChange,
    handleWalletBlur,
    handleSyncEsi,
    handleRefreshPrices,
    handleDiagnoseOrders,
  };
}
