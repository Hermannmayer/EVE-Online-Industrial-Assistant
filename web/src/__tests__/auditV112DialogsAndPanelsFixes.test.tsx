/**
 * v1.1.2 审计前端修复回归测试（二）：
 * IndustryPage ESI 核对开关纯净性与竞态守卫、EsiImportDialog 可见集合收敛、
 * BpoNpcSellerModal 失败保底与错误提示、EsiDiscoverHangarsDialog 互斥禁选与保留错误弹窗、
 * UnifiedLinesPanel 认领 Toast 模板参数补齐。
 */

import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { EsiImportDialog } from "../pages/storage/components/EsiImportDialog";
import { BpoNpcQuickButton } from "../pages/query/components/BpoNpcSellerModal";
import { EsiDiscoverHangarsDialog } from "../components/dialogs/config/EsiDiscoverHangarsDialog";
import { UnifiedLinesPanel } from "../pages/query/components/UnifiedLinesPanel";
import { IndustryPage } from "../pages/industry/IndustryPage";
import { appQueryClient } from "../lib/queryClient";
import { useShellStore } from "../stores/useShellStore";
import { resetShellStore } from "../test/helpers";

const stableT = (key: string, opts?: Record<string, unknown>) => {
  if (key === "query.occupancy.claimSuccess") {
    return `已创建本地计划 #${opts && "id" in opts ? String(opts.id) : "{{id}}"}`;
  }
  if (!opts) return key;
  return `${key}:${JSON.stringify(opts)}`;
};
const stableI18n = {
  language: "zh-CN",
  resolvedLanguage: "zh-CN",
  changeLanguage: vi.fn(),
  t: stableT,
};

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: stableT, i18n: stableI18n }),
  initReactI18next: { type: "3rdParty", init: () => {} },
  Trans: ({ children }: { children: unknown }) => children,
}));

const apiGetMock = vi.fn();
const apiSendMock = vi.fn();
const apiFetchMock = vi.fn();

vi.mock("../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../lib/api")>("../lib/api");
  return {
    ...actual,
    apiGet: (...args: unknown[]) => apiGetMock(...args),
    apiSend: (...args: unknown[]) => apiSendMock(...args),
    apiFetch: (...args: unknown[]) => apiFetchMock(...args),
  };
});

vi.mock("../components/table/RhineDataTable", () => ({
  RhineDataTable: ({ data }: { data: Array<{ station_name?: string }> }) => (
    <div data-testid="mock-npc-table">{data.map((d) => d.station_name).join(",")}</div>
  ),
}));

