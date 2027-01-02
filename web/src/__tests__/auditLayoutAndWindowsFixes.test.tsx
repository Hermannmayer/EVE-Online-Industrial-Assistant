/**
 * 布局、独立子窗与壳层修复回归测试：覆盖响应式标题、按需弹窗挂载、更新条降级、
 * 标签截断、分栏比例夹紧与子窗异步竞态守卫。
 */

import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import i18n, { ensureLanguageLoaded } from "../i18n";
import * as api from "../lib/api";
import { useShellStore } from "../stores/useShellStore";
import { resetShellStore } from "../test/helpers";

vi.mock("../components/dialogs/ConfigDialogs", () => ({
  CharSettingsDialog: () => <div data-testid="child-char-dialog">CHAR_DIALOG</div>,
  HangarSettingsDialog: () => <div data-testid="child-hangar-dialog">HANGAR_DIALOG</div>,
}));

import { ChildWindowFrame } from "../App";
import { UpdateBanner } from "../components/shell/UpdateBanner";
import { RhineSplitView } from "../components/ui/RhineControls";
import { CharUsageWindow } from "../pages/windows/viewer/CharUsageWindow";
import { MaterialCoverageWindow } from "../pages/windows/viewer/MaterialCoverageWindow";
import { MaterialsSummaryWindow } from "../pages/windows/viewer/MaterialsSummaryWindow";
import { TradeCartWindow } from "../pages/windows/commerce/TradeCartWindow";

