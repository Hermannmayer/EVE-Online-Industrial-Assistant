/**
 * 壳层同步菜单停止反馈与任务状态自愈回归测试。
 */

import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useShellStore } from "../../../stores/useShellStore";
import { resetShellStore } from "../../../test/helpers";
import { AppShell } from "../AppShell";
import { EsiStatusCapsule } from "../EsiStatusCapsule";

describe("AppShell sync stop & job reconciliation", () => {
  beforeEach(() => {
    resetShellStore();
    useShellStore.setState({
      initialized: true,
      activeJobs: {
        "job-sync-1": {
          id: "job-sync-1",
          kind: "data_sync",
          title: "自动同步数据",
          status: "running",
          current: 0,
          total: 1,
          message: "拉取实时订单簿...",
        },
      },
      activeJob: {
        id: "job-sync-1",
        kind: "data_sync",
        title: "自动同步数据",
        status: "running",
        current: 0,
        total: 1,
        message: "拉取实时订单簿...",
      },
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("opens sync menu and reconciles stale running jobs from /api/system/jobs", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/system/jobs?limit=15")) {
        return new Response(
          JSON.stringify([
            {
              id: "job-sync-1",
              kind: "data_sync",
              title: "自动同步数据",
              status: "completed",
              current: 1,
              total: 1,
              message: "完成",
            },
          ]),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.includes("/api/system/data-sync/status")) {
        return new Response(JSON.stringify([]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({}), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(
      <AppShell>
        <div>CONTENT</div>
      </AppShell>
    );

    const syncTrigger = document.querySelector('[data-tour-id="tour-sync-center"]') as HTMLButtonElement;
    expect(syncTrigger).toBeTruthy();
    fireEvent.click(syncTrigger);

    await waitFor(() => {
      expect(Object.keys(useShellStore.getState().activeJobs)).toHaveLength(0);
    });
  });

  it("disables stop button with stopping state while cancel is in flight and rolls back on failure", async () => {
    let rejectCancel!: (err: Error) => void;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/api/system/jobs/job-sync-1/cancel") && init?.method === "POST") {
        return await new Promise<Response>((_resolve, reject) => {
          rejectCancel = reject;
        });
      }
      if (url.includes("/api/system/jobs?limit=15")) {
        return new Response(
          JSON.stringify([useShellStore.getState().activeJobs["job-sync-1"]]),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(JSON.stringify([]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(
      <AppShell>
        <div>CONTENT</div>
      </AppShell>
    );

    const syncTrigger = document.querySelector('[data-tour-id="tour-sync-center"]') as HTMLButtonElement;
    fireEvent.click(syncTrigger);

    const stopBtn = await screen.findByRole("button", { name: /停止|Stop/i });
    fireEvent.click(stopBtn);

    await waitFor(() => {
      expect(stopBtn).toBeDisabled();
      expect(useShellStore.getState().activeJobs["job-sync-1"]?.cancelled).toBe(true);
    });

    rejectCancel(new Error("network down"));

    await waitFor(() => {
      expect(stopBtn).not.toBeDisabled();
      expect(useShellStore.getState().activeJobs["job-sync-1"]?.cancelled).toBe(false);
    });
  });

  it("keeps EsiStatusCapsule green when shared optional corp/market scopes are granted on one sibling account", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          accounts: [
            {
              character_id: 1,
              character_name: "MainCorpCEO",
              token_state: "valid",
              granted_scopes: [
                "esi-wallet.read_corporation_wallets.v1",
                "esi-markets.structure_markets.v1",
              ],
            },
            {
              character_id: 2,
              character_name: "AltSameCorp",
              token_state: "valid",
              granted_scopes: ["esi-wallet.read_character_wallet.v1"],
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    const { container } = render(<EsiStatusCapsule />);
    await waitFor(() => {
      const dot = container.querySelector("button span.rounded-full") as HTMLElement | null;
      expect(dot?.style.backgroundColor).toBe("var(--accent-green)");
    });
  });
});