vi.mock("../pages/industry/hooks/useIndustryPlans", () => ({
  useIndustryPlans: () => ({
    plans: [],
    totalPlans: 0,
    stats: {},
    bpAuditSummary: null,
    slotSummary: null,
    statusFilter: "all",
    setStatusFilter: vi.fn(),
    categoryFilter: "all",
    setCategoryFilter: vi.fn(),
    loadPlans: vi.fn(),
    loadBlueprintAuditSummary: vi.fn(),
  }),
}));
vi.mock("../pages/industry/hooks/useIndustryGantt", () => ({
  useIndustryGantt: () => ({ ganttData: null, ganttPxPerHour: 12, setGanttPxPerHour: vi.fn(), loadGantt: vi.fn() }),
}));
vi.mock("../pages/industry/hooks/useIndustryStartable", () => ({
  useIndustryStartable: () => ({
    startableItems: [],
    startableHangarId: null,
    setStartableHangarId: vi.fn(),
    hangars: [],
    startableActivity: "all",
    setStartableActivity: vi.fn(),
    onlyStartable: false,
    setOnlyStartable: vi.fn(),
    startableLoading: false,
    loadStartable: vi.fn(),
  }),
}));
vi.mock("../pages/industry/hooks/useIndustryPriceSettings", () => ({
  useIndustryPriceSettings: () => ({
    priceSettings: { mat_price_type: "sell" },
    updatePriceSetting: vi.fn(),
    refreshing: false,
    handleRefreshPrices: vi.fn(),
    strategyDialogOpen: false,
    setStrategyDialogOpen: vi.fn(),
    openStrategyDialog: vi.fn(),
    strategySaving: false,
    strategyDraft: {},
    setStrategyDraft: vi.fn(),
    hubs: [],
    priceTypes: [],
    buyBrokerIsManual: false,
    buyBrokerSource: "",
    buyBrokerPct: 0,
    handleSavePrices: vi.fn(),
    handleSaveStrategyDialog: vi.fn(),
    minBuyNetPct: 0,
    minBuyNetIsk: 0,
    minMakeSavePct: 0,
    minMakeSaveIsk: 0,
    targetChildHours: 24,
    bpReuseStrategy: "auto",
  }),
}));
vi.mock("../pages/industry/hooks/useIndustryDialogs", () => ({
  useIndustryDialogs: () => ({
    setSummaryKind: vi.fn(),
    setBpAuditMother: vi.fn(),
    setBpAuditOpen: vi.fn(),
    setCoverageOpen: vi.fn(),
    setCharUsageOpen: vi.fn(),
    setAddOpen: vi.fn(),
    setResearchOpen: vi.fn(),
    setCompleteTargets: vi.fn(),
    setResearchPrefill: vi.fn(),
    setCostPlanId: vi.fn(),
    setResearchCostTarget: vi.fn(),
    setStartableFillOpen: vi.fn(),
    noteTarget: null,
    noteTargets: [],
    noteDraft: "",
    setNoteDraft: vi.fn(),
    setNoteTarget: vi.fn(),
    setNoteTargets: vi.fn(),
  }),
}));
vi.mock("../pages/industry/hooks/useIndustryWorkbench", () => ({
  useIndustryWorkbench: () => ({
    workbenchPlanId: null,
    setWorkbenchPlanId: vi.fn(),
    workbenchOpen: false,
    setWorkbenchOpen: vi.fn(),
    openWorkbench: vi.fn(),
    openPlanBlueprintInline: vi.fn(),
    autoExpandBpSeq: 0,
  }),
}));
vi.mock("../pages/industry/hooks/useSystemCharacters", () => ({
  useSystemCharacters: () => ({ names: [] }),
}));
vi.mock("../pages/industry/hooks/useIndustryTable", () => ({
  useIndustryTable: () => ({
    visibleRows: [],
    visibleColumns: [],
    tableMode: "auto",
    setTableMode: vi.fn(),
    colWidths: {},
    sortCol: null,
    sortAsc: true,
    selectedIds: new Set(),
    setSelectedIds: vi.fn(),
    expandedGroups: new Set(),
    childCounts: new Map(),
    editingCell: null,
    effectiveTableMinWidth: 600,
    openHeaderMenu: vi.fn(),
    toggleSort: vi.fn(),
    startResize: vi.fn(),
    setContainerWidth: vi.fn(),
    handleRowSelect: vi.fn(),
    openContextMenu: vi.fn(),
    toggleGroupCollapse: vi.fn(),
    startCellEdit: vi.fn(),
    changeCellEdit: vi.fn(),
    cancelCellEdit: vi.fn(),
    allExpandableGroupIds: [],
    hasExpandedAny: false,
    toggleExpandAllGroups: vi.fn(),
    readyPlans: [],
    rowMenu: null,
    setRowMenu: vi.fn(),
    headerMenu: null,
    hiddenCols: new Set(),
    toggleHiddenColumn: vi.fn(),
  }),
}));
vi.mock("../pages/industry/hooks/useIndustryActions", () => ({
  useIndustryActions: () => ({
    quickQuery: "",
    setQuickQuery: vi.fn(),
    quickHits: [],
    handleSuggestBlueprints: vi.fn(),
    handleQuickAdd: vi.fn(),
    handlePasteAdd: vi.fn(),
    handleOpenStartableFill: vi.fn(),
    handleAutoBindAll: vi.fn(),
    handleAutoAssignChars: vi.fn(),
    handleBatchDecomposeMothers: vi.fn(),
    handleBatchParallel: vi.fn(),
    handleToggleMaterialsReady: vi.fn(),
    commitInlineEdit: vi.fn(),
    handlePatchPlan: vi.fn(),
    handleStatusAction: vi.fn(),
    handleFillStartable: vi.fn(),
    handleOpenMassParallel: vi.fn(),
    optimizingAll: false,
    handleOptimizeAll: vi.fn(),
  }),
}));
vi.mock("../pages/industry/hooks/useIndustryViewSync", () => ({
  useIndustryViewSync: () => {},
}));
vi.mock("../pages/industry/hooks/useIndustryRowMenu", () => ({
  useIndustryRowMenu: () => () => [],
}));
vi.mock("../pages/industry/components/IndustryPageHeader", () => ({
  IndustryPageHeader: ({ onToggleEsiReconcile }: { onToggleEsiReconcile: () => void }) => (
    <button type="button" onClick={onToggleEsiReconcile}>
      toggle-esi-reconcile
    </button>
  ),
}));
vi.mock("../pages/industry/components/IndustryPlanToolbar", () => ({
  IndustryPlanToolbar: () => null,
}));
vi.mock("../pages/industry/components/PlanTable", () => ({
  PlanTable: () => null,
}));
vi.mock("../pages/industry/components/IndustryDialogs", () => ({
  IndustryDialogs: () => null,
}));
vi.mock("../pages/industry/components/IndustryMenus", () => ({
  IndustryMenus: () => null,
}));
vi.mock("../pages/industry/components/StrategySettingsDialog", () => ({
  StrategySettingsDialog: () => null,
}));
vi.mock("../pages/industry/components/PlanNoteDialog", () => ({
  PlanNoteDialog: () => null,
}));
vi.mock("../pages/industry/components/IndustryStatusBar", () => ({
  IndustryStatusBar: () => null,
}));

