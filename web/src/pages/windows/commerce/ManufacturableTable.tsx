/**
 * ManufacturableWorkspace — 可制造物品浏览器的左树+右 12 列评分表与底部状态栏。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineSplitView } from "../../../components/ui/RhineControls";
import { RhineDataTable } from "../../../components/table/RhineDataTable";
import { CompareItemsDialog, ScoreParamsDialog } from "../../../components/dialogs/AdvancedDialogs";
import { MarketAdviceDialog } from "../../../components/dialogs/ExtendedDialogs";
import { MfgAddPlanDialog, MfgBatchAddPlanDialog, MfgBreakdownDialog, MfgMaterialsDialog } from "./MfgDialogs";
import { MfgTreePanel } from "./MfgTreePanel";
import type { MfgAddPlanTarget, MfgAdviceTarget, MfgBatchAddPlanTarget, MfgMaterialsTarget, MfgRow, MfgTreeRow } from "./types";

export interface ManufacturableWorkspaceProps {
  loading: boolean;
  rows: MfgRow[];
  columns: React.ComponentProps<typeof RhineDataTable<MfgRow>>["columns"];
  visibleTreeRows: MfgTreeRow[];
  selectedTreeId: number | null;
  emptyText: string;
  statusText: string;
  limit: number;
  totalMatched: number;
  onClearTree: () => void;
  onSelectTree: (id: number, name: string) => void;
  onToggleExpand: (id: number) => void;
  onRowDoubleClick: (row: MfgRow) => void;
  getContextMenu: React.ComponentProps<typeof RhineDataTable<MfgRow>>["getContextMenu"];
  onLoadAll: () => void;
}

export const ManufacturableWorkspace: React.FC<ManufacturableWorkspaceProps> = ({
  loading,
  rows,
  columns,
  visibleTreeRows,
  selectedTreeId,
  emptyText,
  statusText,
  limit,
  totalMatched,
  onClearTree,
  onSelectTree,
  onToggleExpand,
  onRowDoubleClick,
  getContextMenu,
  onLoadAll,
}) => {
  const { t } = useTranslation();

  return (
    <>
      <div className="w-full h-[3px] shrink-0 bg-[var(--bg-surface)] overflow-hidden">
        {loading && <div className="w-1/2 h-full bg-[var(--primary)] animate-pulse" />}
      </div>

      <div className="flex-1 min-h-0">
        <RhineSplitView
          direction="horizontal"
          initialRatio={0.14}
          minFirstPx={120}
          maxFirstPx={280}
          persistKey="mfg_browser_split"
          first={
            <MfgTreePanel
              nodes={visibleTreeRows}
              selectedId={selectedTreeId}
              onClear={onClearTree}
              onSelect={onSelectTree}
              onToggleExpand={onToggleExpand}
            />
          }
          second={
            <div className="w-full h-full border border-[var(--border)] bg-[var(--bg-dark)] overflow-hidden">
              <RhineDataTable
                data={rows}
                columns={columns}
                persistKey="win_manufacturable_v4"
                rowHeight={26}
                getRowId={(r) => String(r.type_id)}
                emptyText={emptyText}
                onRowDoubleClick={onRowDoubleClick}
                getContextMenu={getContextMenu}
              />
            </div>
          }
        />
      </div>

      <div className="h-[20px] shrink-0 px-2 flex items-center justify-end gap-2 text-[11px] text-[var(--text-secondary)]">
        <span className="truncate">{statusText}</span>
        {!loading && limit > 0 && totalMatched > rows.length && (
          <button
            type="button"
            onClick={onLoadAll}
            className="shrink-0 text-[var(--primary)] hover:underline cursor-pointer"
          >
            {t("windows.commerce.mfg.status.loadAll", { total: totalMatched })}
          </button>
        )}
      </div>
    </>
  );
};

export interface ManufacturableDialogsProps {
  scoreParamsOpen: boolean;
  onScoreParamsOpenChange: (open: boolean) => void;
  onScoreParamsSaved: () => void;
  compareOpen: boolean;
  onCompareOpenChange: (open: boolean) => void;
  adviceTarget: MfgAdviceTarget | null;
  onCloseAdvice: () => void;
  onAskAi: (prompt: string) => void;
  hub: string;
  breakdownTarget: MfgRow | null;
  onCloseBreakdown: () => void;
  materialsTarget: MfgMaterialsTarget | null;
  bpMe: number;
  onCloseMaterials: () => void;
  addPlanTarget: MfgAddPlanTarget | null;
  onChangeAddPlan: (t: MfgAddPlanTarget | null) => void;
  onCloseAddPlan: () => void;
  onSubmitAddPlan: () => void;
  batchAddTarget: MfgBatchAddPlanTarget | null;
  batchSubmitting: boolean;
  onChangeBatchAdd: (t: MfgBatchAddPlanTarget | null) => void;
  onCloseBatchAdd: () => void;
  onSubmitBatchAdd: () => void;
}

export const ManufacturableDialogsHost: React.FC<ManufacturableDialogsProps> = (p) => (
  <>
    <ScoreParamsDialog open={p.scoreParamsOpen} onOpenChange={p.onScoreParamsOpenChange} onSaved={p.onScoreParamsSaved} />
    <CompareItemsDialog open={p.compareOpen} onOpenChange={p.onCompareOpenChange} />
    <MarketAdviceDialog
      open={Boolean(p.adviceTarget)}
      onOpenChange={(o) => { if (!o) p.onCloseAdvice(); }}
      onAskAi={p.onAskAi}
      typeId={p.adviceTarget?.typeId ?? 0}
      itemName={p.adviceTarget?.name ?? ""}
      region={p.hub}
    />
    <MfgBreakdownDialog target={p.breakdownTarget} onClose={p.onCloseBreakdown} />
    <MfgMaterialsDialog target={p.materialsTarget} bpMe={p.bpMe} hub={p.hub} onClose={p.onCloseMaterials} />
    <MfgAddPlanDialog target={p.addPlanTarget} onChange={p.onChangeAddPlan} onClose={p.onCloseAddPlan} onSubmit={p.onSubmitAddPlan} />
    <MfgBatchAddPlanDialog
      target={p.batchAddTarget}
      submitting={p.batchSubmitting}
      onChange={p.onChangeBatchAdd}
      onClose={p.onCloseBatchAdd}
      onSubmit={p.onSubmitBatchAdd}
    />
  </>
);