describe("auditLayoutAndWindowsFixes", () => {
  beforeEach(async () => {
    resetShellStore();
    window.localStorage.clear();
    await ensureLanguageLoaded("en-US");
    await i18n.changeLanguage("en-US");
  });

  afterEach(async () => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    delete window.electronDesktop;
    await i18n.changeLanguage("zh-CN");
  });

  it("ChildWindowFrame 响应语言切换更新标题，并按 activeDialog 懒挂载角色/机库配置弹窗", async () => {
    render(
      <ChildWindowFrame titleKey="windows.titles.aiAssistant">
        <div>CHILD_CONTENT</div>
      </ChildWindowFrame>
    );

    expect(screen.getByTitle("AI Assistant")).toBeInTheDocument();
    expect(screen.queryByTestId("child-char-dialog")).not.toBeInTheDocument();
    expect(screen.queryByTestId("child-hangar-dialog")).not.toBeInTheDocument();

    await act(async () => {
      await i18n.changeLanguage("zh-CN");
    });
    expect(screen.getByTitle("AI 助手")).toBeInTheDocument();

    act(() => {
      useShellStore.setState({ activeDialog: "char-settings" });
    });
    expect(await screen.findByTestId("child-char-dialog")).toBeInTheDocument();
    expect(screen.queryByTestId("child-hangar-dialog")).not.toBeInTheDocument();

    act(() => {
      useShellStore.setState({ activeDialog: "hangar-settings" });
    });
    expect(await screen.findByTestId("child-hangar-dialog")).toBeInTheDocument();
    expect(screen.queryByTestId("child-char-dialog")).not.toBeInTheDocument();
  });

  it("UpdateBanner 仅在检查成功后写入上次检查时间戳，失败时不写入节流键", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    useShellStore.setState({ settingsRaw: { update_check_enabled: true } });

    const getSpy = vi.spyOn(api, "apiGet").mockRejectedValueOnce(new Error("network down"));
    const { unmount } = render(<UpdateBanner />);
    vi.advanceTimersByTime(1600);
    await waitFor(() => {
      expect(getSpy).toHaveBeenCalledTimes(1);
    });
    expect(window.localStorage.getItem("eve_update_last_check_ts")).toBeNull();
    unmount();

    getSpy.mockResolvedValueOnce({ has_update: false, current_version: "1.0.0" });
    render(<UpdateBanner />);
    vi.advanceTimersByTime(1600);
    await waitFor(() => {
      expect(window.localStorage.getItem("eve_update_last_check_ts")).not.toBeNull();
    });
  });

  it("UpdateBanner 在 silent_install_allowed === false 时跳过自动倒计时静默安装", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const closeSpy = vi.fn().mockResolvedValue({ ok: true });
    window.electronDesktop = { window_close: closeSpy };
    useShellStore.setState({ settingsRaw: { update_check_enabled: true }, toasts: [] });

    vi.spyOn(api, "apiGet").mockImplementation(async (path: string) => {
      if (path.startsWith("/api/system/update/check")) {
        return {
          has_update: true,
          current_version: "1.0.5",
          latest_version: "1.0.8",
          download_url: "https://github.com/example/setup.exe",
        };
      }
      if (path === "/api/system/update/download/status") {
        return {
          status: "completed",
          progress_pct: 100,
          sha256_verified: true,
          silent_install_allowed: false,
        };
      }
      return {};
    });
    const sendSpy = vi.spyOn(api, "apiSend").mockImplementation(async (_m, path: string) => {
      if (path === "/api/system/update/open-installer") {
        return {
          ok: true,
          mode: "directory",
          silent: false,
          silent_blocked: true,
          message: "single-mirror manifest blocked",
        };
      }
      return { ok: true };
    });

    render(<UpdateBanner />);
    vi.advanceTimersByTime(1600);
    await waitFor(() => {
      expect(screen.getByText(/1\.0\.8/)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Download" }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Install & Restart" })).toBeInTheDocument();
    });

    vi.advanceTimersByTime(4000);
    expect(screen.queryByText(/Installing in/i)).not.toBeInTheDocument();
    expect(sendSpy).not.toHaveBeenCalledWith("POST", "/api/system/update/open-installer", { silent: true });
    expect(closeSpy).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Install & Restart" }));
    await waitFor(() => {
      expect(useShellStore.getState().toasts.some((item) => item.message === "single-mirror manifest blocked" && item.level === "warning")).toBe(true);
    });
    vi.advanceTimersByTime(1000);
    expect(closeSpy).not.toHaveBeenCalled();
  });

  it("CharUsageWindow 产线标签扩宽截断并保留完整 title", async () => {
    vi.spyOn(api, "apiGet").mockResolvedValue({
      summary: "1 char",
      rows: [
        {
          name: "Pilot Alpha",
          statusText: "OK",
          statusToken: "ACCENT_GREEN",
          lines: [{ line: "manufacturing", label: "Manufacturing Slots", active: 2, max: 5, cap: 5 }],
        },
      ],
    });

    render(<CharUsageWindow />);
    const labelEl = await screen.findByText("Manufacturing Slots");
    expect(labelEl).toHaveAttribute("title", "Manufacturing Slots");
    expect(labelEl.className).toContain("w-24");
    expect(labelEl.className).toContain("truncate");
  });

  it("RhineSplitView 读取越界持久化比例时按 minRatio/maxRatio 夹紧", () => {
    window.localStorage.setItem("rhine_split_audit_split_test", "0.94");
    const { container } = render(
      <RhineSplitView
        persistKey="audit_split_test"
        minRatio={0.38}
        maxRatio={0.68}
        first={<div>LEFT</div>}
        second={<div>RIGHT</div>}
      />
    );
    const firstPane = container.firstElementChild?.firstElementChild as HTMLElement;
    expect(firstPane.style.flex).toBe("0 0 68%");

    window.localStorage.setItem("rhine_split_audit_split_test", "0.10");
    const { container: containerLow } = render(
      <RhineSplitView
        persistKey="audit_split_test"
        minRatio={0.38}
        maxRatio={0.68}
        first={<div>LEFT</div>}
        second={<div>RIGHT</div>}
      />
    );
    const firstPaneLow = containerLow.firstElementChild?.firstElementChild as HTMLElement;
    expect(firstPaneLow.style.flex).toBe("0 0 38%");
  });

  it("MaterialsSummaryWindow 忽略晚到的旧请求响应（reqId 竞态守卫）", async () => {
    let resolveFirst!: (v: unknown) => void;
    let resolveSecond!: (v: unknown) => void;
    const p1 = new Promise((r) => { resolveFirst = r; });
    const p2 = new Promise((r) => { resolveSecond = r; });

    const getSpy = vi.spyOn(api, "apiGet")
      .mockReturnValueOnce(p1 as Promise<never>)
      .mockReturnValueOnce(p2 as Promise<never>);

    render(<MaterialsSummaryWindow />);
    expect(getSpy).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByTitle(/windows\.shell\.refreshTitle|Refresh|刷新/));
    expect(getSpy).toHaveBeenCalledTimes(2);

    await act(async () => {
      resolveSecond({
        items: [{ type_id: 34, name: "FRESH_MAT", needed: 10, in_stock: 0, missing: 10, unit_price: 5, missing_cost: 50 }],
      });
    });
    expect(await screen.findByText("FRESH_MAT")).toBeInTheDocument();

    await act(async () => {
      resolveFirst({
        items: [{ type_id: 35, name: "STALE_MAT", needed: 20, in_stock: 0, missing: 20, unit_price: 5, missing_cost: 100 }],
      });
    });
    expect(screen.getByText("FRESH_MAT")).toBeInTheDocument();
    expect(screen.queryByText("STALE_MAT")).not.toBeInTheDocument();
  });

  it("MaterialCoverageWindow 无 hangarId 参数时加载机库下拉并自动选中首个机库", async () => {
    vi.spyOn(api, "apiGet").mockImplementation(async (path: string) => {
      if (path === "/api/inventory/hangars") {
        return { items: [{ id: 7, name: "Jita Main" }, { id: 8, name: "Amarr Sub" }] };
      }
      if (path === "/api/industry/hangars/7/material-coverage") {
        return { hangar_id: 7, hangar_name: "Jita Main", coverage_pct: 80, items: [] };
      }
      return {};
    });

    render(
      <MemoryRouter initialEntries={["/window/material-coverage"]}>
        <MaterialCoverageWindow />
      </MemoryRouter>
    );

    const select = await screen.findByRole("combobox");
    expect(select).toHaveTextContent("Jita Main");
    expect(await screen.findByText("80.0%")).toBeInTheDocument();
  });

  it("TradeCartWindow 忽略晚到的旧购物车响应（reqId 竞态守卫）", async () => {
    let resolveFirst!: (v: unknown) => void;
    let resolveSecond!: (v: unknown) => void;
    const p1 = new Promise((r) => { resolveFirst = r; });
    const p2 = new Promise((r) => { resolveSecond = r; });

    vi.spyOn(api, "apiGet")
      .mockReturnValueOnce(p1 as Promise<never>)
      .mockReturnValueOnce(p2 as Promise<never>);

    render(<TradeCartWindow />);
    act(() => {
      useShellStore.setState({ eventVersion: { trade_cart_changed: 1 } });
    });

    const makePayload = (name: string) => ({
      groups: [
        {
          key: name,
          label: "Jita → Amarr",
          rows: [
            {
              group_index: 0,
              row_index: 0,
              type_id: 34,
              name,
              en_name: `${name}_EN`,
              from_hub: "Jita",
              to_hub: "Amarr",
              to_mode: "sell",
              list_type: "hauling_buy",
              price_a: 5,
              target_price: 5,
              volume: 0.01,
              qty: 10,
              spread: 1,
              net_profit: 1,
              jumps: 5,
              checked: false,
              purchased: false,
            },
          ],
        },
      ],
      summary: { count: 1, amount: 50, volume: 0.1, profit: 10 },
    });

    await act(async () => {
      resolveSecond(makePayload("FRESH_CART_ITEM"));
    });
    expect(await screen.findByText("FRESH_CART_ITEM")).toBeInTheDocument();

    await act(async () => {
      resolveFirst(makePayload("STALE_CART_ITEM"));
    });
    expect(screen.getByText("FRESH_CART_ITEM")).toBeInTheDocument();
    expect(screen.queryByText("STALE_CART_ITEM")).not.toBeInTheDocument();
  });
});
