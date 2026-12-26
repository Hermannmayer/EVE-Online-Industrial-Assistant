/**
 * ProcurementWindow 的两行工具栏：价格类型/来源、置顶、刷新复制、仓库导入与 AI 优化。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton, WindowPinButton } from "../../../../components/ui/RhineControls";
import { dispatchAskAiFromToolWindow } from "../../../../lib/desktop";
import { fmtNum } from "../../../../lib/api";
import type { HangarOption } from "../types";

export interface ProcurementToolbarProps {
  priceType: "tiered" | "sell" | "buy";
  setPriceType: React.Dispatch<React.SetStateAction<"tiered" | "sell" | "buy">>;
  hub: string;
  setHub: React.Dispatch<React.SetStateAction<string>>;
  onTop: boolean;
  toggleOnTop: () => Promise<void>;
  loadData: (resetLocal?: boolean) => void;
  copyAll: () => Promise<void>;
  hangars: HangarOption[];
  targetHangarId: number;
  setTargetHangarId: React.Dispatch<React.SetStateAction<number>>;
  setIncImportOpen: React.Dispatch<React.SetStateAction<boolean>>;
  openWalletImport: () => Promise<void>;
  needBuyCount: number;
  totalBuyVol: number;
  openCompleteAllDialog: () => Promise<void>;
  completeAllText?: string;
}

export const ProcurementToolbar: React.FC<ProcurementToolbarProps> = ({
  priceType,
  setPriceType,
  hub,
  setHub,
  onTop,
  toggleOnTop,
  loadData,
  copyAll,
  hangars,
  targetHangarId,
  setTargetHangarId,
  setIncImportOpen,
  openWalletImport,
  needBuyCount,
  totalBuyVol,
  openCompleteAllDialog,
  completeAllText,
}) => {
  const { t } = useTranslation();
  return (
    <>
      {/* 工具栏第一行：价格类型 + 来源 + 置顶 */}
      <div className="flex items-center gap-2 shrink-0 text-[12px]">
        <img src="/assets/app.png" alt="" className="w-4 h-4 object-contain shrink-0" draggable={false} />
        <span className="text-[var(--text-secondary)]">{t("windows.procurement.toolbar.priceType")}</span>
        <select
          value={priceType}
          onChange={(e) => setPriceType(e.target.value as "tiered" | "sell" | "buy")}
          className="h-7 w-[92px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[11px]"
        >
          <option value="tiered">{t("windows.common.priceModeTiered")}</option>
          <option value="sell">{t("windows.common.allSell")}</option>
          <option value="buy">{t("windows.common.allBuy")}</option>
        </select>
        <span className="text-[var(--text-secondary)]">{t("windows.procurement.toolbar.source")}</span>
        <select
          value={hub}
          onChange={(e) => setHub(e.target.value)}
          className="h-7 w-[92px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[11px]"
        >
          {["Jita", "Amarr", "Dodixie", "Rens", "Hek"].map((h) => (
            <option key={h} value={h}>
              {h}
            </option>
          ))}
        </select>
        <div className="flex-1" />
        <WindowPinButton pinned={onTop} onToggle={() => void toggleOnTop()} />
      </div>

      {/* 工具栏第二行（Flow 自动折行） */}
      <div className="flex flex-wrap items-center gap-1.5 shrink-0">
        <RhineButton size="compact" icon="arrows-clockwise" onClick={() => loadData(true)}>
          {t("windows.common.recalculate")}
        </RhineButton>
        <RhineButton size="compact" icon="copy" onClick={() => void copyAll()}>
          {t("windows.procurement.toolbar.copyToClipboard")}
        </RhineButton>
        {hangars.length > 0 && (
          <select
            value={targetHangarId}
            onChange={(e) => setTargetHangarId(Number(e.target.value))}
            className="h-6 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 text-[11px] max-w-[120px]"
          >
            {hangars.map((h) => (
              <option key={h.id} value={h.id}>
                {h.name}
              </option>
            ))}
          </select>
        )}
        <RhineButton
          size="compact"
          onClick={() => setIncImportOpen(true)}
          title={t("windows.procurement.toolbar.addToHangarTitle")}
        >
          {t("windows.procurement.toolbar.addToHangar")}
        </RhineButton>
        <RhineButton
          size="compact"
          onClick={() => void openWalletImport()}
          title={t("windows.procurement.toolbar.walletPasteTitle")}
        >
          {t("windows.procurement.toolbar.walletPaste")}
        </RhineButton>
        <RhineButton
          size="compact"
          icon="star"
          onClick={() =>
            dispatchAskAiFromToolWindow(
              `请帮我优化采购清单（采购中心 ${hub}，价格口径 ${priceType}，需采购 ${needBuyCount} 项，估重 ${fmtNum(
                totalBuyVol,
                1
              )} m³），结合体积与价格波动给出分批采购、挂单与跨区拿货建议。`
            )
          }
        >
          {t("windows.procurement.toolbar.aiOptimize")}
        </RhineButton>
        {completeAllText && (
          <RhineButton size="compact" variant="primary" onClick={() => void openCompleteAllDialog()}>
            {completeAllText}
          </RhineButton>
        )}
      </div>
    </>
  );
};
