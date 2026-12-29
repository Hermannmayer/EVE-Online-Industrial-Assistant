/**
 * CloseActionDialog 回归测试：最小化到托盘 / 直接退出 / 取消、「记住我的选择」载荷与重开重置。
 */

import React from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { CloseActionDialog } from "../CloseActionDialog";

describe("CloseActionDialog", () => {
  it("supports tray, exit, cancel actions and remember checkbox", async () => {
    const onOpenChange = vi.fn();
    const onChoose = vi.fn();

    render(
      <CloseActionDialog open={true} onOpenChange={onOpenChange} onChoose={onChoose} />
    );

    const checkbox = screen.getByRole("checkbox") as HTMLInputElement;
    expect(checkbox.checked).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "shell.closeDialog.minimizeToTray" }));
    await waitFor(() => {
      expect(onChoose).toHaveBeenLastCalledWith("tray", false);
    });

    await waitFor(() => {
      expect(checkbox.disabled).toBe(false);
    });
    fireEvent.click(checkbox);
    expect(checkbox.checked).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "shell.closeDialog.exitApp" }));
    await waitFor(() => {
      expect(onChoose).toHaveBeenLastCalledWith("exit", true);
    });

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "common.actions.cancel" })).not.toBeDisabled();
    });
    fireEvent.click(screen.getByRole("button", { name: "common.actions.cancel" }));
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("resets remember checkbox when reopened", () => {
    const onOpenChange = vi.fn();
    const onChoose = vi.fn();

    const { rerender } = render(
      <CloseActionDialog open={true} onOpenChange={onOpenChange} onChoose={onChoose} />
    );

    const checkbox = screen.getByRole("checkbox") as HTMLInputElement;
    fireEvent.click(checkbox);
    expect(checkbox.checked).toBe(true);

    rerender(
      <CloseActionDialog open={false} onOpenChange={onOpenChange} onChoose={onChoose} />
    );
    rerender(
      <CloseActionDialog open={true} onOpenChange={onOpenChange} onChoose={onChoose} />
    );

    expect((screen.getByRole("checkbox") as HTMLInputElement).checked).toBe(false);
  });
});
