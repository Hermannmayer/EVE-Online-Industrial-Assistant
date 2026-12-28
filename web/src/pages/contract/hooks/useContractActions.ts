/**
 * 合同市场页动作 Hook：批量关注、复制发布者、AI 审计上下文与筛选重置。
 */

import { useCallback } from "react";
import { useTranslation } from "react-i18next";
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
  const { t } = useTranslation();
  const {
    selectedContract,
    regionId,
    tab,
    regionLabel,
    detailItems,
    priceType,
    setStatusText,
  } = data;
  const pushToast = useShellStore((s) => s.pushToast);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);
  const askAi = useShellStore((s) => s.askAi);

  const batchAddWatchlist = useCallback(
    async (typeIds: number[], contractId?: number) => {
      const unique = Array.from(new Set(typeIds.filter((t) => t > 0)));
      if (unique.length === 0) {
        pushToast(t("contract.toast.noWatchItemsTitle"), t("contract.toast.noWatchItemsMessage"), "warning");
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
        pushToast(
          t("contract.toast.watchAddedTitle"),
          t("contract.toast.watchAddedMessage", { count: res.added ?? unique.length }),
          "success"
        );
      } catch (err) {
        pushToast(t("contract.toast.watchAddFailed"), String(err), "error");
      }
    },
    [selectedContract, regionId, pushToast, t]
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
        pushToast(t("contract.toast.loadContractItemsFailed"), String(err), "error");
      }
    },
    [selectedContract, detailItems, regionId, priceType, batchAddWatchlist, pushToast, t]
  );

  const copySelectedIssuer = async (row: Record<string, unknown>) => {
    const name = String(row.issuer_name ?? "");
    if (!name) {
      setStatusText(t("contract.status.issuerNotResolved"));
      return;
    }
    if (await copyToClipboard(name)) {
      pushToast(t("contract.toast.issuerCopied"), name, "success");
    }
  };

  const handleAskAiContract = (row: Record<string, unknown>) => {
    const cid = Number(row.contract_id ?? 0);
    const title = String(row.title ?? "");
    const price = Number(row.price ?? row.buyout ?? row.start_bid ?? 0);
    addAiContextPill({
      id: `contract:${cid}`,
      label: t("contract.ai.pillLabel", { id: cid }),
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
      t("contract.ai.auditPrompt", {
        id: cid,
        title: title ? t("contract.ai.titleSuffix", { title }) : "",
        type: tab,
        region: regionLabel,
        price: fmtIskInt(price),
      })
    );
  };

  const resetFilters = () => {
    data.setSearch("");
    data.setIssuer("");
    data.setPriceMin("");
    data.setPriceMax("");
    data.setMinHoursLeft("");
    data.setBlueprintOnly(false);
    data.setHideExpired(true);
    data.setJumpMode("none");
    data.setMinSecurity(0.45);
    data.setArbitrageOnly(false);
    data.setProfitMode("all");
    data.setComposition("all");
    data.setBpMode("all");
    data.setCategoryId(null);
    data.setSubCategoryId(null);
    data.setTechLevels([]);
    data.setActivePreset(null);
    data.setFilterScam(true);
    data.setMinProfit("");
    data.setMinRoiPct("");
    data.setMinDailyIsk("5000000");
    data.setMaxDeviationPct("50");
    data.setSortBy("instant_profit");
    data.setSortDir("desc");
  };

  return {
    batchAddWatchlist,
    addContractWholeToWatchlist,
    copySelectedIssuer,
    handleAskAiContract,
    resetFilters,
  };
}
