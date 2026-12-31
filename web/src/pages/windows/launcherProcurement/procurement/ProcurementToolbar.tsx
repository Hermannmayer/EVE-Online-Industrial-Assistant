/**
 * ProcurementWindow 的两行工具栏：价格类型/来源、置顶、刷新复制、仓库导入与 AI 优化。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton, RhineSelect } from "../../../../components/ui/RhineControls";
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
        <RhineSelect
          size="compact"
          value={priceType}
          onChange={(val) => setPriceType(val as "tiered" | "sell" | "buy")}
          options={[
            { value: "tiered", label: t("windows.common.priceModeTiered") },
            { value: "sell", label: t("windows.common.allSell") },
            { value: "buy", label: t("windows.common.allBuy") },
          ]}
          className="w-[104px]"
        />
        <span className="text-[var(--text-secondary)]">{t("windows.procurement.toolbar.source")}</span>
        <RhineSelect
          size="compact"
          value={hub}
          onChange={setHub}
          options={["Jita", "Amarr", "Dodixie", "Rens", "Hek"].map((h) => ({ value: h, label: h }))}
          className="w-[96px]"
        />
        <div className="flex-1" />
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
          <RhineSelect
            size="compact"
            value={String(targetHangarId)}
            onChange={(val) => setTargetHangarId(Number(val))}
            options={hangars.map((h) => ({ value: String(h.id), label: h.name }))}
            className="min-w-[100px] max-w-[140px]"
          />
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
              t("windows.procurement.toolbarAiPrompt", {
                hub,
                priceType,
                count: needBuyCount,
                volume: fmtNum(totalBuyVol, 1),
              })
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
