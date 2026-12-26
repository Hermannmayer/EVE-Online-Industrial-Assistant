/** 管理查询页钱包输入、关注、军团钱包、ESI 同步、行情刷新与挂单 AI 诊断操作。 */

import type { Dispatch, SetStateAction } from "react";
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
  loadDashboard: (rk?: string) => Promise<void>;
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
  const pushToast = useShellStore((s) => s.pushToast);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);
  const askAi = useShellStore((s) => s.askAi);

  const handleToggleCorpWallet = async (checked: boolean) => {
    try {
      await apiSend("POST", `/api/query/dashboard/corp-wallet?enabled=${checked ? "true" : "false"}`);
      setOrderStatusMsg(checked ? "已开启军团钱包统计（下次同步生效）" : "已关闭军团钱包统计");
      await loadDashboard(rangeKey);
    } catch (err) {
      pushToast("切换失败", String(err), "error");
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
        pushToast("记录失败", res.error || "金额格式无效", "warning");
        return;
      }
      setOrderStatusMsg(`已记录钱包余额 ${res.wallet_text} ISK`);
      setWalletInput(formatWalletDisplay(res.wallet_text ?? walletInput));
      pushToast("已记录钱包", `${res.wallet_text} ISK`, "success");
      await loadDashboard(rangeKey);
    } catch (err) {
      pushToast("记录失败", String(err), "error");
    }
  };

  const handlePasteWalletJournal = async () => {
    const raw = await readFromClipboard();
    if (!raw.trim()) {
      pushToast("剪贴板为空", "请在游戏「钱包 → 交易记录」Ctrl+A/C 后重试", "warning");
      return;
    }
    try {
      const res = await apiSend<{ ok: boolean; error?: string; wallet_text?: string; latest_time?: string }>(
        "POST",
        "/api/query/orders/wallet-paste",
        { raw_text: raw, apply: true }
      );
      if (!res.ok) {
        pushToast("识别失败", res.error || "未能解析剪贴板交易记录", "warning");
        return;
      }
      setOrderStatusMsg(`剪贴板识别最新余额 ${res.wallet_text} ISK (${res.latest_time || ""})`);
      pushToast("剪贴板余额已更新", `${res.wallet_text} ISK`, "success");
      await loadDashboard(rangeKey);
    } catch (err) {
      pushToast("导入失败", String(err), "error");
    }
  };

  const handleAddToWatchlist = async () => {
    if (!selectedId) return;
    try {
      await apiSend("POST", "/api/pulse/watchlist", {
        type_id: selectedId,
        region,
        note: "来自物品查询页",
      });
      pushToast("已加入关注", `${detail?.item.zh_name || selectedId} (${region})`, "success");
    } catch (err) {
      pushToast("加入关注失败", String(err), "error");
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
      setOrderStatusMsg("已启动 ESI 挂单与钱包同步任务");
      pushToast("ESI 同步", "已启动挂单与钱包同步任务", "info");
    } catch (err) {
      setOrderStatusMsg(`ESI 同步失败：${String(err)}`);
      pushToast("ESI 同步失败", String(err), "error");
    } finally {
      setEsiSyncBusy(false);
    }
  };

  const handleRefreshPrices = async () => {
    if (isSyncBusy) return;
    try {
      await apiSend("POST", "/api/system/data-sync/prices?force=true");
      setOrderStatusMsg("已启动全市场行情刷新任务");
      pushToast("刷新行情", "已启动行情刷新任务", "info");
    } catch (err) {
      setOrderStatusMsg(`刷新行情失败：${String(err)}`);
      pushToast("刷新行情失败", String(err), "error");
    }
  };

  const handleDiagnoseOrders = () => {
    const orderSummary = dashboard?.open_order_summary;
    const sellOrders = dashboard?.sell_orders ?? [];
    const buyOrders = dashboard?.buy_orders ?? [];
    addAiContextPill({
      id: "orders:overview",
      label: `挂单：${orderSummary?.total_count ?? sellOrders.length + buyOrders.length} 笔`,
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
      `请诊断我当前的挂单列表（总计 ${orderSummary?.total_count ?? sellOrders.length + buyOrders.length} 笔：卖单 ${
        orderSummary?.sell_count ?? sellOrders.length
      } 笔、买单 ${orderSummary?.buy_count ?? buyOrders.length} 笔），重点排查被压单风险、资金占用效率，并给出改价与预警设置建议。`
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
