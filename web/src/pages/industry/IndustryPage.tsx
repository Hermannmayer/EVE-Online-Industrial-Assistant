/**
 * 工业制造主工作台 IndustryPage：组装计划表、甘特排期、可开工反查、单计划工作台与业务弹窗，
 * 对接 api/routes/industry.py 全部核心接口，逐项对齐 ui_qml/qml/pages/IndustryPage.qml。
 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../lib/api";
import { isDesktopEnv, openToolWindow } from "../../lib/desktop";
import { RhineSplitView } from "../../components/ui/RhineControls";
import { useShellStore } from "../../stores/useShellStore";
import { PlanWorkbenchDrawer } from "./PlanWorkbenchDrawer";
import { ManufacturableWindow } from "../windows/commerce/ManufacturableWindow";
import { EsiJobsReconcileBar, type EsiJobsResp } from "./components/EsiJobsReconcileBar";
import { GanttView } from "./components/GanttView";
import { IndustryDialogs } from "./components/IndustryDialogs";
import { IndustryMenus } from "./components/IndustryMenus";
import { IndustryPageHeader } from "./components/IndustryPageHeader";
import { IndustryPlanToolbar } from "./components/IndustryPlanToolbar";
import { IndustryStatusBar } from "./components/IndustryStatusBar";
import { PlanNoteDialog } from "./components/PlanNoteDialog";
import { PlanTable } from "./components/PlanTable";
import { StartableView } from "./components/StartableView";
import { StrategySettingsDialog } from "./components/StrategySettingsDialog";
import { useIndustryActions } from "./hooks/useIndustryActions";
import { useIndustryDialogs } from "./hooks/useIndustryDialogs";
import { useIndustryGantt } from "./hooks/useIndustryGantt";
import { useIndustryPlans } from "./hooks/useIndustryPlans";
import { useIndustryPriceSettings } from "./hooks/useIndustryPriceSettings";
import { useIndustryRowMenu } from "./hooks/useIndustryRowMenu";
import { useIndustryStartable } from "./hooks/useIndustryStartable";
import { useIndustryTable } from "./hooks/useIndustryTable";
import { useSystemCharacters } from "./hooks/useSystemCharacters";
import { useIndustryViewSync } from "./hooks/useIndustryViewSync";
import { useIndustryWorkbench } from "./hooks/useIndustryWorkbench";
import type { IndustryView } from "./types";

export const IndustryPage: React.FC<{ active?: boolean }> = ({ active = true }) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const askAi = useShellStore((s) => s.askAi);
  const [view, setView] = useState<IndustryView>("data");
  const mountedViewsRef = useRef<Set<IndustryView>>(new Set([view]));
  mountedViewsRef.current.add(view);
  const mountedViews = mountedViewsRef.current;
  const [moreAddOpen, setMoreAddOpen] = useState(false);
  const [batchMenuOpen, setBatchMenuOpen] = useState(false);
  const [esiReconcileOpen, setEsiReconcileOpen] = useState(false);
  const [esiJobsData, setEsiJobsData] = useState<EsiJobsResp | null>(null);
  const [esiJobsLoading, setEsiJobsLoading] = useState(false);
  const [esiJobsError, setEsiJobsError] = useState<string | null>(null);
  const [workspaceWidth, setWorkspaceWidth] = useState<number>(() =>
    typeof window !== "undefined" ? window.innerWidth : 1280
  );
  const workspaceRef = useRef<HTMLDivElement>(null);
  const esiJobsReqRef = useRef(0);

  useEffect(() => {
    return () => {
      esiJobsReqRef.current += 1;
    };
  }, []);

  useEffect(() => {
    const el = workspaceRef.current;
    if (!el) return;
    const sync = () => {
      if (el.clientWidth > 0) setWorkspaceWidth(el.clientWidth);
    };
    sync();
    if (typeof ResizeObserver !== "undefined") {
      const ro = new ResizeObserver(sync);
      ro.observe(el);
      return () => ro.disconnect();
    }
    window.addEventListener("resize", sync);
    return () => window.removeEventListener("resize", sync);
  }, []);

  const isNarrowWorkspace = workspaceWidth > 0 && workspaceWidth < 900;

  const loadEsiJobs = useCallback(async (silent = false) => {
    const reqId = ++esiJobsReqRef.current;
    if (!silent) {
      setEsiJobsLoading(true);
      setEsiJobsError(null);
    }
    try {
      const res = await apiGet<EsiJobsResp>("/api/industry/esi-jobs?scope=all");
      if (reqId !== esiJobsReqRef.current) return;
      if (res && res.ok !== false) {
        setEsiJobsData(res);
      } else if (!silent) {
        setEsiJobsError(res?.error || t("industry.esiReconcile.loadFailed"));
      }
    } catch (err) {
      if (reqId !== esiJobsReqRef.current) return;
      if (!silent) setEsiJobsError(String(err));
    } finally {
      if (!silent && reqId === esiJobsReqRef.current) setEsiJobsLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void loadEsiJobs(true);
  }, [loadEsiJobs]);

  const plansState = useIndustryPlans(pushToast);
  const gantt = useIndustryGantt(pushToast);
  const startable = useIndustryStartable(pushToast);
  const price = useIndustryPriceSettings({
    pushToast,
    loadPlans: plansState.loadPlans,
    loadGantt: gantt.loadGantt,
    view,
  });
  const dialogs = useIndustryDialogs();
  const workbench = useIndustryWorkbench(plansState.plans);
  const systemChars = useSystemCharacters();
  const table = useIndustryTable(plansState.plans, workbench.setWorkbenchPlanId);
  const actions = useIndustryActions({
    pushToast,
    loadPlans: plansState.loadPlans,
    loadBlueprintAuditSummary: plansState.loadBlueprintAuditSummary,
    loadStartable: startable.loadStartable,
    startableHangarId: startable.startableHangarId,
    startableItems: startable.startableItems,
    plans: plansState.plans,
    visibleRows: table.visibleRows,
    selectedIds: table.selectedIds,
    clearSelection: () => table.setSelectedIds(new Set()),
    editingCell: table.editingCell,
    setEditingCell: table.cancelCellEdit,
    dialogs,
  });
  useIndustryViewSync({
    active,
    view,
    loadPlans: plansState.loadPlans,
    loadGantt: gantt.loadGantt,
    loadStartable: startable.loadStartable,
  });
  const buildRowMenuItems = useIndustryRowMenu({
    toggleGroupCollapse: table.toggleGroupCollapse,
    setWorkbenchPlanId: workbench.setWorkbenchPlanId,
    pushToast,
    actions,
    dialogs,
  });

  const defaultCoverageHangarId = startable.startableHangarId || (startable.hangars[0]?.id ?? null);
  const defaultCoverageHangarName = startable.hangars.find((h) => h.id === defaultCoverageHangarId)?.name;

  const openSummary = (kind: "blueprints" | "materials" | "outputs") => {
    if (isDesktopEnv()) {
      if (kind === "blueprints") {
        void openToolWindow("summary-blueprints", "/window/summary/blueprints", t("industry.page.summaryBlueprintsTitle"), 900, 520, false);
      } else if (kind === "materials") {
        void openToolWindow("summary-materials", "/window/summary/materials", t("industry.header.materialsSummary"), 1100, 600, false);
      } else {
        void openToolWindow("summary-outputs", "/window/summary/outputs", t("industry.header.outputsSummary"), 1000, 560, false);
      }
    } else {
      dialogs.setSummaryKind(kind);
    }
  };

  return (
    <div className="flex flex-col w-full h-full bg-[var(--bg-dark)] text-[var(--text-primary)] min-h-0">
      <IndustryPageHeader
        view={view}
        onViewChange={setView}
        plansLength={plansState.plans.length}
        totalPlans={plansState.totalPlans}
        bpAuditSummary={plansState.bpAuditSummary}
        slotSummary={plansState.slotSummary}
        onOpenBlueprintList={() => openSummary("blueprints")}
        onOpenBpAuditAll={() => {
          dialogs.setBpAuditMother(null);
          dialogs.setBpAuditOpen(true);
        }}
        onOpenMaterialsSummary={() => openSummary("materials")}
        onOpenCoverage={() => {
          if (isDesktopEnv()) {
            void openToolWindow(
              `material-coverage:${defaultCoverageHangarId}`,
              `/window/material-coverage?hangarId=${defaultCoverageHangarId}&hangarName=${encodeURIComponent(defaultCoverageHangarName || "")}`,
              t("industry.page.coverageWindowTitle", {
                name: defaultCoverageHangarName || "#" + defaultCoverageHangarId,
              }),
              640,
              500,
              false
            );
          } else {
            dialogs.setCoverageOpen(true);
          }
        }}
        onOpenOutputsSummary={() => openSummary("outputs")}
        onOpenCharUsage={() => {
          if (isDesktopEnv()) {
            void openToolWindow("char-usage", "/window/char-usage", t("industry.page.charUsageTitle"), 820, 480, false);
          } else {
            dialogs.setCharUsageOpen(true);
          }
        }}
        esiReconcileOpen={esiReconcileOpen}
        onToggleEsiReconcile={() => {
          const next = !esiReconcileOpen;
          setEsiReconcileOpen(next);
          if (next) void loadEsiJobs(false);
        }}
        esiDiffCount={esiJobsData?.reconcile_diffs?.length ?? 0}
        esiReadyCount={esiJobsData?.summary?.ready ?? 0}
        openStrategyDialog={price.openStrategyDialog}
        minBuyNetPct={price.minBuyNetPct}
        minBuyNetIsk={price.minBuyNetIsk}
        minMakeSavePct={price.minMakeSavePct}
        minMakeSaveIsk={price.minMakeSaveIsk}
        targetChildHours={price.targetChildHours}
        bpReuseStrategy={price.bpReuseStrategy}
        onOpenMassParallel={actions.handleOpenMassParallel}
        optimizingAll={actions.optimizingAll}
        onOptimizeAll={actions.handleOptimizeAll}
      />

      {view === "data" && (
        <IndustryPlanToolbar
          add={{
            quickQuery: actions.quickQuery,
            onQuickQueryChange: actions.setQuickQuery,
            quickHits: actions.quickHits,
            onSuggest: actions.handleSuggestBlueprints,
            onQuickAdd: actions.handleQuickAdd,
            onPasteAdd: actions.handlePasteAdd,
            moreAddOpen,
            setMoreAddOpen,
            onOpenAddDialog: () => dialogs.setAddOpen(true),
            onOpenResearch: () => dialogs.setResearchOpen(true),
            onOpenStartableFill: actions.handleOpenStartableFill,
          }}
          filters={{
            statusFilter: plansState.statusFilter,
            onStatusFilterChange: plansState.setStatusFilter,
            categoryFilter: plansState.categoryFilter,
            onCategoryFilterChange: plansState.setCategoryFilter,
            tableMode: table.tableMode,
            onToggleTableMode: () => table.setTableMode((m) => (m === "auto" ? "full" : m === "full" ? "compact" : "auto")),
            allExpandableGroupIdsLength: table.allExpandableGroupIds.length,
            hasExpandedAny: table.hasExpandedAny,
            onToggleExpandAll: table.toggleExpandAllGroups,
            workbenchOpen: workbench.workbenchOpen,
            onToggleWorkbenchOpen: () => workbench.setWorkbenchOpen((v) => !v),
          }}
          batch={{
            refreshing: price.refreshing,
            onRefresh: () => void price.handleRefreshPrices(),
            batchMenuOpen,
            setBatchMenuOpen,
            onAutoBindAll: actions.handleAutoBindAll,
            onAutoAssignChars: actions.handleAutoAssignChars,
            onBatchDecomposeMothers: actions.handleBatchDecomposeMothers,
            onBatchParallel: actions.handleBatchParallel,
          }}
        />
      )}

      <EsiJobsReconcileBar
        open={esiReconcileOpen}
        loading={esiJobsLoading}
        error={esiJobsError}
        data={esiJobsData}
        onRefresh={() => void loadEsiJobs(false)}
        onClose={() => setEsiReconcileOpen(false)}
      />

      {/* 3. 主工作区（Keep-Alive：切回已访问视图瞬切无重挂载） */}
      <div
        ref={workspaceRef}
        className="relative flex-1 min-h-0 mx-2 mb-1.5 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] flex flex-col overflow-hidden"
      >
        {mountedViews.has("data") && (
          <div className={view === "data" ? "relative flex-1 min-h-0 flex flex-col" : "hidden"}>
            {(() => {
              const tablePane = (
                <PlanTable
                  view={{
                    visibleRows: table.visibleRows,
                    visibleColumns: table.visibleColumns,
                    tableMode: table.tableMode,
                    colWidths: table.colWidths,
                    sortCol: table.sortCol,
                    sortAsc: table.sortAsc,
                    selectedIds: table.selectedIds,
                    expandedGroups: table.expandedGroups,
                    childCounts: table.childCounts,
                    editingCell: table.editingCell,
                    effectiveTableMinWidth: table.effectiveTableMinWidth,
                    systemCharacters: systemChars.names,
                  }}
                  headerActions={{
                    onHeaderMenu: table.openHeaderMenu,
                    onToggleSort: table.toggleSort,
                    onStartResize: table.startResize,
                    onContainerWidthChange: table.setContainerWidth,
                  }}
                  rowActions={{
                    onRowSelect: table.handleRowSelect,
                    onRowContextMenu: table.openContextMenu,
                    onToggleGroup: table.toggleGroupCollapse,
                    onToggleMaterialsReady: actions.handleToggleMaterialsReady,
                    onStartEdit: table.startCellEdit,
                    onEditChange: table.changeCellEdit,
                    onEditCommit: actions.commitInlineEdit,
                    onEditCancel: table.cancelCellEdit,
                    onComplete: (p) => dialogs.setCompleteTargets([p]),
                    onOpenBlueprintInline: workbench.openPlanBlueprintInline,
                    onOpenBpAudit: (p) => {
                      dialogs.setBpAuditMother({ id: p.id, name: String(p.product_name ?? `#${p.id}`) });
                      dialogs.setBpAuditOpen(true);
                    },
                    onOpenWorkbench: workbench.openWorkbench,
                    onPatchPlan: actions.handlePatchPlan,
                  }}
                />
              );
              const workbenchNode = (
                <PlanWorkbenchDrawer
                  plan={plansState.plans.find((x) => !x._synthetic && x.id === workbench.workbenchPlanId) ?? null}
                  matPriceType={price.priceSettings.mat_price_type}
                  onChangeMatPriceType={(mode) => void price.updatePriceSetting({ mat_price_type: mode })}
                  onClose={() => workbench.setWorkbenchOpen(false)}
                  onRefreshPlans={() => plansState.loadPlans(true)}
                  onPatchPlan={async (planId, patch) => {
                    await actions.handlePatchPlan(planId, patch);
                  }}
                  onStartPlan={async (pid) => {
                    const target = plansState.plans.find((x) => !x._synthetic && x.id === pid);
                    if (target) {
                      await actions.handleStatusAction([target], "start");
                    } else {
                      await apiSend("POST", `/api/industry/plans/${pid}/status`, { action: "start" });
                      plansState.loadPlans(true);
                    }
                  }}
                  onRevertPlan={async (pid) => {
                    const target = plansState.plans.find((x) => !x._synthetic && x.id === pid);
                    if (target) {
                      await actions.handleStatusAction([target], "revert");
                    } else {
                      await apiSend("POST", `/api/industry/plans/${pid}/status`, { action: "revert" });
                      plansState.loadPlans(true);
                    }
                  }}
                  onCompletePlan={(pid) => {
                    const target = plansState.plans.find((x) => !x._synthetic && x.id === pid);
                    if (target) dialogs.setCompleteTargets([target]);
                  }}
                  autoExpandBpSeq={workbench.autoExpandBpSeq}
                  onCreatePrereq={(req) => {
                    dialogs.setResearchPrefill(req);
                    dialogs.setResearchOpen(true);
                  }}
                  onOpenCostWindow={(pid, name) => {
                    if (isDesktopEnv()) {
                      void openToolWindow(
                        `cost-breakdown:${pid}`,
                        `/window/cost-breakdown?planId=${pid}&name=${encodeURIComponent(name)}`,
                        t("industry.page.costWindowTitle", { name }),
                        1120,
                        720,
                        false
                      );
                    } else {
                      dialogs.setCostPlanId(pid);
                    }
                  }}
                  onOpenResearchWindow={(bpId, bpName) => {
                    if (isDesktopEnv()) {
                      void openToolWindow(
                        `research-cost:${bpId}`,
                        `/window/research-cost?blueprintTypeId=${bpId}&blueprintName=${encodeURIComponent(bpName)}`,
                        t("industry.page.researchWindowTitle", { name: bpName }),
                        680,
                        560,
                        false
                      );
                    } else {
                      const target = plansState.plans.find((x) => !x._synthetic && x.id === workbench.workbenchPlanId);
                      if (target) dialogs.setResearchCostTarget(target);
                    }
                  }}
                />
              );
              if (!workbench.workbenchOpen) return tablePane;
              if (isNarrowWorkspace) {
                return (
                  <>
                    {tablePane}
                    <div
                      data-testid="workbench-overlay-drawer"
                      className="absolute inset-y-0 right-0 z-30 w-[min(420px,92%)] border-l border-[var(--border)] bg-[var(--bg-surface)] shadow-2xl flex flex-col min-h-0"
                    >
                      {workbenchNode}
                    </div>
                  </>
                );
              }
              return (
                <RhineSplitView
                  direction="horizontal"
                  initialRatio={0.60}
                  minRatio={0.38}
                  maxRatio={0.68}
                  minFirstPx={380}
                  persistKey="industry_workbench_split_v1"
                  className="flex-1 min-h-0"
                  first={tablePane}
                  second={<div className="w-full h-full min-w-[320px] min-h-0 overflow-hidden">{workbenchNode}</div>}
                />
              );
            })()}
          </div>
        )}
        {mountedViews.has("gantt") && (
          <div className={view === "gantt" ? "flex-1 min-h-0 flex flex-col" : "hidden"}>
            <GanttView
              ganttData={gantt.ganttData}
              ganttPxPerHour={gantt.ganttPxPerHour}
              onPxPerHourChange={gantt.setGanttPxPerHour}
              onReload={gantt.loadGantt}
            />
          </div>
        )}
        {mountedViews.has("manufacturable") && (
          <div className={view === "manufacturable" ? "flex-1 min-h-0 flex flex-col" : "hidden"}>
            <ManufacturableWindow
              embedded
              onPlansAdded={() => plansState.loadPlans(true)}
              onAskAi={(prompt) => askAi(prompt)}
              onPopOut={() =>
                void openToolWindow(
                  "manufacturable",
                  "/window/manufacturable",
                  t("industry.toolbar.manufacturableWindowTitle"),
                  1120,
                  720,
                  true
                )
              }
            />
          </div>
        )}
        {mountedViews.has("startable") && (
          <div className={view === "startable" ? "flex-1 min-h-0 flex flex-col" : "hidden"}>
            <StartableView
              startableItems={startable.startableItems}
              startableHangarId={startable.startableHangarId}
              hangars={startable.hangars}
              startableActivity={startable.startableActivity}
              onlyStartable={startable.onlyStartable}
              startableLoading={startable.startableLoading}
              onHangarChange={(id) => {
                startable.setStartableHangarId(id);
                startable.loadStartable(id);
              }}
              onActivityChange={startable.setStartableActivity}
              onOnlyStartableChange={startable.setOnlyStartable}
              onReload={() => startable.loadStartable()}
              onOpenFill={() => dialogs.setStartableFillOpen(true)}
              onAskAi={() => askAi(t("industry.page.askAiStartable"))}
              onFillItem={(it) => void actions.handleFillStartable(it)}
            />
          </div>
        )}
      </div>

      {/* 4. 纯信息底部状态栏（所有按钮已统一收拢至顶部 2 行指挥条） */}
      {view !== "gantt" && view !== "manufacturable" && (
        <IndustryStatusBar
          stats={plansState.stats}
          readyCount={table.readyPlans.length}
          onCompleteReady={() => dialogs.setCompleteTargets(table.readyPlans)}
        />
      )}

      <IndustryMenus
        rowMenu={table.rowMenu}
        rowMenuItems={table.rowMenu ? buildRowMenuItems(table.rowMenu.row, table.rowMenu.targets) : []}
        onCloseRowMenu={() => table.setRowMenu(null)}
        headerMenu={table.headerMenu}
        hiddenCols={table.hiddenCols}
        onToggleHiddenColumn={table.toggleHiddenColumn}
      />

      <PlanNoteDialog
        open={Boolean(dialogs.noteTarget)}
        noteTarget={dialogs.noteTarget}
        noteTargets={dialogs.noteTargets}
        noteDraft={dialogs.noteDraft}
        onNoteDraftChange={dialogs.setNoteDraft}
        onClose={() => {
          dialogs.setNoteTarget(null);
          dialogs.setNoteTargets([]);
        }}
        onSave={(list) => {
          void Promise.all(list.map((it) => actions.handlePatchPlan(it.id, { notes: dialogs.noteDraft }))).then(() => {
            pushToast(
              t("industry.page.notesSaved"),
              t("industry.page.notesSavedMsg", { count: list.length }),
              "success"
            );
            dialogs.setNoteTarget(null);
            dialogs.setNoteTargets([]);
          });
        }}
      />

      <StrategySettingsDialog
        open={price.strategyDialogOpen}
        onOpenChange={price.setStrategyDialogOpen}
        strategySaving={price.strategySaving}
        strategyDraft={price.strategyDraft}
        setStrategyDraft={price.setStrategyDraft}
        hubs={price.hubs}
        priceTypes={price.priceTypes}
        buyBrokerIsManual={price.buyBrokerIsManual}
        buyBrokerSource={price.buyBrokerSource}
        buyBrokerPct={price.buyBrokerPct}
        onSavePrices={() => void price.handleSavePrices()}
        onSave={() => void price.handleSaveStrategyDialog()}
      />

      <IndustryDialogs
        dialogs={dialogs}
        startableItems={startable.startableItems}
        pushToast={pushToast}
        loadPlans={plansState.loadPlans}
        loadBlueprintAuditSummary={plansState.loadBlueprintAuditSummary}
        defaultCoverageHangarId={defaultCoverageHangarId}
        defaultCoverageHangarName={defaultCoverageHangarName}
        openPlanBlueprintInline={workbench.openPlanBlueprintInline}
      />
    </div>
  );
};
