/**
 * MarketSourceSelect 与 MarketSourceHealthBanner 回归测试：
 * 无自定义源零感知单分组、三分组安等色点、>8 源自动搜索过滤与 403/未同步健康引导。
 */

import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MarketSourceSelect } from "../MarketSourceSelect";
import { MarketSourceHealthBanner } from "../MarketSourceHealthBanner";
import { appQueryClient } from "../../../lib/queryClient";
import { useShellStore } from "../../../stores/useShellStore";
import { resetShellStore } from "../../../test/helpers";

const BUILTIN_5 = [
  { source_id: "region:10000002", kind: "region", short_label: "Jita", full_name: "Jita (The Forge)", region_id: 10000002, solar_system_id: 30000142, security_status: 0.95, location_id: 0, character_id: null, group_tag: "", custom_broker_fee_pct: null, is_builtin: true, is_benchmark: true, auto_sync: true, enabled: true, etag: "", expires_at: "", last_sync_at: "2026-12-30T00:00:00Z", status: "ok", last_error: "" },
  { source_id: "region:10000043", kind: "region", short_label: "Amarr", full_name: "Amarr (Domain)", region_id: 10000043, solar_system_id: 30002187, security_status: 1.0, location_id: 0, character_id: null, group_tag: "", custom_broker_fee_pct: null, is_builtin: true, is_benchmark: false, auto_sync: false, enabled: true, etag: "", expires_at: "", last_sync_at: "2026-12-30T00:00:00Z", status: "ok", last_error: "" },
  { source_id: "region:10000032", kind: "region", short_label: "Dodixie", full_name: "Dodixie", region_id: 10000032, solar_system_id: 30002659, security_status: 0.87, location_id: 0, character_id: null, group_tag: "", custom_broker_fee_pct: null, is_builtin: true, is_benchmark: false, auto_sync: false, enabled: true, etag: "", expires_at: "", last_sync_at: "2026-12-30T00:00:00Z", status: "ok", last_error: "" },
  { source_id: "region:10000030", kind: "region", short_label: "Rens", full_name: "Rens", region_id: 10000030, solar_system_id: 30002510, security_status: 0.88, location_id: 0, character_id: null, group_tag: "", custom_broker_fee_pct: null, is_builtin: true, is_benchmark: false, auto_sync: false, enabled: true, etag: "", expires_at: "", last_sync_at: "2026-12-30T00:00:00Z", status: "ok", last_error: "" },
  { source_id: "region:10000042", kind: "region", short_label: "Hek", full_name: "Hek", region_id: 10000042, solar_system_id: 30002053, security_status: 0.51, location_id: 0, character_id: null, group_tag: "", custom_broker_fee_pct: null, is_builtin: true, is_benchmark: false, auto_sync: false, enabled: true, etag: "", expires_at: "", last_sync_at: "2026-12-30T00:00:00Z", status: "ok", last_error: "" },
];

describe("MarketSourceSelect & MarketSourceHealthBanner", () => {
  beforeEach(() => {
    resetShellStore();
    appQueryClient.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders flat hubs without group headers when no custom sources exist", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
      new Response(JSON.stringify({ items: BUILTIN_5 }), { status: 200, headers: { "Content-Type": "application/json" } })
    );

    render(<MarketSourceSelect value="Jita" onChange={vi.fn()} />);
    const combo = await screen.findByRole("combobox");
    fireEvent.click(combo);

    expect(await screen.findByRole("option", { name: "Jita" })).toBeInTheDocument();
    expect(screen.queryByText("common.marketSource.groups.structures")).not.toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  });

  it("groups custom stations and structures and enables search when > 8 sources", async () => {
    const many = [
      ...BUILTIN_5,
      { ...BUILTIN_5[0], source_id: "station:60011866", kind: "npc_station", short_label: "Aeddin", full_name: "Aeddin Lowsec", security_status: 0.31, is_builtin: false, is_benchmark: false },
      { ...BUILTIN_5[0], source_id: "structure:1035466617946", kind: "structure", short_label: "NullKeep", full_name: "Alliance Keepstar", security_status: -0.5, is_builtin: false, is_benchmark: false, status: "auth_error", last_error: "HTTP 403" },
      { ...BUILTIN_5[0], source_id: "structure:1035466617947", kind: "structure", short_label: "Staging", full_name: "Forward Staging", security_status: -0.2, is_builtin: false, is_benchmark: false },
      { ...BUILTIN_5[0], source_id: "region:10000028", kind: "region", short_label: "Molden", full_name: "Molden Heath", security_status: 0.3, is_builtin: false, is_benchmark: false },
    ];
    vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
      new Response(JSON.stringify({ items: many }), { status: 200, headers: { "Content-Type": "application/json" } })
    );

    render(<MarketSourceSelect value="region:10000002" valueMode="source_id" onChange={vi.fn()} />);
    fireEvent.click(await screen.findByRole("combobox"));

    expect(await screen.findByText("common.marketSource.groups.builtin")).toBeInTheDocument();
    expect(screen.getByText("common.marketSource.groups.customLocations")).toBeInTheDocument();
    expect(screen.getByText("common.marketSource.groups.structures")).toBeInTheDocument();

    const searchInput = screen.getByRole("textbox");
    fireEvent.change(searchInput, { target: { value: "NullKeep" } });
    expect(screen.getByText("NullKeep")).toBeInTheDocument();
    expect(screen.queryByText("Amarr")).not.toBeInTheDocument();
  });

  it("shows health banner for auth_error source and opens char-settings on click", async () => {
    const items = [
      ...BUILTIN_5,
      { ...BUILTIN_5[0], source_id: "structure:1035466617946", kind: "structure", short_label: "NullKeep", full_name: "Alliance Keepstar", security_status: -0.5, is_builtin: false, is_benchmark: false, status: "auth_error", last_error: "HTTP 403", last_sync_at: "" },
    ];
    vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
      new Response(JSON.stringify({ items }), { status: 200, headers: { "Content-Type": "application/json" } })
    );

    render(<MarketSourceHealthBanner sourceIdOrHub="structure:1035466617946" />);
    const authBtn = await screen.findByRole("button", { name: "common.marketSource.banner.goAuth" });
    fireEvent.click(authBtn);

    await waitFor(() => {
      expect(useShellStore.getState().activeDialog).toBe("char-settings");
    });
  });
});
