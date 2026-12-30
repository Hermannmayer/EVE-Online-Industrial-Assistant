/**
 * 拍卖实盘出价核验与游戏内打开合同辅助（自 useContractData.ts 拆分）。
 */

import { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import type { AuctionBidResult } from "../types";

export function patchVerifiedBidRow(
  row: Record<string, unknown>,
  highest: number,
  bidCount: number
): Record<string, unknown> {
  const buyout = Number(row.buyout ?? 0);
  if (buyout > 0) {
    return { ...row, current_bid: highest, bid_verified: true, bid_count: bidCount };
  }
  const ask = Number(row.buyer_ask_value ?? 0);
  const eff = highest + ask;
  const ip = Number(row.instant_net_value ?? 0) - eff;
  const rp = Number(row.retail_net_value ?? 0) - eff;
  const hasBp = Boolean(row.has_blueprint ?? row.has_bpo ?? row.has_bpc);
  const hasBpc = Boolean(row.has_bpc);
  const impliedInstant = eff - Number(row.non_bp_instant_net ?? 0);
  const impliedRetail = eff - Number(row.non_bp_retail_net ?? 0);
  const bpVerdictInstant = hasBp ? Number(row.bp_value_instant ?? 0) - impliedInstant : row.bp_verdict_profit_instant;
  const bpVerdictRetail = hasBp ? Number(row.bp_value_retail ?? 0) - impliedRetail : row.bp_verdict_profit_retail;
  const bpPlusMfgCost = eff + Number(row.total_mfg_material_cost ?? 0);
  return {
    ...row,
    current_bid: highest,
    bid_verified: true,
    bid_count: bidCount,
    effective_cost: eff,
    instant_profit: ip,
    retail_profit: rp,
    instant_roi_pct: eff > 0 ? (ip / eff) * 100 : null,
    retail_roi_pct: eff > 0 ? (rp / eff) * 100 : null,
    implied_bp_cost_instant: impliedInstant,
    implied_bp_cost_retail: impliedRetail,
    bp_verdict_profit_instant: bpVerdictInstant,
    bp_verdict_profit_retail: bpVerdictRetail,
    bp_plus_mfg_cost: bpPlusMfgCost,
    mfg_profit: hasBpc ? bpVerdictRetail : null,
    risk_flags: ((row.risk_flags as string[] | undefined) ?? []).filter((f) => f !== "unverified_bid"),
  };
}

interface ContractActionDeps {
  charName: string;
  pushToast: (title: string, message: string, level?: "info" | "success" | "warning" | "error") => void;
  setItems: React.Dispatch<React.SetStateAction<Record<string, unknown>[]>>;
  setSelectedContract: React.Dispatch<React.SetStateAction<Record<string, unknown> | null>>;
  setDetailSummary: React.Dispatch<React.SetStateAction<Record<string, unknown> | null>>;
}

export function useContractBidAndGameActions({
  charName,
  pushToast,
  setItems,
  setSelectedContract,
  setDetailSummary,
}: ContractActionDeps) {
  const { t } = useTranslation();
  const [verifyingBids, setVerifyingBids] = useState(false);
  const [openingInGame, setOpeningInGame] = useState(false);

  const verifyAuctionBids = useCallback(
    async (contractId: number) => {
      if (!contractId) return;
      setVerifyingBids(true);
      try {
        const res = await apiGet<AuctionBidResult>(`/api/commerce/contracts/${contractId}/bids`);
        if (!res.ok) {
          pushToast(t("contract.bidActions.verifyFailed"), res.error || t("contract.bidActions.esiUnavailable"), "warning");
          return;
        }
        const highest = res.highest_bid;
        pushToast(
          t("contract.bidActions.verified"),
          res.bid_count > 0
            ? t("contract.bidActions.bidCountSummary", { count: res.bid_count, price: Number(highest ?? 0).toLocaleString("zh-CN") })
            : t("contract.bidActions.noBids"),
          "success"
        );
        if (highest !== null && highest > 0) {
          let updatedRow: Record<string, unknown> | null = null;
          setItems((prev) =>
            prev.map((r) => {
              if (Number(r.contract_id ?? 0) !== contractId) return r;
              const next = patchVerifiedBidRow(r, highest, res.bid_count);
              updatedRow = next;
              return next;
            })
          );
          setSelectedContract((prev) => {
            if (!prev || Number(prev.contract_id ?? 0) !== contractId) return prev;
            const next = patchVerifiedBidRow(prev, highest, res.bid_count);
            updatedRow = next;
            return next;
          });
          setDetailSummary((prev) => {
            if (!prev || Number(prev.contract_id ?? 0) !== contractId) return prev;
            return updatedRow ? { ...prev, ...updatedRow } : patchVerifiedBidRow(prev, highest, res.bid_count);
          });
        }
      } catch (err) {
        pushToast(t("contract.bidActions.verifyFailed"), String(err), "error");
      } finally {
        setVerifyingBids(false);
      }
    },
    [pushToast, setDetailSummary, setItems, setSelectedContract, t]
  );

  const openContractInGame = useCallback(
    async (contractId: number, fallbackIssuer?: string) => {
      if (!contractId) return;
      setOpeningInGame(true);
      try {
        const res = await apiSend<{ ok: boolean; code?: string; message?: string }>(
          "POST",
          `/api/commerce/contracts/${contractId}/open-in-game`,
          { char_name: charName.trim() }
        );
        if (res.ok) {
          pushToast(t("contract.bidActions.openSent"), res.message || `#${contractId}`, "success");
          return;
        }
        if (fallbackIssuer) {
          const copied = await copyToClipboard(fallbackIssuer);
          pushToast(
            res.code === "missing_scope" ? t("contract.bidActions.missingScopeCopied") : t("contract.bidActions.openFailedCopied"),
            copied ? `${res.message || ""} (${t("contract.bidActions.copied")}: ${fallbackIssuer})` : `${res.message || ""} (${fallbackIssuer})`,
            "warning"
          );
        } else {
          pushToast(t("contract.bidActions.openFailed"), res.message || t("contract.bidActions.checkEsiAuth"), "warning");
        }
      } catch (err) {
        if (fallbackIssuer) void copyToClipboard(fallbackIssuer);
        pushToast(t("contract.bidActions.openFailed"), String(err), "error");
      } finally {
        setOpeningInGame(false);
      }
    },
    [charName, pushToast, t]
  );

  return { verifyingBids, openingInGame, verifyAuctionBids, openContractInGame };
}