describe("v1.1.2 frontend audit fixes - dialogs, modals and panels", () => {
  beforeEach(() => {
    resetShellStore();
    appQueryClient.clear();
    apiGetMock.mockReset();
    apiSendMock.mockReset();
    apiFetchMock.mockReset();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("IndustryPage 在 StrictMode 下点击展开 ESI 核对只发 1 次请求（不在 updater 内调用异步）", async () => {
    apiGetMock.mockResolvedValue({ ok: true, reconcile_diffs: [], summary: { ready: 0 } });

    render(
      <React.StrictMode>
        <IndustryPage active />
      </React.StrictMode>
    );

    await waitFor(() => {
      expect(apiGetMock).toHaveBeenCalled();
    });
    apiGetMock.mockClear();

    fireEvent.click(screen.getByText("toggle-esi-reconcile"));
    await waitFor(() => {
      expect(apiGetMock).toHaveBeenCalledTimes(1);
    });
  });

  it("EsiImportDialog 搜索过滤后仅提交可见已选分组，防止隐藏分组被误导入", async () => {
    apiGetMock.mockResolvedValue({ accounts: [{ character_id: 9001, character_name: "Pilot" }] });
    apiFetchMock.mockResolvedValue({
      ok: true,
      status: 200,
      text: async () =>
        JSON.stringify({
          ok: true,
          scope: "personal",
          kind: "items",
          char_id: 9001,
          groups: [
            {
              key: "g_jita",
              label: "Jita Hangar",
              solar_system_id: 30000142,
              solar_system_name: "Jita",
              location_id: 60003760,
              location_name: "Jita IV - Moon 4",
              location_flag: "Hangar",
              count: 10,
            },
            {
              key: "g_amarr",
              label: "Amarr Hangar",
              solar_system_id: 30002187,
              solar_system_name: "Amarr",
              location_id: 60008494,
              location_name: "Amarr VIII",
              location_flag: "Hangar",
              count: 25,
            },
          ],
        }),
    });
    apiSendMock.mockResolvedValue({ ok: true, applied: 10 });

    const onApplied = vi.fn();
    render(
      <EsiImportDialog
        open
        onOpenChange={vi.fn()}
        kind="items"
        hangars={[{ id: 1, name: "Jita Main", solar_system_id: 30000142 }]}
        defaultHangarId={1}
        onApplied={onApplied}
      />
    );

    await screen.findByText("Jita IV - Moon 4");
    expect(screen.getByText("Amarr VIII")).toBeTruthy();

    // 输入搜索词过滤只剩 Jita 分组
    const searchInput = screen.getByRole("textbox");
    fireEvent.change(searchInput, { target: { value: "Jita" } });

    await waitFor(() => {
      expect(screen.queryByText("Amarr VIII")).toBeNull();
    });

    // 点击底部提交按钮
    const buttons = screen.getAllByRole("button");
    const submitBtn = buttons[buttons.length - 1];
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(apiSendMock).toHaveBeenCalledTimes(1);
    });
    const [, url, payload] = apiSendMock.mock.calls[0];
    expect(url).toBe("/api/inventory/esi/apply");
    expect((payload as { group_keys: string[] }).group_keys).toEqual(["g_jita"]);
    expect((payload as { save_binding: boolean }).save_binding).toBe(true);
  });

  it("BpoNpcQuickButton 弹窗已打开时请求失败保留旧 data 并展示错误提示", async () => {
    const initialResp = {
      origin_system_name: "Jita",
      selected: {
        type_id: 687,
        name: "Rifter Blueprint",
        base_price: 50000,
        total_stations: 1,
        highsec_stations: 1,
        stations: [{ station_id: 60003760, station_name: "Jita IV - Moon 4" }],
      },
    };
    apiGetMock
      .mockResolvedValueOnce(initialResp) // 首次探测
      .mockResolvedValueOnce(initialResp) // 打开弹窗刷新
      .mockRejectedValueOnce(new Error("network-timeout")); // 切换高安过滤失败

    render(<BpoNpcQuickButton typeId={587} />);

    const triggerBtn = await screen.findByRole("button");
    fireEvent.click(triggerBtn);

    await waitFor(() => {
      expect(screen.getByTestId("mock-npc-table").textContent).toContain("Jita IV - Moon 4");
    });

    // 点击仅高安按钮触发失败请求
    const highsecBtn = screen.getByRole("button", { name: "monitor.lp.highsecOnly" });
    fireEvent.click(highsecBtn);

    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toContain("network-timeout");
    });
    // 弹窗和旧数据仍保留，不会瞬间消失
    expect(screen.getByTestId("mock-npc-table").textContent).toContain("Jita IV - Moon 4");
  });

  it("EsiDiscoverHangarsDialog 禁选已被其他勾选行占用的迁移目标，且后端返回 errors 时保留弹窗并展示明细", async () => {
    apiGetMock.mockResolvedValue({
      ok: true,
      char_id: 9001,
      corp_id: 98000001,
      groups: [
        {
          key: "k1",
          label: "Div1",
          solar_system_id: 30000142,
          solar_system_name: "Jita",
          location_id: 1035466617946,
          location_name: "Jita Azbel",
          location_flag: "CorpSAG1",
          division: "CorpSAG1 · Materials",
          count: 5,
        },
        {
          key: "k2",
          label: "Div2",
          solar_system_id: 30000142,
          solar_system_name: "Jita",
          location_id: 1035466617946,
          location_name: "Jita Azbel",
          location_flag: "CorpSAG2",
          division: "CorpSAG2 · Outputs",
          count: 8,
        },
      ],
    });
    apiSendMock.mockResolvedValue({
      ok: true,
      created: [],
      migrated: [],
      skipped: [],
      errors: ["CorpSAG2: duplicate binding conflict"],
    });

    const onOpenChange = vi.fn();
    const onProvisioned = vi.fn();

    render(
      <EsiDiscoverHangarsDialog
        open
        onOpenChange={onOpenChange}
        hangars={[
          { id: 10, name: "Legacy Manual 1", esi_binding: { mode: "manual" } },
          { id: 11, name: "Legacy Manual 2", esi_binding: { mode: "manual" } },
        ]}
        esiChars={[{ character_id: 9001, character_name: "Pilot" }]}
        onProvisioned={onProvisioned}
      />
    );

    await screen.findByText("CorpSAG1 · Materials");
    const checkboxes = screen.getAllByRole("checkbox");
    fireEvent.click(checkboxes[0]);
    fireEvent.click(checkboxes[1]);

    // 第 1 行选择迁移到 Legacy Manual 1 (id=10)
    const comboboxes = screen.getAllByRole("combobox");
    // comboboxes[0] 是角色选择，[1] 是第 1 行迁移下拉，[2] 是第 2 行迁移下拉
    fireEvent.click(comboboxes[1]);
    const legacy1Opts = await screen.findAllByRole("option", { name: /Legacy Manual 1/ });
    fireEvent.click(legacy1Opts[0]);

    // 打开第 2 行迁移下拉，验证 Legacy Manual 1 已被禁用
    fireEvent.click(comboboxes[2]);
    const row2Legacy1 = await screen.findByRole("option", { name: /Legacy Manual 1/ });
    expect(row2Legacy1).toBeDisabled();
    // 关闭下拉菜单并清空之前可能的回调记录
    fireEvent.click(comboboxes[2]);
    onOpenChange.mockClear();

    // 点击应用按钮提交，后端返回 errors 非空时保留弹窗并展示错误明细
    const applyBtn = screen.getByRole("button", { name: "dialogs.config.hangarSettings.discoverApplyBtn" });
    fireEvent.click(applyBtn);

    await waitFor(() => {
      expect(screen.getByText(/CorpSAG2: duplicate binding conflict/)).toBeTruthy();
    });
    expect(onProvisioned).toHaveBeenCalledTimes(1);
    expect(onOpenChange).not.toHaveBeenCalledWith(false);
  });

  it("UnifiedLinesPanel 认领本地计划 Toast 补传 plan_id，不再出现字面量 #{{id}}", async () => {
    const pushToastSpy = vi.fn();
    useShellStore.setState({ pushToast: pushToastSpy });
    apiSendMock.mockResolvedValue({ ok: true, plan_id: 42 });

    render(
      <UnifiedLinesPanel
        groups={[]}
        loading={false}
        error={null}
        diffCount={1}
        reconcileDiffs={[
          {
            kind: "unclaimed_esi_job",
            diff_key: "diff-1",
            message: "Unclaimed job",
            job_ids: [777],
          },
        ]}
        onRefresh={vi.fn()}
      />
    );

    // 展开差异面板
    const expandBtn = screen.getByRole("button", { name: /query\.occupancy\.diffHint/ });
    fireEvent.click(expandBtn);

    // 点击认领按钮
    const claimBtn = await screen.findByRole("button", { name: "query.occupancy.diffActionClaim" });
    fireEvent.click(claimBtn);

    await waitFor(() => {
      expect(pushToastSpy).toHaveBeenCalled();
    });
    const [, toastMsg] = pushToastSpy.mock.calls[0];
    expect(String(toastMsg)).toContain("42");
    expect(String(toastMsg)).not.toContain("{{id}}");
  });
});
