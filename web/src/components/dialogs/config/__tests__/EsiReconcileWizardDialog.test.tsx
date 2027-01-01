import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { EsiReconcileWizardDialog } from "../EsiReconcileWizardDialog";

const apiGetMock = vi.fn();
const apiSendMock = vi.fn();

vi.mock("../../../../lib/api", () => ({
  apiGet: (...args: unknown[]) => apiGetMock(...args),
  apiSend: (...args: unknown[]) => apiSendMock(...args),
}));

vi.mock("react-i18next", () => ({
  initReactI18next: { type: "3rdParty", init: () => undefined },
  useTranslation: () => ({
    t: (key: string, params?: Record<string, unknown>) =>
      params ? `${key}:${JSON.stringify(params)}` : key,
  }),
}));

vi.mock("../../../ui/RhineDialog", () => ({
  RhineDialog: ({
    open,
    children,
    footer,
  }: {
    open: boolean;
    children: React.ReactNode;
    footer?: React.ReactNode;
  }) =>
    open ? (
      <div data-testid="dialog">
        {children}
        <div>{footer}</div>
      </div>
    ) : null,
}));

const sampleReport = {
  ok: true,
  esi_configured: true,
  issue_count: 4,
  characters: {
    already_linked: [],
    auto_matchable: [{ local_name: "Meyer", esi_character_id: 1001, esi_name: "meyer" }],
    unlinked_local: [],
    unlinked_esi: [],
    auto_matchable_count: 1,
    unlinked_local_count: 0,
    unlinked_esi_count: 0,
  },
  manual_hangars: {
    esi_bound_count: 1,
    manual_with_stock_count: 1,
    items: [{ hangar_id: 1, name: "Manual", item_count: 10, cost_item_count: 5 }],
  },
  duplicate_blueprints: {
    duplicate_count: 2,
    pairs: [],
  },
  industry_plans: {
    unbound_active_plans: 1,
    pending_started_count: 1,
  },
  ledger_costs: {
    local_cost_item_count: 5,
    opening_lots_count: 0,
    local_plan_lots_count: 2,
  },
};

describe("EsiReconcileWizardDialog", () => {
  beforeEach(() => {
    apiGetMock.mockReset();
    apiSendMock.mockReset();
    apiGetMock.mockResolvedValue(sampleReport);
    apiSendMock.mockResolvedValue({ ok: true, updated_count: 1, merged: 2, imported: 5, removed: 5 });
  });

  it("loads health report and triggers auto-align, blueprint merge, and opening cost import", async () => {
    const onReconciled = vi.fn();
    render(
      <EsiReconcileWizardDialog open onOpenChange={() => undefined} onReconciled={onReconciled} />
    );

    await waitFor(() => {
      expect(screen.getByTestId("esi-reconcile-wizard")).toBeTruthy();
    });
    expect(apiGetMock).toHaveBeenCalledWith("/api/system/esi/reconcile/health");

    fireEvent.click(screen.getByText("esiReconcile.chars.autoBtn"));
    await waitFor(() => {
      expect(apiSendMock).toHaveBeenCalledWith(
        "POST",
        "/api/system/esi/reconcile/align-characters",
        { auto_match: true }
      );
    });

    fireEvent.click(screen.getByText("esiReconcile.blueprints.mergeBtn"));
    await waitFor(() => {
      expect(apiSendMock).toHaveBeenCalledWith(
        "POST",
        "/api/inventory/blueprints/dedup-merge",
        { dry_run: false }
      );
    });

    fireEvent.click(screen.getByText("esiReconcile.costs.importBtn"));
    await waitFor(() => {
      expect(apiSendMock).toHaveBeenCalledWith(
        "POST",
        "/api/system/esi/reconcile/import-opening-costs",
        {}
      );
    });
    expect(onReconciled).toHaveBeenCalledTimes(3);
  });

  it("allows clearing imported opening costs when opening_lots_count > 0", async () => {
    apiGetMock.mockResolvedValue({
      ...sampleReport,
      ledger_costs: { ...sampleReport.ledger_costs, opening_lots_count: 5 },
    });
    render(<EsiReconcileWizardDialog open onOpenChange={() => undefined} />);

    await waitFor(() => {
      expect(screen.getByText("esiReconcile.costs.clearBtn")).toBeTruthy();
    });
    fireEvent.click(screen.getByText("esiReconcile.costs.clearBtn"));
    await waitFor(() => {
      expect(apiSendMock).toHaveBeenCalledWith("DELETE", "/api/system/esi/reconcile/opening-costs");
    });
  });
});
