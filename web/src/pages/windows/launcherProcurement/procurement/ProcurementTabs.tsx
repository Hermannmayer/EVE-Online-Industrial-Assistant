/**
 * ProcurementWindow 的 3 栏采购页签：挂买单、拖卖单、缺蓝图与分组复制。
 */

import React from "react";
import { RhineButton } from "../../../../components/ui/RhineControls";
import { fmtIsk } from "../../../../lib/api";
import type { MissingBlueprintRow, ProcurementRow } from "../types";

export interface ProcurementTabsProps {
  procTab: "buy" | "sell" | "blueprints";
  setProcTab: React.Dispatch<React.SetStateAction<"buy" | "sell" | "blueprints">>;
  buyOrderRows: ProcurementRow[];
  sellOrderRows: ProcurementRow[];
  missingBlueprints: MissingBlueprintRow[];
  buyOrderTotal: number;
  sellOrderTotal: number;
  copyGroup: (rows: ProcurementRow[], label: string) => Promise<void>;
}

export const ProcurementTabs: React.FC<ProcurementTabsProps> = ({
  procTab,
  setProcTab,
  buyOrderRows,
  sellOrderRows,
  missingBlueprints,
  buyOrderTotal,
  sellOrderTotal,
  copyGroup,
}) => {
  return (
    <div className="flex items-center gap-1.5 shrink-0 px-0.5 text-[11px]">
      <RhineButton
        size="compact"
        variant={procTab === "buy" ? "primary" : "default"}
        onClick={() => setProcTab("buy")}
      >
        挂买单 ({buyOrderRows.length} · {fmtIsk(buyOrderTotal, 2)})
      </RhineButton>
      <RhineButton
        size="compact"
        variant={procTab === "sell" ? "primary" : "default"}
        onClick={() => setProcTab("sell")}
      >
        拖卖单 ({sellOrderRows.length} · {fmtIsk(sellOrderTotal, 2)})
      </RhineButton>
      <RhineButton
        size="compact"
        variant={procTab === "blueprints" ? "primary" : "default"}
        onClick={() => setProcTab("blueprints")}
      >
        缺蓝图 ({missingBlueprints.length})
      </RhineButton>
      <div className="flex-1" />
      {procTab === "buy" && (
        <RhineButton size="compact" icon="copy" onClick={() => void copyGroup(buyOrderRows, "买单清单")}>
          复制买单清单
        </RhineButton>
      )}
      {procTab === "sell" && (
        <RhineButton size="compact" icon="copy" onClick={() => void copyGroup(sellOrderRows, "卖单 Multibuy")}>
          复制 Multibuy
        </RhineButton>
      )}
    </div>
  );
};
