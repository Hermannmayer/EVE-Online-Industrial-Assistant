/**
 * 合同详情区：支持混杂/纯蓝图/普通合同智能拆账条、风险徽标、游戏内打开与物品明细表。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import { copyToClipboard, formatBlueprintGameName } from "../../../lib/desktop";
import { RhineBadge, RhineButton } from "../../../components/ui/RhineControls";
import { RhineDataTable } from "../../../components/table/RhineDataTable";
import {
  COMPOSITION_LABELS,
  RISK_FLAG_LABELS,
  fmtCompactIsk,
  fmtCompactIskUnsigned,
  fmtIskInt,
} from "../types";

export interface ContractDetailPaneProps {
  tab: "item_exchange" | "auction";
  selectedContract: Record<string, unknown> | null;
  detailSummary: Record<string, unknown> | null;
  checkedDetailIds: Set<number>;
  detailItems: Record<string, unknown>[];
  detailLoading: boolean;
  verifyingBids: boolean;
  openingInGame: boolean;
  detailColumns: ColumnDef<Record<string, unknown>, unknown>[];
  batchAddWatchlist: (typeIds: number[], contractId?: number) => Promise<void>;
  copySelectedIssuer: (row: Record<string, unknown>) => void;
  handleAskAiContract: (row: Record<string, unknown>) => void;
  verifyAuctionBids: (contractId: number) => Promise<void>;
  openContractInGame: (contractId: number, fallbackIssuer?: string) => Promise<void>;
}

function renderSigned(val: unknown) {
  const n = Number(val ?? 0);
  if (val === null || val === undefined || val === "" || Number.isNaN(n)) {
    return <span className="text-[var(--text-secondary)]">—</span>;
  }
  return (
    <b className={n >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>
      {fmtCompactIsk(n)}
    </b>
  );
}

export const ContractDetailPane: React.FC<ContractDetailPaneProps> = ({
  tab,
  selectedContract,
  detailSummary,
  checkedDetailIds,
  detailItems,
  detailLoading,
  verifyingBids,
  openingInGame,
  detailColumns,
  batchAddWatchlist,
  copySelectedIssuer,
  handleAskAiContract,
  verifyAuctionBids,
  openContractInGame,
}) => {
  const { t } = useTranslation();
  const s = detailSummary ?? selectedContract;
  const cid = Number(selectedContract?.contract_id ?? 0);
  const issuerName = String(selectedContract?.issuer_name ?? "");
  const riskFlags = (s?.risk_flags as string[] | undefined) ?? [];
  const askVal = Number(s?.buyer_ask_value ?? 0);
  const composition = String(s?.composition ?? "items_only");
  const isMixed = composition === "mixed";
  const isBlueprintsOnly = composition === "blueprints_only";
  const compMeta = COMPOSITION_LABELS[composition];

  const entryCost = Number(s?.effective_cost ?? s?.entry_cost ?? 0);
  const bpVerdictRetail = s?.bp_verdict_profit_retail;
  const bpVerdictNum =
    bpVerdictRetail !== null && bpVerdictRetail !== undefined && bpVerdictRetail !== ""
      ? Number(bpVerdictRetail)
      : null;

  return (
    <div className="w-full h-full border border-[var(--border)] rounded-[2px] overflow-hidden bg-[var(--bg-surface)] flex flex-col min-h-0">
      <div className="flex items-center justify-between gap-2 px-2.5 py-1 border-b border-[var(--border)] bg-[var(--bg-surface-light)]/60 shrink-0 flex-wrap">
        <div className="flex items-center gap-1.5 min-w-0">
          <span className="text-[11px] font-semibold text-[var(--text-secondary)] truncate">
            {selectedContract
              ? t("contract.detail.titleSelected", { id: String(selectedContract.contract_id) })
              : t("contract.detail.titleUnselected")}
          </span>
          {s && compMeta && <RhineBadge tone={compMeta.tone}>{t(compMeta.zh)}</RhineBadge>}
        </div>
        <div className="flex items-center gap-1.5 shrink-0 flex-wrap">
          {selectedContract && (
            <>
              <RhineButton
                size="compact"
                variant="primary"
                disabled={openingInGame}
                onClick={() => void openContractInGame(cid, issuerName)}
              >
                {openingInGame ? t("contract.detail.opening") : t("contract.detail.openInGame")}
              </RhineButton>
              <RhineButton size="compact" onClick={() => copySelectedIssuer(selectedContract)}>
                {t("contract.detail.copyIssuer")}
              </RhineButton>
              {tab === "auction" && (
                <RhineButton
                  size="compact"
                  disabled={verifyingBids}
                  onClick={() => void verifyAuctionBids(cid)}
                >
                  {verifyingBids ? t("contract.detail.verifying") : t("contract.detail.verifyBids")}
                </RhineButton>
              )}
              <RhineButton size="compact" onClick={() => handleAskAiContract(selectedContract)}>
                {t("contract.detail.aiAudit")}
              </RhineButton>
            </>
          )}
          {checkedDetailIds.size > 0 && (
            <RhineButton
              size="compact"
              onClick={() => void batchAddWatchlist(Array.from(checkedDetailIds))}
            >
              {t("contract.detail.watchChecked", { count: checkedDetailIds.size })}
            </RhineButton>
          )}
          {detailItems.length > 0 && (
            <RhineButton
              size="compact"
              onClick={() => void batchAddWatchlist(detailItems.map((d) => Number(d.type_id ?? 0)))}
            >
              {t("contract.detail.watchWhole", { count: detailItems.length })}
            </RhineButton>
          )}
        </div>
      </div>

      {s && (
        <div className="flex items-center gap-x-3 gap-y-1 px-2.5 py-1.5 border-b border-[var(--border)]/60 bg-[var(--bg-surface)] text-[11px] tabular-nums shrink-0 flex-wrap">
          {isMixed ? (
            <>
              <span>
                {t("contract.detail.summaryTotalCost")}<b>{fmtIskInt(entryCost)}</b>
                {askVal > 0 && (
                  <span className="ml-1 text-[var(--accent-red)] font-semibold">
                    {t("contract.detail.summaryInclAsk", { val: fmtCompactIskUnsigned(askVal) })}
                  </span>
                )}
              </span>
              <span className="text-[var(--text-secondary)]">|</span>
              <span>
                {t("contract.detail.summaryNonBpNet")}<b>{fmtCompactIskUnsigned(s.non_bp_retail_net)}</b>
                <span className="text-[var(--text-secondary)]">
                  {" "}{t("contract.detail.summaryInstantSlash", { val: fmtCompactIskUnsigned(s.non_bp_instant_net) })}
                </span>
              </span>
              <span className="text-[var(--text-secondary)]">|</span>
              <span>
                {t("contract.detail.summaryImpliedBp")}<b>{fmtCompactIskUnsigned(s.implied_bp_cost_retail)}</b>
                {" "}{t("contract.detail.summaryVsBpValue")}<b>{fmtCompactIskUnsigned(s.bp_value_retail)}</b>
                {bpVerdictNum !== null && !Number.isNaN(bpVerdictNum) && (
                  <span
                    className={`ml-1.5 px-1.5 py-0.5 rounded-[2px] font-semibold ${
                      bpVerdictNum >= 0
                        ? "bg-[var(--accent-green)]/15 text-[var(--accent-green)]"
                        : "bg-[var(--accent-red)]/15 text-[var(--accent-red)]"
                    }`}
                  >
                    {bpVerdictNum >= 0 ? t("contract.detail.summaryBpDeal") : t("contract.detail.summaryBpPremium")}
                    {fmtCompactIsk(bpVerdictNum)}
                  </span>
                )}
              </span>
              <span className="text-[var(--text-secondary)]">|</span>
              <span>
                {t("contract.detail.summaryCombinedMfg")}{renderSigned(s.mfg_profit)}
              </span>
            </>
          ) : isBlueprintsOnly ? (
            <>
              <span>
                {t("contract.detail.summaryBpPrice")}<b>{fmtCompactIskUnsigned(entryCost)}</b>
                {" "}{t("contract.detail.summaryPlusMfgCost")}<b>{fmtCompactIskUnsigned(s.total_mfg_material_cost)}</b>
                {" "}{t("contract.detail.summaryTotalInput")}<b>{fmtCompactIskUnsigned(s.bp_plus_mfg_cost)}</b>
              </span>
              <span className="text-[var(--text-secondary)]">|</span>
              <span>
                {t("contract.detail.summaryProductSell")}<b>{fmtCompactIskUnsigned(s.total_mfg_product_sell)}</b>
                {Number(s.sell_tax_fee ?? 0) > 0 && (
                  <>
                    {" "}- {t("contract.audit.taxFee")}: <b>{fmtCompactIskUnsigned(s.sell_tax_fee)}</b>
                    {" "}= {t("contract.audit.afterTax")}: <b>{fmtCompactIskUnsigned(Number(s.total_mfg_product_sell ?? 0) - Number(s.sell_tax_fee ?? 0))}</b>
                  </>
                )}
              </span>
              <span className="text-[var(--text-secondary)]">|</span>
              {Boolean(s.has_bpc) ? (
                <span>
                  {t("contract.audit.netAfterContract")}{renderSigned(s.mfg_profit)}
                  {s.mfg_profit_excl_bp !== undefined && s.mfg_profit_excl_bp !== null && (
                    <span className="text-[var(--text-secondary)] ml-1">
                      {t("contract.audit.exclContractMfg", { val: fmtCompactIsk(s.mfg_profit_excl_bp) })}
                    </span>
                  )}
                </span>
              ) : (
                <span className="text-[var(--text-secondary)]">
                  {t("contract.audit.bpoSingleRef")}{renderSigned(s.bpo_single_run_ref ?? s.bpo_mfg_ref_profit)}
                  {" "}{t("contract.audit.bpoMarket", { val: fmtCompactIskUnsigned(s.bpo_market_value) })}
                </span>
              )}
              {Boolean(s.buy_inverted) && (
                <span className="text-[var(--accent-red)] font-semibold">
                  {t("contract.audit.buyInvertedNote")}
                </span>
              )}
            </>
          ) : (
            <>
              <span>
                {t("contract.detail.summaryBuyerCost")}<b>{fmtIskInt(entryCost)}</b>
                {askVal > 0 && (
                  <span className="ml-1 text-[var(--accent-red)] font-semibold">
                    {t("contract.detail.summaryInclBuyerAsk", { val: fmtCompactIskUnsigned(askVal) })}
                  </span>
                )}
              </span>
              <span>
                {t("contract.detail.summaryInstantNet")}<b>{fmtCompactIskUnsigned(s.instant_net_value)}</b>{" "}
                ({renderSigned(s.instant_profit)})
              </span>
              <span>
                {t("contract.detail.summaryRetailNet")}<b>{fmtCompactIskUnsigned(s.retail_net_value)}</b>{" "}
                ({renderSigned(s.retail_profit)})
              </span>
            </>
          )}

          {riskFlags.length > 0 && (
            <div className="flex items-center gap-1 flex-wrap">
              {riskFlags.map((flag) => {
                const meta = RISK_FLAG_LABELS[flag];
                return (
                  <RhineBadge key={flag} tone={meta?.tone ?? "neutral"}>
                    ⚠ {meta?.zh ? t(meta.zh) : flag}
                  </RhineBadge>
                );
              })}
            </div>
          )}
        </div>
      )}

      <div className="flex-1 min-h-0">
        <RhineDataTable
          data={detailItems}
          columns={detailColumns}
          persistKey="contract_items_detail_v5"
          rowHeight={26}
          emptyText={
            selectedContract
              ? detailLoading
                ? t("contract.detail.loading")
                : t("contract.detail.empty")
              : t("contract.detail.selectPrompt")
          }
          getContextMenu={(row) => {
            const tid = Number(row.type_id ?? 0);
            const batchIds = checkedDetailIds.size > 0 ? Array.from(checkedDetailIds) : tid ? [tid] : [];
            return [
              { label: t("contract.detail.copyItemName"), onClick: () => void copyToClipboard(formatBlueprintGameName(String(row.zh_name || row.name || tid))) },
              { label: t("contract.detail.copyTypeId"), onClick: () => void copyToClipboard(String(tid)) },
              { separator: true, label: "" },
              {
                label: checkedDetailIds.size > 0
                  ? t("contract.detail.batchAddToWatchlist", { count: checkedDetailIds.size })
                  : t("contract.detail.addToWatchlist"),
                onClick: () => void batchAddWatchlist(batchIds),
              },
            ];
          }}
        />
      </div>
    </div>
  );
};
