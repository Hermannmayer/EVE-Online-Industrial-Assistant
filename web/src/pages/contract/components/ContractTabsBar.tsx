/**
 * 合同页分段 Tab 条：拍卖/物品交换/运输切换、估值口径与标题搜索。
 */

import React, { type Dispatch, type SetStateAction } from "react";
import { useTranslation } from "react-i18next";
import { RhineSearchField } from "../../../components/ui/RhineControls";
import { TAB_DEFS, type ContractCounts, type ContractTabKey } from "../types";

export interface ContractTabsBarProps {
  tab: ContractTabKey;
  setTab: Dispatch<SetStateAction<ContractTabKey>>;
  counts: ContractCounts;
  priceType: "sell" | "buy";
  setPriceType: Dispatch<SetStateAction<"sell" | "buy">>;
  search: string;
  setSearch: Dispatch<SetStateAction<string>>;
  loadContracts: () => Promise<void>;
}

export const ContractTabsBar: React.FC<ContractTabsBarProps> = ({
  tab,
  setTab,
  counts,
  priceType,
  setPriceType,
  search,
  setSearch,
  loadContracts,
}) => {
  const { t } = useTranslation();

  return (
    <div className="flex items-center justify-between gap-2 px-3 pt-2 shrink-0 flex-wrap">
      <div className="inline-flex items-center bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] p-0.5">
        {TAB_DEFS.map((tabDef, idx) => {
          const active = tab === tabDef.key;
          const count = counts[tabDef.key] ?? 0;
          const nextActive = idx < TAB_DEFS.length - 1 && tab === TAB_DEFS[idx + 1]!.key;
          return (
            <React.Fragment key={tabDef.key}>
              <button
                type="button"
                onClick={() => setTab(tabDef.key)}
                className={`inline-flex items-center gap-2 px-4 h-[30px] text-[12px] rounded-[2px] cursor-pointer transition-colors ${
                  active
                    ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                    : "text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
                }`}
              >
                <span>{t(tabDef.labelKey)}</span>
                {count > 0 && (
                  <span className="text-[11px] opacity-80 tabular-nums">
                    {count.toLocaleString("zh-CN")}
                  </span>
                )}
              </button>
              {idx < TAB_DEFS.length - 1 && !active && !nextActive && (
                <span className="w-[1px] h-4 bg-[var(--border)]" />
              )}
            </React.Fragment>
          );
        })}
      </div>

      <div className="flex items-center gap-2 flex-wrap">
        <select
          aria-label={t("contract.tabsBar.priceBasis")}
          value={priceType}
          onChange={(e) => setPriceType(e.target.value as "sell" | "buy")}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
        >
          <option value="sell">{t("contract.tabsBar.priceSell")}</option>
          <option value="buy">{t("contract.tabsBar.priceBuy")}</option>
        </select>
        <RhineSearchField
          value={search}
          onChange={setSearch}
          onSubmit={() => void loadContracts()}
          placeholder={t("contract.tabsBar.searchPlaceholder")}
          className="w-[180px]"
        />
      </div>
    </div>
  );
};
