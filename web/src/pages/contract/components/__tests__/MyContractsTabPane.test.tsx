/**
 * MyContractsTabPane 回归测试：P0-11 传递 character_id 查询参数、方向列渲染与 needAuth 引导跳转 char-settings。
 */

import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MyContractsTabPane } from "../MyContractsTabPane";
import { useShellStore } from "../../../../stores/useShellStore";
import { resetShellStore } from "../../../../test/helpers";

describe("MyContractsTabPane", () => {
  beforeEach(() => {
    resetShellStore();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("P0-11: 请求携带 character_id 并正确渲染发起/接收方向列", async () => {
    let seenUrl = "";
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      seenUrl = String(input);
      return new Response(
        JSON.stringify({
          ok: true,
          items: [
            { contract_id: 1, type: "item_exchange", status: "outstanding", title: "Sell Hull", price: 1_000_000, direction: "outgoing" },
            { contract_id: 2, type: "courier", status: "in_progress", title: "Haul Ore", reward: 500_000, direction: "incoming" },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    });

    render(<MyContractsTabPane charName="PilotX" characterId={987654} />);

    expect(await screen.findByText("Sell Hull")).toBeInTheDocument();
    expect(seenUrl).toContain("character_id=987654");
    expect(screen.getByText("contract.my.dirOutgoing")).toBeInTheDocument();
    expect(screen.getByText("contract.my.dirIncoming")).toBeInTheDocument();
  });

  it("返回 403 缺少权限时展示引导并点击跳转 char-settings 弹窗", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => {
      return new Response(JSON.stringify({ ok: false, error: "403 missing scope" }), {
        status: 403,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(<MyContractsTabPane charName="PilotX" characterId={987654} />);

    const btn = await screen.findByRole("button", { name: "contract.my.goToAuth" });
    fireEvent.click(btn);

    await waitFor(() => {
      expect(useShellStore.getState().activeDialog).toBe("char-settings");
    });
  });
});
