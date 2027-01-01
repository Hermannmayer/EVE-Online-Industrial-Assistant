/**
 * AppShell、SplashScreen 与 ChildWindowTitleBar 交互与桌面 IPC 同步回归测试。
 */

import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { SplashScreen } from "../SplashScreen";
import { AppShell } from "../AppShell";
import { ChildWindowTitleBar } from "../ChildWindowTitleBar";
import { useShellStore } from "../../../stores/useShellStore";
import { resetShellStore } from "../../../test/helpers";

vi.mock("../../dialogs/SettingsDialog", () => ({ SettingsDialog: () => null }));
vi.mock("../../dialogs/settings/SyncConfigDialog", () => ({ SyncConfigDialog: () => null }));
vi.mock("../../dialogs/ConfigDialogs", () => ({
  CharSettingsDialog: () => null,
  HangarSettingsDialog: () => null,
}));
vi.mock("../../dialogs/ExtendedDialogs", () => ({ InitWizardDialog: () => null }));
vi.mock("../../dialogs/AboutDialog", () => ({ AboutDialog: () => <div data-testid="about-dialog" /> }));
vi.mock("../StarNudgeBanner", () => ({ StarNudgeBanner: () => null }));
vi.mock("../UpdateBanner", () => ({ UpdateBanner: () => null }));
vi.mock("../RhineBackground", () => ({ RhineBackground: () => null }));
vi.mock("../../onboarding/OnboardingTourOverlay", () => ({ OnboardingTourOverlay: () => null }));
vi.mock("../../onboarding/ShortcutHelpDialog", () => ({ ShortcutHelpDialog: () => null }));

describe("SplashScreen", () => {
  beforeEach(() => {
    resetShellStore();
    useShellStore.setState({
      initialized: true,
      rhine: {
        ...useShellStore.getState().rhine,
        splash_enabled: true,
      },
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("拉取 startup-checks 步骤后按 Escape 可立即跳过启动屏", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/system/startup-checks")) {
        return new Response(
          JSON.stringify({
            progress: 50,
            stage: "Checking",
            steps: [
              { key: "sde", name: "SDE", state: "ready" },
              { key: "market", name: "Market", state: "checking" },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({ missing_count: 0, critical_done: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(<SplashScreen />);
    expect(await screen.findByText("SDE")).toBeInTheDocument();
    expect(screen.getByText("Market")).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => {
      expect(screen.queryByText("SKIP [ESC]")).not.toBeInTheDocument();
    });
  });
});

describe("AppShell", () => {
  const originalWidth = window.innerWidth;

  beforeEach(() => {
    resetShellStore();
    useShellStore.setState({
      initialized: true,
      navCollapsed: false,
      aiOpen: false,
      activeDialog: null,
    });
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => {
      return new Response(JSON.stringify([]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    Object.defineProperty(window, "innerWidth", { configurable: true, value: originalWidth });
  });

  it("Ctrl+/ 切换 AI 栏；Escape 在存在 role=dialog 时让渡而不关闭 AI 栏", () => {
    render(
      <AppShell aiOverlay={<div data-testid="ai-panel">AI_PANEL</div>}>
        <div>MAIN</div>
      </AppShell>
    );

    fireEvent.keyDown(window, { key: "/", ctrlKey: true });
    expect(useShellStore.getState().aiOpen).toBe(true);
    expect(screen.getByTestId("ai-panel")).toBeInTheDocument();

    const modal = document.createElement("div");
    modal.setAttribute("role", "dialog");
    document.body.appendChild(modal);

    fireEvent.keyDown(window, { key: "Escape" });
    expect(useShellStore.getState().aiOpen).toBe(true);

    document.body.removeChild(modal);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(useShellStore.getState().aiOpen).toBe(false);
  });

  it("视口宽度小于 1040px 时自动折叠左侧导航栏", () => {
    Object.defineProperty(window, "innerWidth", { configurable: true, value: 980 });
    render(
      <AppShell>
        <div>MAIN</div>
      </AppShell>
    );

    expect(useShellStore.getState().navCollapsed).toBe(true);

    useShellStore.setState({ navCollapsed: false });
    act(() => {
      window.dispatchEvent(new Event("resize"));
    });
    expect(useShellStore.getState().navCollapsed).toBe(true);
  });

  it("状态栏展示 GitHub 署名与星标入口，点击可打开关于弹窗", async () => {
    render(
      <AppShell>
        <div>MAIN</div>
      </AppShell>
    );

    expect(screen.getByTestId("statusbar-github-star")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("statusbar-about-btn"));
    expect(useShellStore.getState().activeDialog).toBe("about");
    expect(await screen.findByTestId("about-dialog")).toBeInTheDocument();
  });
});

describe("ChildWindowTitleBar", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("同步桌面窗口状态并在点击置顶按钮时调用 current_window_set_on_top 更新 PIN 徽章", async () => {
    const onMaximizedChange = vi.fn();
    const setOnTop = vi.fn().mockResolvedValue({ ok: true, on_top: true });
    (window as unknown as Record<string, unknown>).electronDesktop = {
      current_window_get_state: vi.fn().mockResolvedValue({
        ok: true,
        maximized: true,
        on_top: false,
        title: "IPC Title",
      }),
      current_window_set_on_top: setOnTop,
    };

    render(<ChildWindowTitleBar onMaximizedChange={onMaximizedChange} />);

    expect(await screen.findByText("IPC Title")).toBeInTheDocument();
    expect(onMaximizedChange).toHaveBeenCalledWith(true);
    expect(screen.getByTitle("shell.pin")).toBeInTheDocument();

    fireEvent.click(screen.getByTitle("shell.pin"));
    await waitFor(() => {
      expect(setOnTop).toHaveBeenCalledWith(true);
      expect(screen.getByTitle("shell.unpin")).toBeInTheDocument();
    });
  });
});
