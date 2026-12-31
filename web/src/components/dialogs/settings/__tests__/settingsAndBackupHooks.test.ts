/**
 * 设置页工具函数与 Hooks 回归测试：模型能力推断、useAiSettings 切供应商保护 Key、
 * useBackupSettings 策略保存与 SyncConfigDialog 恢复默认。
 */

import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { inferLocalModelCapabilities } from "../helpers";
import { useAiSettings } from "../useAiSettings";
import { useBackupSettings } from "../useBackupSettings";
import { useGeneralSettings } from "../useGeneralSettings";
import { SyncConfigDialog } from "../SyncConfigDialog";
import { useShellStore } from "../../../../stores/useShellStore";
import { resetShellStore } from "../../../../test/helpers";

describe("inferLocalModelCapabilities", () => {
  it("准确推断视觉能力与上下文窗口大小", () => {
    expect(inferLocalModelCapabilities("gpt-4o", "openai")).toEqual({
      supports_image: true,
      context_window: 128_000,
    });
    expect(inferLocalModelCapabilities("deepseek-chat", "deepseek")).toEqual({
      supports_image: false,
      context_window: 128_000,
    });
    expect(inferLocalModelCapabilities("gemini-2.5-pro", "gemini")).toEqual({
      supports_image: true,
      context_window: 1_000_000,
    });
    expect(inferLocalModelCapabilities("custom-model-32k", "custom")).toEqual({
      supports_image: false,
      context_window: 32_000,
    });
  });
});

describe("useAiSettings", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("切换供应商状态不会误清已保存的 aiHasApiKey 与 aiKeyMasked", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/ai/config")) {
        return new Response(
          JSON.stringify({
            provider: "deepseek",
            base_url: "https://api.deepseek.com/v1",
            model: "deepseek-chat",
            has_api_key: true,
            api_key_masked: "sk-****1234",
            providers: [
              { id: "deepseek", name: "DeepSeek", base_url: "https://api.deepseek.com/v1" },
              { id: "openai", name: "OpenAI", base_url: "https://api.openai.com/v1" },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({ usage_text: "0 calls" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const { result } = renderHook(() => useAiSettings(true, 0));

    await waitFor(() => {
      expect(result.current.aiHasApiKey).toBe(true);
      expect(result.current.aiKeyMasked).toBe("sk-****1234");
    });

    act(() => {
      result.current.setAiProvider("openai");
    });

    expect(result.current.aiProvider).toBe("openai");
    expect(result.current.aiHasApiKey).toBe(true);
    expect(result.current.aiKeyMasked).toBe("sk-****1234");
  });
});

describe("useBackupSettings", () => {
  beforeEach(() => {
    resetShellStore();
    useShellStore.setState({ settingsRaw: { backup_enabled: true, backup_keep: 10 } });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("加载备份列表并保存备份策略到 /api/system/settings", async () => {
    const patchPayloads: Array<Record<string, unknown>> = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/api/system/backups")) {
        return new Response(
          JSON.stringify({ backup_dir: "/backups", items: [{ filename: "b1.db", size_kb: 128 }] }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (init?.method === "PATCH") {
        patchPayloads.push(JSON.parse(String(init.body || "{}")));
      }
      return new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const { result } = renderHook(() => useBackupSettings(true, 0));
    await waitFor(() => {
      expect(result.current.backupDir).toBe("/backups");
      expect(result.current.backups).toHaveLength(1);
    });

    await act(async () => {
      await result.current.saveBackupPolicy(false, 5);
    });

    expect(patchPayloads).toEqual([{ backup_enabled: false, backup_keep: 5 }]);
    expect(result.current.autoBackup).toBe(false);
    expect(result.current.backupKeep).toBe(5);
  });
});

describe("SyncConfigDialog", () => {
  beforeEach(() => {
    resetShellStore();
    useShellStore.setState({ activeDialog: "sync-config" });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("加载同步配置后点击恢复默认会 POST /api/system/data-sync/config/reset 并更新状态", async () => {
    const onSaved = vi.fn();
    let resetCalled = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/api/system/data-sync/config/reset") && init?.method === "POST") {
        resetCalled += 1;
        return new Response(
          JSON.stringify({
            ok: true,
            config: { auto_sync_enabled: true, domains: {} },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.includes("/api/system/data-sync/config")) {
        return new Response(
          JSON.stringify({
            config: { auto_sync_enabled: false, domains: {} },
            defaults: { auto_sync_enabled: true, domains: {} },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(React.createElement(SyncConfigDialog, { onSaved }));

    expect(await screen.findByText("dialogs.settings.syncConfig.paused")).toBeInTheDocument();

    fireEvent.click(screen.getByText("dialogs.settings.syncConfig.resetDefaults"));

    await waitFor(() => {
      expect(resetCalled).toBe(1);
      expect(screen.getByText("dialogs.settings.syncConfig.running")).toBeInTheDocument();
      expect(onSaved).toHaveBeenCalledTimes(1);
    });
  });
});

describe("useGeneralSettings close_action", () => {
  beforeEach(() => {
    resetShellStore();
    useShellStore.setState({ settingsRaw: { close_action: "ask", app_version: "1.0.0" } });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("初始化 close_action 并跟踪 dirty 状态与 PATCH 持久化", async () => {
    const patchPayloads: Array<Record<string, unknown>> = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (_input, init) => {
      if (init?.method === "PATCH") {
        patchPayloads.push(JSON.parse(String(init.body || "{}")));
      }
      return new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const { result } = renderHook(() => useGeneralSettings(true, 0));
    expect(result.current.closeActionDraft).toBe("ask");
    expect(result.current.generalDirty).toBe(false);

    act(() => {
      result.current.setCloseActionDraft("tray");
    });
    expect(result.current.generalDirty).toBe(true);

    await act(async () => {
      await result.current.applyGeneral();
    });

    const settingsPatch = patchPayloads.find((p) => "close_action" in p);
    expect(settingsPatch?.close_action).toBe("tray");
    expect(useShellStore.getState().settingsRaw.close_action).toBe("tray");
    expect(result.current.generalDirty).toBe(false);
  });
});
