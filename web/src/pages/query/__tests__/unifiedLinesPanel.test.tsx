/** UnifiedLinesPanel 同类折叠聚合、搜索过滤与来源筛选回归测试。 */

import React from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import type { TFunction } from "i18next";

const STABLE_T = ((key: string, opts?: Record<string, unknown>) => {
  if (opts && "lines" in opts && "runs" in opts) return `${opts.lines}L/${opts.runs}R`;
  return key;
}) as unknown as TFunction;

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: STABLE_T,
    i18n: { language: "zh-CN", resolvedLanguage: "zh-CN", changeLanguage: vi.fn(), t: STABLE_T },
  }),
  initReactI18next: { type: "3rdParty", init: () => {} },
  Trans: ({ children }: { children: unknown }) => children,
}));

import { UnifiedLinesPanel, type UnifiedLineGroup } from "../components/UnifiedLinesPanel";

describe("UnifiedLinesPanel", () => {
  const sampleGroups: UnifiedLineGroup[] = [
    {
      group_key: "1234:1",
      product_type_id: 1234,
      product_name: "Focused Medium Pulse Laser II",
      activity_id: 1,
      activity_label: "Manufacturing",
      line_count: 6,
      total_runs: 120,
      ready_count: 0,
      active_count: 6,
      planned_count: 0,
      personal_count: 0,
      corp_count: 6,
      earliest_remaining_text: "11h 58m",
      latest_remaining_text: "11h 59m",
      progress_pct: 25,
      binding_status: "esi_only",
      action_needed: "claim_plan",
      plan_ids: [],
      items: [
        {
          kind: "esi_job",
          job_id: 101,
          source: "corp",
          owner: "Meyer Hermann",
          runs: 20,
          status: "active",
          progress_pct: 25,
          remaining_text: "11h 58m",
        },
      ],
    },
    {
      group_key: "5678:1",
      product_type_id: 5678,
      product_name: "Rifter",
      activity_id: 1,
      activity_label: "Manufacturing",
      line_count: 2,
      total_runs: 10,
      ready_count: 2,
      active_count: 0,
      planned_count: 0,
      personal_count: 2,
      corp_count: 0,
      earliest_remaining_text: "Ready",
      latest_remaining_text: "Ready",
      progress_pct: 100,
      binding_status: "bound",
      action_needed: "confirm_complete",
      plan_ids: [42],
      items: [],
    },
  ];

  it("同类产线默认折叠展示总量，点击展开单条明细并支持搜索与状态筛选", () => {
    render(
      <UnifiedLinesPanel
        groups={sampleGroups}
        loading={false}
        error={null}
        diffCount={1}
        onRefresh={vi.fn()}
      />
    );

    expect(screen.getByText("6L/120R")).toBeTruthy();
    expect(screen.queryByText(/Meyer Hermann/)).toBeNull();

    const headerBtn = screen.getByText(/Focused Medium Pulse Laser II/).closest("button");
    expect(headerBtn).toBeTruthy();
    fireEvent.click(headerBtn!);
    expect(screen.getByText(/Meyer Hermann/)).toBeTruthy();
    expect(screen.getByText("query.occupancy.claimPlan")).toBeTruthy();

    fireEvent.click(screen.getByText("query.occupancy.filterReady"));
    expect(screen.queryByText(/Focused Medium Pulse Laser II/)).toBeNull();
    expect(screen.getByText(/Rifter/)).toBeTruthy();

    fireEvent.click(screen.getByText("query.occupancy.filterAll"));
    fireEvent.change(screen.getByPlaceholderText("query.occupancy.searchPlaceholder"), {
      target: { value: "Meyer" },
    });
    expect(screen.getByText(/Focused Medium Pulse Laser II/)).toBeTruthy();
    expect(screen.queryByText(/Rifter/)).toBeNull();
  });

  it("他团员组默认不混入本人列表，切换筛选芯片可见且不显示生成计划按钮；支持展开归属面板", () => {
    const withOther: UnifiedLineGroup[] = [
      ...sampleGroups,
      {
        group_key: "9999:1",
        product_type_id: 9999,
        product_name: "Stranger Carrier",
        activity_id: 1,
        activity_label: "Manufacturing",
        line_count: 0,
        total_runs: 0,
        ready_count: 0,
        active_count: 0,
        planned_count: 0,
        personal_count: 0,
        corp_count: 0,
        other_member_count: 2,
        is_other_member: true,
        progress_pct: 0,
        binding_status: "other_member",
        action_needed: "claim_plan",
        plan_ids: [],
        items: [],
      },
    ];
    render(
      <UnifiedLinesPanel
        groups={withOther}
        loading={false}
        error={null}
        diffCount={0}
        ownershipConfig={{ mode: "self_only", installer_bindings: {} }}
        installers={[{ installer_id: 777, installer_name: "CorpAlt", is_mine: false, matched_local_char: "", job_count: 2 }]}
        localCharNames={["MainChar"]}
        onRefresh={vi.fn()}
      />
    );

    expect(screen.queryByText(/Stranger Carrier/)).toBeNull();
    fireEvent.click(screen.getByText("query.occupancy.filterOtherMember"));
    expect(screen.getByText(/Stranger Carrier/)).toBeTruthy();
    fireEvent.click(screen.getByText(/Stranger Carrier/).closest("button")!);
    expect(screen.queryByText("query.occupancy.claimPlan")).toBeNull();

    fireEvent.click(screen.getByText("query.occupancy.ownershipToggle"));
    expect(screen.getByText("query.occupancy.modeSoloCorp")).toBeTruthy();
    expect(screen.getByText(/CorpAlt/)).toBeTruthy();
  });

  it("runs_mismatch 差异卡片显示按实开校准按钮并发送 calibrate-plan 请求", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ ok: true, plan_id: 42, total_runs: 12 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    );
    const onRefresh = vi.fn();
    render(
      <UnifiedLinesPanel
        groups={sampleGroups}
        loading={false}
        error={null}
        diffCount={1}
        reconcileDiffs={[
          {
            kind: "runs_mismatch",
            diff_key: "runs_mismatch:42:301",
            plan_ids: [42],
            job_ids: [301],
            planned_runs: 10,
            esi_runs: 12,
            message: "实开 12/10 轮",
          },
        ]}
        onRefresh={onRefresh}
      />
    );

    const diffToggle = screen.getByText("query.occupancy.diffHint").closest("button");
    expect(diffToggle).toBeTruthy();
    fireEvent.click(diffToggle!);
    const calBtn = screen.getByRole("button", { name: "query.occupancy.diffActionCalibrate" });
    fireEvent.click(calBtn);

    await vi.waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledWith(
        expect.stringContaining("/api/industry/esi-jobs/calibrate-plan"),
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({ plan_id: 42 }),
        })
      );
      expect(onRefresh).toHaveBeenCalled();
    });
    fetchSpy.mockRestore();
  });
});
