/**
 * 合同市场页动作 Hook：批量关注、复制发布者、AI 审计上下文与筛选重置。
 */

import { useCallback } from "react";
import { apiGet, apiSend } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import { useShellStore } from "../../../stores/useShellStore";
import { HUB_REGION_IDS, fmtIskInt } from "../types";
import type { ContractData } from "./useContractData";

export interface ContractActions {
  batchAddWatchlist: (typeIds: number[], contractId?: number) => Promise<void>;
  addContractWholeToWatchlist: (row: Record<string, unknown>) => Promise<void>;
  copySelectedIssuer: (row: Record<string, unknown>) => void;
  handleAskAiContract: (row: Record<string, unknown>) => void;
  resetFilters: () => void;
}

export function useContractActions(data: ContractData): ContractActions {
  const {
    selectedContract,
    regionId,
    tab,
    regionLabel,
    detailItems,
    priceType,
    setStatusText,
    setSearch,
    setIssuer,
    setPriceMin,
    setPriceMax,
    setMinHoursLeft,
    setBlueprintOnly,
    setHideExpired,
    setJumpMode,
    setMinSecurity,
  } = data;
  const pushToast = useShellStore((s) => s.pushToast);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);
  const askAi = useShellStore((s) => s.askAi);

  const batchAddWatchlist = useCallback(
    async (typeIds: number[], contractId?: number) => {
      const unique = Array.from(new Set(typeIds.filter((t) => t > 0)));
      if (unique.length === 0) {
        pushToast("无可关注物品", "请先选中合同或勾选物品", "warning");
        return;
      }
      try {
        const res = await apiSend<{ ok: boolean; added?: number }>(
          "POST",
          "/api/commerce/contracts/watchlist-batch",
          {
            type_ids: unique,
            region_id: Number(selectedContract?.region_id ?? (regionId > 0 ? regionId : HUB_REGION_IDS.Jita)),
            contract_id: contractId ?? (selectedContract ? Number(selectedContract.contract_id ?? 0) : undefined),
          }
        );
        pushToast("已批量加入关注", `成功添加 ${res.added ?? unique.length} 个物品到关注列表`, "success");
      } catch (err) {
        pushToast("批量加入关注失败", String(err), "error");
      }
    },
    [selectedContract, regionId, pushToast]
  );

  const addContractWholeToWatchlist = useCallback(
    async (row: Record<string, unknown>) => {
      const cid = Number(row.contract_id ?? 0);
      if (!cid) return;
      if (selectedContract && Number(selectedContract.contract_id ?? 0) === cid && detailItems.length > 0) {
        await batchAddWatchlist(
          detailItems.map((d) => Number(d.type_id ?? 0)),
          cid
        );
        return;
      }
      try {
        const rid = Number(row.region_id ?? (regionId > 0 ? regionId : HUB_REGION_IDS.Jita));
        const res = await apiGet<{ items?: Record<string, unknown>[] }>(
          `/api/commerce/contracts/${cid}/items?region_id=${rid}&price_type=${priceType}`
        );
        const ids = (res.items ?? []).map((d) => Number(d.type_id ?? 0));
        await batchAddWatchlist(ids, cid);
      } catch (err) {
        pushToast("读取合同物品失败", String(err), "error");
      }
    },
    [selectedContract, detailItems, regionId, priceType, batchAddWatchlist, pushToast]
  );

  const copySelectedIssuer = (row: Record<string, unknown>) => {
    const name = String(row.issuer_name ?? "");
    if (!name) {
      setStatusText("发布者名字还没解析出来，稍后再试（可点击「补齐全部物品」）");
      return;
    }
    void copyToClipboard(name);
    pushToast("已复制发布者", name, "success");
  };

  const handleAskAiContract = (row: Record<string, unknown>) => {
    const cid = Number(row.contract_id ?? 0);
    const title = String(row.title ?? "");
    const price = Number(row.price ?? row.buyout ?? row.start_bid ?? 0);
    addAiContextPill({
      id: `contract:${cid}`,
      label: `合同 #${cid}`,
      type: "contract",
      data: {
        contract_id: cid,
        title,
        contract_type: tab,
        price,
        region_id: regionId,
        region_label: regionLabel,
        issuer_name: row.issuer_name,
        volume: row.volume,
        collateral: row.collateral,
        reward: row.reward,
      },
    });
    askAi(
      `请调用 contract.inspect 核验合同 #${cid}${title ? `「${title}」` : ""}（类型 ${tab}，星域 ${regionLabel}，报价 ${fmtIskInt(price)} ISK）的物品明细、市场估值偏差与常见骗局风险，并给出是否值得接单/竞拍的审计结论。`
    );
  };

  const resetFilters = () => {
    setSearch("");
    setIssuer("");
    setPriceMin("");
    setPriceMax("");
    setMinHoursLeft("");
    setBlueprintOnly(false);
    setHideExpired(true);
    setJumpMode("none");
    setMinSecurity(0.45);
  };

  return {
    batchAddWatchlist,
    addContractWholeToWatchlist,
    copySelectedIssuer,
    handleAskAiContract,
    resetFilters,
  };
}
