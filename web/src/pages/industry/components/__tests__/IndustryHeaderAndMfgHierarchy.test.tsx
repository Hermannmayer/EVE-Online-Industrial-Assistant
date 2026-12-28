import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { IndustryPageHeader } from "../IndustryPageHeader";

describe("IndustryPageHeader segmented tab hierarchy & toolbar switching", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  const baseProps = {
    view: "data" as const,
    onViewChange: vi.fn(),
    plansLength: 5,
    totalPlans: 5,
    bpAuditSummary: { short_count: 2, auto_fixable_count: 1, details: [] },
    slotSummary: { running: 3, planned: 1, total: 10, overloaded: 1 },
    onOpenBlueprintList: vi.fn(),
    onOpenBpAuditAll: vi.fn(),
    onOpenMaterialsSummary: vi.fn(),
    onOpenCoverage: vi.fn(),
    onOpenOutputsSummary: vi.fn(),
    onOpenCharUsage: vi.fn(),
    openStrategyDialog: vi.fn(),
    minBuyNetPct: 5,
    minBuyNetIsk: 1_000_000,
    minMakeSavePct: 5,
    minMakeSaveIsk: 1_000_000,
    targetChildHours: 24,
    bpReuseStrategy: "slot_saver" as const,
    onOpenMassParallel: vi.fn(),
    optimizingAll: false,
    onOptimizeAll: vi.fn(),
  };

  it("renders segmented role=tab navigation, triggers callbacks, and hides L2 toolbar in manufacturable view", () => {
    const { rerender } = render(<IndustryPageHeader {...baseProps} />);
    const tabs = screen.getAllByRole("tab");
    expect(tabs).toHaveLength(4);
    expect(tabs[0]).toHaveAttribute("aria-selected", "true");
    expect(tabs[3]).toHaveAttribute("aria-selected", "false");

    const materialsBtn = screen.getByText("industry.header.materialsSummary");
    expect(materialsBtn).toBeInTheDocument();
    fireEvent.click(materialsBtn);
    expect(baseProps.onOpenMaterialsSummary).toHaveBeenCalledTimes(1);

    fireEvent.click(tabs[3]!);
    expect(baseProps.onViewChange).toHaveBeenCalledWith("manufacturable");

    rerender(<IndustryPageHeader {...baseProps} view="manufacturable" />);
    expect(screen.getAllByRole("tab")[3]).toHaveAttribute("aria-selected", "true");
    expect(screen.queryByText("industry.header.materialsSummary")).not.toBeInTheDocument();
  });
});
