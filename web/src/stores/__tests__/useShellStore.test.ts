import { describe, it, expect, beforeEach, vi } from "vitest";
import { useShellStore, readCachedNav } from "../useShellStore";

describe("useShellStore core state invariants", () => {
  beforeEach(() => {
    vi.spyOn(globalThis, "fetch").mockImplementation(
      async () => new Response(JSON.stringify({ ok: true }), { status: 200 })
    );
    useShellStore.setState({
      toasts: [],
      confirmDialog: { open: false, message: "", resolve: null },
      aiWidth: 420,
      aiContextPills: [],
    });
  });

  it("clamps aiWidth to [340, 1400]", () => {
    useShellStore.getState().setAiWidth(100);
    expect(useShellStore.getState().aiWidth).toBe(340);

    useShellStore.getState().setAiWidth(2500);
    expect(useShellStore.getState().aiWidth).toBe(1400);

    useShellStore.getState().setAiWidth(600);
    expect(useShellStore.getState().aiWidth).toBe(600);
  });

  it("caps toasts at 3 and resolves confirm dialog promises", async () => {
    const push = useShellStore.getState().pushToast;
    push("T1", "m1", "info");
    push("T2", "m2", "info");
    push("T3", "m3", "info");
    push("T4", "m4", "success");
    expect(useShellStore.getState().toasts).toHaveLength(3);
    expect(useShellStore.getState().toasts.some((t) => t.title === "T4")).toBe(true);

    const p1 = useShellStore.getState().openConfirm({ message: "Confirm 1" });
    const p2 = useShellStore.getState().openConfirm({ message: "Confirm 2" });
    expect(await p1).toBe(false);
    useShellStore.getState().resolveConfirm(true);
    expect(await p2).toBe(true);
  });

  it("caps aiContextPills at 8 items", () => {
    for (let i = 0; i < 10; i += 1) {
      useShellStore.getState().addAiContextPill({
        id: `p-${i}`,
        label: `Pill ${i}`,
        type: "item",
      });
    }
    expect(useShellStore.getState().aiContextPills.length).toBeLessThanOrEqual(8);
  });

  it("persists activeNav to localStorage and restores valid cached nav", () => {
    window.localStorage.removeItem("eve_active_nav");
    expect(readCachedNav()).toBe("dashboard");

    useShellStore.setState({ activeNav: "dashboard" });
    useShellStore.getState().setNav("industry");
    expect(window.localStorage.getItem("eve_active_nav")).toBe("industry");
    expect(readCachedNav()).toBe("industry");

    window.localStorage.setItem("eve_active_nav", "nonexistent-tab");
    expect(readCachedNav()).toBe("dashboard");
  });
});
