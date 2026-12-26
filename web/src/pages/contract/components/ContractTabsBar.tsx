/**
 * 合同页分段 Tab 条：拍卖/物品交换/运输切换、估值口径与标题搜索。
 */

import React, { type Dispatch, type SetStateAction } from "react";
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
  return (
    <div className="flex items-center justify-between gap-2 px-3 pt-2 shrink-0 flex-wrap">
      <div className="inline-flex items-center bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] p-0.5">
        {TAB_DEFS.map((t, idx) => {
          const active = tab === t.key;
          const count = counts[t.key] ?? 0;
          const nextActive = idx < TAB_DEFS.length - 1 && tab === TAB_DEFS[idx + 1]!.key;
          return (
            <React.Fragment key={t.key}>
              <button
                type="button"
                onClick={() => setTab(t.key)}
                className={`inline-flex items-center gap-2 px-4 h-[30px] text-[12px] rounded-[2px] cursor-pointer transition-colors ${
                  active
                    ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-semibold"
                    : "text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
                }`}
              >
                <span>{t.label}</span>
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
          aria-label="估值价格口径"
          value={priceType}
          onChange={(e) => setPriceType(e.target.value as "sell" | "buy")}
          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px]"
        >
          <option value="sell">估值：卖单最低价</option>
          <option value="buy">估值：买单最高价</option>
        </select>
        <RhineSearchField
          value={search}
          onChange={setSearch}
          onSubmit={() => void loadContracts()}
          placeholder="搜索标题 / 合同ID..."
          className="w-[180px]"
        />
      </div>
    </div>
  );
};
