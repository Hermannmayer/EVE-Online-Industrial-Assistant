/**
 * 合同页高对比分段主 Tab 条（物品交换 / 拍卖 / 公开快递）与缓存/补齐进度指示。
 */

import React, { type Dispatch, type SetStateAction } from "react";
import { useTranslation } from "react-i18next";
import { RhineSearchField } from "../../../components/ui/RhineControls";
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

const TAB_SUBTITLES: Record<ContractTabKey, string> = {
  item_exchange: "一口价捡漏 · 蓝图套利 · 防反向索取",
  auction: "临期狙击 · 实盘出价核验",
  public_courier: "防私有堡垒 · 高安多单拼船",
  my_contracts: "角色发起/接收 · 游戏内打开",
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
    <div className="flex items-center justify-between gap-3 px-3 pt-2 pb-1 shrink-0 flex-wrap border-b border-[var(--border)] bg-[var(--bg-surface)]/65">
      <div className="inline-flex items-stretch gap-1 p-1 rounded-[3px] bg-[var(--bg-surface-light)] border border-[var(--border)]">
        {TAB_DEFS.map((tabDef) => {
          const active = tab === tabDef.key;
          const count =
            tabDef.key === "public_courier"
              ? (counts.courier ?? 0)
              : (counts[tabDef.key] ?? 0);
          return (
            <button
              key={tabDef.key}
              type="button"
              onClick={() => setTab(tabDef.key)}
              className={`flex flex-col items-start px-3.5 py-1.5 rounded-[2px] cursor-pointer transition-all ${
                active
                  ? "bg-[var(--primary)] text-[var(--text-on-primary)] shadow-sm"
                  : "text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
              }`}
            >
              <div className="flex items-center gap-2 text-[13px] font-bold leading-tight">
                <span>{tabDef.label ?? t(tabDef.labelKey)}</span>
                {count > 0 && (
                  <span
                    className={`text-[11px] font-mono px-1.5 rounded-[2px] tabular-nums ${
                      active ? "bg-black/20 text-white" : "bg-[var(--bg-surface)] text-[var(--text-secondary)]"
                    }`}
                  >
                    {count.toLocaleString("zh-CN")}
                  </span>
                )}
              </div>
              <span className={`text-[10px] mt-0.5 leading-none ${active ? "opacity-90" : "opacity-70"}`}>
                {TAB_SUBTITLES[tabDef.key]}
              </span>
            </button>
          );
        })}
      </div>

      {tab !== "public_courier" && tab !== "my_contracts" && (
        <div className="flex items-center gap-2 flex-wrap">
          {itemsTotalCount > 0 && (
            <span className="text-[11px] font-mono px-2 py-0.5 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)] text-[var(--text-secondary)] tabular-nums">
              物品已补齐 {itemsFilledCount}/{itemsTotalCount}
              {elapsedMs > 0 ? ` · ${elapsedMs}ms${cached ? " (缓存)" : ""}` : ""}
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
