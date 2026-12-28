import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { UpdateBanner } from "../UpdateBanner";
import * as api from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";

describe("UpdateBanner (Batch 0.1 P0 Rules of Hooks regression)", () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    window.localStorage.clear();
    useShellStore.setState({
      settingsRaw: {
        update_check_enabled: true,
        update_mirror_prefix: "https://mirror.example/",
      },
      toasts: [],
    });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("transitions safely from null to has_update:true without Rules of Hooks crash", async () => {
    const getSpy = vi.spyOn(api, "apiGet").mockImplementation(async (path: string) => {
      if (path.startsWith("/api/system/update/check")) {
        return {
          has_update: true,
          current_version: "1.0.1",
          latest_version: "1.0.2",
          release_notes: "# Fix\nCritical patch",
          release_url: "https://github.com/example/releases/v1.0.2",
          download_url: "https://github.com/example/setup.exe",
        };
      }
      if (path === "/api/system/update/download/status") {
        return {
          status: "completed",
          progress_pct: 100,
          mirror_label: "Mirror",
          sha256_verified: true,
        };
      }
      return {};
    });

    const sendSpy = vi.spyOn(api, "apiSend").mockImplementation(async (_m, path: string) => {
      if (path === "/api/system/update/download") {
        return { ok: true, mirror_label: "Mirror", attempt: 1, total_attempts: 2 };
      }
      if (path === "/api/system/update/open-installer") {
        return { ok: true };
      }
      return { ok: true };
    });

    const openSpy = vi.spyOn(window, "open").mockImplementation(() => null);

    render(<UpdateBanner />);
    vi.advanceTimersByTime(1600);

    await waitFor(() => {
      expect(screen.getByText(/1\.0\.2/)).toBeInTheDocument();
    });
    expect(getSpy).toHaveBeenCalledWith(expect.stringContaining("mirror=https%3A%2F%2Fmirror.example%2F"));

    fireEvent.click(screen.getByRole("button", { name: "打开 Release 页" }));
    expect(openSpy).toHaveBeenCalledWith(
      "https://github.com/example/releases/v1.0.2",
      "_blank",
      "noopener,noreferrer"
    );

    fireEvent.click(screen.getByRole("button", { name: "一键下载" }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "立即安装" })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "立即安装" }));
    fireEvent.click(screen.getByRole("button", { name: "打开目录" }));
    await waitFor(() => {
      expect(sendSpy).toHaveBeenCalledWith("POST", "/api/system/update/open-installer");
      expect(sendSpy).toHaveBeenCalledWith("POST", "/api/system/update/open-dir");
    });
  });

  it("blocks non-https release URLs", async () => {
    vi.spyOn(api, "apiGet").mockResolvedValue({
      has_update: true,
      latest_version: "1.0.9",
      release_url: "javascript:alert(1)",
    });
    const openSpy = vi.spyOn(window, "open").mockImplementation(() => null);

    render(<UpdateBanner />);
    vi.advanceTimersByTime(1600);
    await waitFor(() => {
      expect(screen.getByText(/1\.0\.9/)).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: "打开 Release 页" })).not.toBeInTheDocument();
    expect(openSpy).not.toHaveBeenCalled();
  });

  it("closes Electron gracefully after launching a verified installer", async () => {
    const closeSpy = vi.fn().mockResolvedValue({ ok: true });
    window.electronDesktop = { window_close: closeSpy };
    try {
      vi.spyOn(api, "apiGet").mockImplementation(async (path: string) => {
        if (path.startsWith("/api/system/update/check")) {
          return {
            has_update: true,
            current_version: "1.0.2",
            latest_version: "1.0.3",
            download_url: "https://github.com/example/setup.exe",
          };
        }
        if (path === "/api/system/update/download/status") {
          return { status: "completed", progress_pct: 100, sha256_verified: true };
        }
        return {};
      });
      vi.spyOn(api, "apiSend").mockImplementation(async (_m, path: string) => {
        if (path === "/api/system/update/download") return { ok: true };
        if (path === "/api/system/update/open-installer") return { ok: true, mode: "installer" };
        return { ok: true };
      });

      render(<UpdateBanner />);
      vi.advanceTimersByTime(1600);
      await waitFor(() => {
        expect(screen.getByText(/1\.0\.3/)).toBeInTheDocument();
      });
      fireEvent.click(screen.getByRole("button", { name: "一键下载" }));
      await waitFor(() => {
        expect(screen.getByRole("button", { name: "立即安装" })).toBeInTheDocument();
      });
      fireEvent.click(screen.getByRole("button", { name: "立即安装" }));
      await waitFor(() => {
        expect(useShellStore.getState().toasts.length).toBeGreaterThan(0);
      });
      vi.advanceTimersByTime(700);
      expect(closeSpy).toHaveBeenCalledTimes(1);
    } finally {
      delete window.electronDesktop;
    }
  });

  it("does not close Electron when open-installer falls back to directory or unverified", async () => {
    const closeSpy = vi.fn().mockResolvedValue({ ok: true });
    window.electronDesktop = { window_close: closeSpy };
    try {
      vi.spyOn(api, "apiGet").mockImplementation(async (path: string) => {
        if (path.startsWith("/api/system/update/check")) {
          return {
            has_update: true,
            current_version: "1.0.2",
            latest_version: "1.0.4",
            download_url: "https://github.com/example/setup.exe",
          };
        }
        if (path === "/api/system/update/download/status") {
          return { status: "completed", progress_pct: 100, sha256_verified: false };
        }
        return {};
      });
      vi.spyOn(api, "apiSend").mockImplementation(async (_m, path: string) => {
        if (path === "/api/system/update/download") return { ok: true };
        if (path === "/api/system/update/open-installer") {
          return { ok: true, mode: "directory", unverified: true, message: "未通过 SHA-256 校验" };
        }
        return { ok: true };
      });

      render(<UpdateBanner />);
      vi.advanceTimersByTime(1600);
      await waitFor(() => {
        expect(screen.getByText(/1\.0\.4/)).toBeInTheDocument();
      });
      fireEvent.click(screen.getByRole("button", { name: "一键下载" }));
      await waitFor(() => {
        expect(screen.getByRole("button", { name: "立即安装" })).toBeInTheDocument();
      });
      fireEvent.click(screen.getByRole("button", { name: "立即安装" }));
      await waitFor(() => {
        expect(useShellStore.getState().toasts.some((t) => t.title === "安全提示")).toBe(true);
      });
      vi.advanceTimersByTime(1000);
      expect(closeSpy).not.toHaveBeenCalled();
    } finally {
      delete window.electronDesktop;
    }
  });
});
