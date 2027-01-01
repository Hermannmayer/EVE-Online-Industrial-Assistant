/**
 * AboutDialog 与 StarNudgeBanner 交互测试：验证外链安全打开、推荐文案复制与一次性抑制。
 */

import React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AboutDialog } from "../AboutDialog";
import { StarNudgeBanner } from "../../shell/StarNudgeBanner";
import * as desktop from "../../../lib/desktop";
import { PROJECT_AUTHOR, PROJECT_REPO_SLUG, PROJECT_URLS } from "../../../lib/projectMeta";
import { readStarNudgeState, recordAppLaunch } from "../../../lib/starNudge";
import { useShellStore } from "../../../stores/useShellStore";
import { resetShellStore } from "../../../test/helpers";

describe("AboutDialog", () => {
  beforeEach(() => {
    resetShellStore();
    window.localStorage.clear();
    useShellStore.setState({
      settingsRaw: { app_version: "1.1.0" },
    });
  });

  it("展示版本号、GitHub 仓库标识，点 Star 触发外链并持久化 starred，复制分享文案包含仓库链接", async () => {
    const openSpy = vi.spyOn(desktop, "openExternalUrl").mockResolvedValue(true);
    const copySpy = vi.spyOn(desktop, "copyToClipboard").mockResolvedValue(true);

    render(<AboutDialog open={true} onOpenChange={() => {}} />);

    expect(screen.getByText("v1.1.0")).toBeInTheDocument();
    expect(screen.getByText(PROJECT_REPO_SLUG)).toBeInTheDocument();
    expect(screen.getByText(new RegExp(PROJECT_AUTHOR))).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /dialogs\.about\.starCta|去 GitHub 点个 Star|Star on GitHub/ }));
    expect(openSpy).toHaveBeenCalledWith(PROJECT_URLS.repo);
    expect(readStarNudgeState().starred).toBe(true);
    expect(readStarNudgeState().dismissed).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: /dialogs\.about\.copyShare|复制推荐文案|Copy share link/ }));
    await waitFor(() => {
      expect(copySpy).toHaveBeenCalledWith(expect.stringContaining(PROJECT_URLS.repo));
    });
  });
});

describe("StarNudgeBanner", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    resetShellStore();
    window.localStorage.clear();
  });

  it("满足升级条件后延迟浮现一次，点击不再提示后永久隐藏", () => {
    recordAppLaunch("1.1.0", new Date(2027, 0, 1));
    render(<StarNudgeBanner appVersion="1.2.0" delayMs={1000} />);

    expect(screen.queryByTestId("star-nudge-banner")).not.toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(screen.getByTestId("star-nudge-banner")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /common\.shell\.starNudge\.dismiss|不再提示|Don't show again/ }));
    expect(screen.queryByTestId("star-nudge-banner")).not.toBeInTheDocument();
    expect(readStarNudgeState().dismissed).toBe(true);
    vi.useRealTimers();
  });
});
