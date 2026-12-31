/**
 * 合同页高对比分段主 Tab 条（物品交换 / 拍卖 / 公开快递）与缓存/补齐进度指示。
 */

import React, { type Dispatch, type SetStateAction } from "react";
import { useTranslation } from "react-i18next";
import { RhineSearchField, RhineTabs } from "../../../components/ui/RhineControls";
import { TAB_DEFS, type ContractCounts, type ContractTabKey } from "../types";

export interface ContractTabsBarProps {
  tab: ContractTabKey;
  setTab: Dispatch<SetStateAction<ContractTabKey>>;
  counts: ContractCounts;
  elapsedMs: number;
  cached: boolean;
  itemsFilledCount: number;
  itemsTotalCount: number;
  search: string;
  setSearch: Dispatch<SetStateAction<string>>;
  loadContracts: () => Promise<void>;
}

const TAB_SUBTITLE_KEYS: Record<ContractTabKey, string> = {
  item_exchange: "contract.tabsBar.subtitleExchange",
  auction: "contract.tabsBar.subtitleAuction",
  public_courier: "contract.tabsBar.subtitleCourier",
  my_contracts: "contract.tabsBar.subtitleMyContracts",
};

export const ContractTabsBar: React.FC<ContractTabsBarProps> = ({
  tab,
  setTab,
  counts,
  elapsedMs,
  cached,
  itemsFilledCount,
  itemsTotalCount,
  search,
  setSearch,
  loadContracts,
}) => {
  const { t } = useTranslation();

  return (
    <div className="shrink-0 flex flex-col bg-[var(--bg-surface)]/65">
      <RhineTabs
        variant="page"
        value={tab}
        onChange={setTab}
        items={TAB_DEFS.map((tabDef) => {
          const count =
            tabDef.key === "public_courier"
              ? (counts.courier ?? 0)
              : (counts[tabDef.key] ?? 0);
          return {
            key: tabDef.key,
            label: tabDef.label ?? t(tabDef.labelKey),
            subtitle: t(TAB_SUBTITLE_KEYS[tabDef.key]),
            badge:
              count > 0 ? (
                <span className="text-[10px] font-mono px-1.5 rounded-[2px] tabular-nums bg-[var(--bg-surface-light)] border border-[var(--border)]/70 text-[var(--text-secondary)]">
                  {count.toLocaleString("zh-CN")}
                </span>
              ) : undefined,
          };
        })}
      />

      {tab !== "public_courier" && tab !== "my_contracts" && (
        <div className="flex items-center justify-end gap-2 px-3 py-1.5 border-b border-[var(--border)] flex-wrap">
          {itemsTotalCount > 0 && (
            <span className="text-[11px] font-mono px-2 py-0.5 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)] text-[var(--text-secondary)] tabular-nums">
              {t("contract.tabsBar.itemsFilled", { filled: itemsFilledCount, total: itemsTotalCount })}
              {elapsedMs > 0 ? ` · ${elapsedMs}ms${cached ? t("contract.tabsBar.cachedSuffix") : ""}` : ""}
            </span>
          )}
          <RhineSearchField
            value={search}
            onChange={setSearch}
            onSubmit={() => void loadContracts()}
            placeholder={t("contract.tabsBar.searchPlaceholder")}
            className="w-[190px]"
          />
        </div>
      )}
    </div>
  );
};
