/**
 * EsiJobsReconcileBar 回归测试：P0-09 军团计数/徽章、个人/军团筛选切换与只读差异提示。
 */

import React from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { EsiJobsReconcileBar, type EsiJobsResp } from "../EsiJobsReconcileBar";

const SAMPLE_DATA: EsiJobsResp = {
  ok: true,
  summary: { total: 2, personal: 1, corp: 1, ready: 1, active: 1 },
  jobs: [
    {
      job_id: 101,
      source: "personal",
      character_name: "Pilot A",
      product_name: "Rifter",
      status: "active",
      progress_pct: 40,
      remaining_text: "2h",
    },
    {
      job_id: 202,
      source: "corp",
      character_name: "Corp Factory",
      product_name: "Hurricane",
      status: "ready",
      progress_pct: 100,
    },
  ],
  reconcile_diffs: [
    {
      job_id: 202,
      severity: "warning",
      title: "Hurricane 轮次差异",
      message: "ESI 实盘 5 轮，本地计划 3 轮",
    },
  ],
};

describe("EsiJobsReconcileBar", () => {
  it("P0-09: 展示个人/军团汇总与徽章，支持筛选切换且标注仅只读对账", () => {
    render(
      <EsiJobsReconcileBar
        open={true}
        loading={false}
        error={null}
        data={SAMPLE_DATA}
        onRefresh={vi.fn()}
        onClose={vi.fn()}
      />
    );

    expect(screen.getByText("industry.esiReconcile.summary")).toBeInTheDocument();
    expect(screen.getByText("industry.esiReconcile.readOnlyHint")).toBeInTheDocument();
    expect(screen.getByText("Hurricane 轮次差异")).toBeInTheDocument();
    expect(screen.getByText("Rifter")).toBeInTheDocument();
    expect(screen.getByText("Hurricane")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "industry.esiReconcile.filterCorp" }));
    expect(screen.queryByText("Rifter")).not.toBeInTheDocument();
    expect(screen.getByText("Hurricane")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "industry.esiReconcile.filterPersonal" }));
    expect(screen.getByText("Rifter")).toBeInTheDocument();
    expect(screen.queryByText("Hurricane")).not.toBeInTheDocument();
  });
});
