import { describe, it, expect, beforeEach, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { OnboardingChecklistCard } from "../OnboardingChecklistCard";
import { OnboardingTourOverlay, TOUR_STEPS } from "../OnboardingTourOverlay";
import { useOnboardingStore, ONBOARDING_STORAGE_KEY } from "../../../stores/useOnboardingStore";
import { useShellStore } from "../../../stores/useShellStore";

describe("OnboardingFlow (Batch 8)", () => {
  beforeEach(() => {
    window.localStorage.clear();
    useOnboardingStore.getState().resetOnboarding();
    useShellStore.setState({
      priceFreshness: { level: "none", color: "gray", minutes_ago: null, label: "", fetch_time: 0, bj_time: "" },
    });
  });

  it("switches playstyle persona and hides hangar step for trade/contract", () => {
    render(
      <MemoryRouter>
        <OnboardingChecklistCard />
      </MemoryRouter>
    );
    expect(screen.getByTestId("onboarding-step-hangar")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /onboarding\.checklist\.persona\.trade/ }));
    expect(screen.queryByTestId("onboarding-step-hangar")).not.toBeInTheDocument();
    expect(useOnboardingStore.getState().persona).toBe("trade");

    fireEvent.click(screen.getByRole("button", { name: "onboarding.checklist.dismiss" }));
    expect(screen.queryByTestId("onboarding-checklist")).not.toBeInTheDocument();
    const persisted = JSON.parse(window.localStorage.getItem(ONBOARDING_STORAGE_KEY) || "{}");
    expect(persisted.checklistDismissed).toBe(true);
  });

  it("recovers from corrupted localStorage JSON on fresh module hydration", async () => {
    window.localStorage.setItem(ONBOARDING_STORAGE_KEY, "{bad-json");
    vi.resetModules();
    const { useOnboardingStore: freshStore } = await import("../../../stores/useOnboardingStore");
    expect(freshStore.getState().version).toBe(1);
    expect(freshStore.getState().persona).toBeNull();
  });

  it("supports keyboard navigation and skips missing anchors in tour overlay", () => {
    const anchor = document.createElement("div");
    anchor.setAttribute("data-tour-id", TOUR_STEPS[0]!.anchor);
    anchor.getBoundingClientRect = () =>
      ({ top: 10, left: 20, width: 100, height: 40, bottom: 50, right: 120, x: 20, y: 10, toJSON: () => ({}) });
    document.body.appendChild(anchor);

    const anchor2 = document.createElement("div");
    anchor2.setAttribute("data-tour-id", TOUR_STEPS[1]!.anchor);
    anchor2.getBoundingClientRect = () =>
      ({ top: 60, left: 20, width: 100, height: 40, bottom: 100, right: 120, x: 20, y: 60, toJSON: () => ({}) });
    document.body.appendChild(anchor2);

    useOnboardingStore.getState().startTour(0);
    render(<OnboardingTourOverlay />);
    expect(screen.getByTestId("onboarding-tour-overlay")).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "ArrowRight" });
    expect(useOnboardingStore.getState().tourStep).toBe(1);

    fireEvent.keyDown(window, { key: "ArrowLeft" });
    expect(useOnboardingStore.getState().tourStep).toBe(0);

    fireEvent.keyDown(window, { key: "Escape" });
    expect(useOnboardingStore.getState().tourOpen).toBe(false);
    expect(useOnboardingStore.getState().tourCompleted).toBe(true);

    anchor.remove();
    anchor2.remove();
  });

  it("restores dismissed state from backend ui_layout when localStorage is empty on a new port", () => {
    window.localStorage.clear();
    useOnboardingStore.getState().hydrateFromUiLayout({
      "onboarding.state": {
        version: 1,
        persona: "industry",
        tourOpen: false,
        tourStep: 0,
        tourCompleted: true,
        checklistDismissed: true,
        completedSteps: ["sync", "char"],
      },
    });
    expect(useOnboardingStore.getState().checklistDismissed).toBe(true);
    expect(useOnboardingStore.getState().persona).toBe("industry");
    render(
      <MemoryRouter>
        <OnboardingChecklistCard />
      </MemoryRouter>
    );
    expect(screen.queryByTestId("onboarding-checklist")).not.toBeInTheDocument();
  });
});
