/**
 * 合同页顶栏工具条：常用星域选择、全宇宙星域模糊搜索、发布者搜索与拉取/补齐/停止按钮。
 */

import React, { type Dispatch, type RefObject, type SetStateAction } from "react";
import { useTranslation } from "react-i18next";
import { RhineButton, RhineSearchField } from "../../../components/ui/RhineControls";
import { TRADE_HUBS } from "../../../theme/tokens";
import { HUB_REGION_IDS, type RegionSuggestItem } from "../types";

const HUB_LABEL_KEYS: Record<(typeof TRADE_HUBS)[number]["name"], string> = {
  Jita: "contract.hub.jita",
  Amarr: "contract.hub.amarr",
  Dodixie: "contract.hub.dodixie",
  Rens: "contract.hub.rens",
  Hek: "contract.hub.hek",
};

export interface ContractToolbarProps {
  currentHubName: string;
  regionLabel: string;
  regionQuery: string;
  regionSuggests: RegionSuggestItem[];
  suggestOpen: boolean;
  regionBoxRef: RefObject<HTMLDivElement | null>;
  issuer: string;
  busy: boolean;
  setRegionId: Dispatch<SetStateAction<number>>;
  setRegionLabel: Dispatch<SetStateAction<string>>;
  setRegionQuery: Dispatch<SetStateAction<string>>;
  setRegionSuggests: Dispatch<SetStateAction<RegionSuggestItem[]>>;
  setSuggestOpen: Dispatch<SetStateAction<boolean>>;
  setIssuer: Dispatch<SetStateAction<string>>;
  loadContracts: () => Promise<void>;
  handleFetchContracts: () => Promise<void>;
  handleFillItems: () => Promise<void>;
  handleCancelTask: () => Promise<void>;
}

export const ContractToolbar: React.FC<ContractToolbarProps> = ({
  currentHubName,
  regionLabel,
  regionQuery,
  regionSuggests,
  suggestOpen,
  regionBoxRef,
  issuer,
  busy,
  setRegionId,
  setRegionLabel,
  setRegionQuery,
  setRegionSuggests,
  setSuggestOpen,
  setIssuer,
  loadContracts,
  handleFetchContracts,
  handleFillItems,
  handleCancelTask,
}) => {
  const { t } = useTranslation();

  return (
    <div className="flex items-center gap-2 px-3 pt-2 pb-1 shrink-0 flex-wrap text-[12px]">
      <span>{t("contract.toolbar.regionLabel")}</span>
      <select
        aria-label={t("contract.toolbar.commonRegions")}
        value={currentHubName}
        onChange={(e) => {
          const hub = e.target.value;
          if (!hub) {
            setRegionId(0);
            setRegionLabel(t("contract.region.all"));
            return;
          }
          const id = HUB_REGION_IDS[hub];
          if (id) {
            setRegionId(id);
            setRegionLabel(hub);
          }
        }}
        className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] w-[140px]"
      >
        <option value="">{t("contract.region.all")}</option>
        {TRADE_HUBS.map((h) => (
          <option key={h.name} value={h.name}>
            {t(HUB_LABEL_KEYS[h.name])}
          </option>
        ))}
      </select>

      {/* 全宇宙星域模糊搜索 */}
      <div ref={regionBoxRef} className="relative w-[220px]">
        <RhineSearchField
          value={regionQuery}
          onChange={(v) => {
            setRegionQuery(v);
            if (!v.trim()) setSuggestOpen(false);
          }}
          placeholder={t("contract.toolbar.regionPlaceholder")}
          className="w-full"
        />
        {suggestOpen && regionSuggests.length > 0 && (
          <div className="absolute left-0 top-full mt-0.5 z-50 w-[280px] max-h-[280px] overflow-y-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl py-1">
            {regionSuggests.map((s) => (
              <button
                key={s.region_id}
                type="button"
                onClick={() => {
                  setRegionId(s.region_id);
                  setRegionLabel(s.name);
                  setRegionQuery("");
                  setRegionSuggests([]);
                  setSuggestOpen(false);
                }}
                className="w-full text-left px-2.5 py-1.5 text-[12px] hover:bg-[var(--bg-hover)] truncate cursor-pointer"
              >
                {s.name} <span className="text-[var(--text-secondary)]">({s.en_name})</span>
              </button>
            ))}
          </div>
        )}
      </div>

      <span className="text-[var(--text-secondary)]">
        {t("contract.toolbar.currentRegion", { region: regionLabel })}
      </span>

      <span className="ml-1">{t("contract.toolbar.issuer")}</span>
      <RhineSearchField
        value={issuer}
        onChange={setIssuer}
        onSubmit={() => void loadContracts()}
        placeholder={t("contract.toolbar.issuerPlaceholder")}
        className="w-[168px]"
      />

      <div className="flex-1" />

      <RhineButton variant="primary" disabled={busy} onClick={() => void handleFetchContracts()}>
        {t("contract.toolbar.fetch")}
      </RhineButton>
      <RhineButton disabled={busy} onClick={() => void handleFillItems()}>
        {t("contract.toolbar.fillItems")}
      </RhineButton>
      {busy && (
        <RhineButton variant="danger" onClick={() => void handleCancelTask()}>
          {t("contract.toolbar.stop")}
        </RhineButton>
      )}
    </div>
  );
};
