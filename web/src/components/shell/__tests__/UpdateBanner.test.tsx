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
          release_notes: "## 更新内容\n- **修复** 关键问题\n\n---\n\n### 下载与开箱安装\n- **未签名提示**：SmartScreen 提示\n- `Get-FileHash` SHA256SUMS.txt",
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
        return { ok: true, mode: "installer", silent: true };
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

    fireEvent.click(screen.getByRole("button", { name: /查看更新说明|Release notes/ }));
    expect(screen.getByText("修复")).toBeInTheDocument();
    expect(screen.getByText(/安装说明与手动校验|Install guide & manual checksum/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "打开 Release 页" }));
    expect(openSpy).toHaveBeenCalledWith(
      "https://github.com/example/releases/v1.0.2",
      "_blank",
      "noopener,noreferrer"
    );

    fireEvent.click(screen.getByRole("button", { name: "一键下载" }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /立即安装并重启|Install & Restart/ })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /立即安装并重启|Install & Restart/ }));
    fireEvent.click(screen.getByRole("button", { name: /打开安装包目录|Open Installer Folder/ }));
    await waitFor(() => {
      expect(sendSpy).toHaveBeenCalledWith("POST", "/api/system/update/open-installer", { silent: true });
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
        if (path === "/api/system/update/open-installer") return { ok: true, mode: "installer", silent: true };
        return { ok: true };
      });

      render(<UpdateBanner />);
      vi.advanceTimersByTime(1600);
      await waitFor(() => {
        expect(screen.getByText(/1\.0\.3/)).toBeInTheDocument();
      });
      fireEvent.click(screen.getByRole("button", { name: "一键下载" }));
      await waitFor(() => {
        expect(screen.getByRole("button", { name: /立即安装并重启|Install & Restart/ })).toBeInTheDocument();
      });
      fireEvent.click(screen.getByRole("button", { name: /立即安装并重启|Install & Restart/ }));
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
        expect(screen.getByRole("button", { name: /立即安装并重启|Install & Restart/ })).toBeInTheDocument();
      });
      fireEvent.click(screen.getByRole("button", { name: /立即安装并重启|Install & Restart/ }));
      await waitFor(() => {
        expect(useShellStore.getState().toasts.some((t) => t.title === "安全提示")).toBe(true);
      });
      vi.advanceTimersByTime(1000);
      expect(closeSpy).not.toHaveBeenCalled();
    } finally {
      delete window.electronDesktop;
    }
  });

  it("shows install action immediately when already_downloaded is true", async () => {
    vi.spyOn(api, "apiGet").mockImplementation(async (path: string) => {
      if (path.startsWith("/api/system/update/check")) {
        return {
          has_update: true,
          current_version: "1.0.4",
          latest_version: "1.0.5",
          already_downloaded: true,
          download_url: "https://github.com/example/setup.exe",
        };
      }
      return {};
    });

    render(<UpdateBanner />);
    vi.advanceTimersByTime(1600);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /立即安装并重启|Install & Restart/ })).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: "一键下载" })).not.toBeInTheDocument();
  });

  it("displays speed/ETA during download and triggers cancel API on click", async () => {
    vi.spyOn(api, "apiGet").mockImplementation(async (path: string) => {
      if (path.startsWith("/api/system/update/check")) {
        return {
          has_update: true,
          current_version: "1.0.4",
          latest_version: "1.0.6",
          download_url: "https://github.com/example/setup.exe",
        };
      }
      if (path === "/api/system/update/download/status") {
        return {
          status: "downloading",
          progress_pct: 40,
          downloaded_bytes: 40 * 1024 * 1024,
          total_bytes: 100 * 1024 * 1024,
          speed_bps: 5 * 1024 * 1024,
          eta_seconds: 12,
          resumed: true,
          mirror_label: "hk.gh-proxy.com",
          attempt: 1,
          total_attempts: 6,
        };
      }
      return {};
    });
    const sendSpy = vi.spyOn(api, "apiSend").mockImplementation(async (_m, path: string) => {
      if (path === "/api/system/update/download") return { ok: true };
      if (path === "/api/system/update/download/cancel") return { ok: true, status: "cancelled" };
      return { ok: true };
    });

    render(<UpdateBanner />);
    vi.advanceTimersByTime(1600);
    await waitFor(() => {
      expect(screen.getByText(/1\.0\.6/)).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "一键下载" }));

    await waitFor(() => {
      expect(screen.getByText(/5\.00 MB\/s/)).toBeInTheDocument();
      expect(screen.getByText(/40\.0 MB\/100\.0 MB/)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /取消下载|Cancel/ }));
    await waitFor(() => {
      expect(sendSpy).toHaveBeenCalledWith("POST", "/api/system/update/download/cancel");
    });
  });

  it("starts a cancellable 3s countdown when auto-install is checked", async () => {
    const closeSpy = vi.fn().mockResolvedValue({ ok: true });
    window.electronDesktop = { window_close: closeSpy };
    try {
      vi.spyOn(api, "apiGet").mockImplementation(async (path: string) => {
        if (path.startsWith("/api/system/update/check")) {
          return {
            has_update: true,
            current_version: "1.0.5",
            latest_version: "1.0.7",
            download_url: "https://github.com/example/setup.exe",
          };
        }
        if (path === "/api/system/update/download/status") {
          return { status: "completed", progress_pct: 100, sha256_verified: true };
        }
        return {};
      });
      const sendSpy = vi.spyOn(api, "apiSend").mockImplementation(async (_m, path: string) => {
        if (path === "/api/system/update/download") return { ok: true };
        if (path === "/api/system/update/open-installer") return { ok: true, mode: "installer", silent: true };
        return { ok: true };
      });

      render(<UpdateBanner />);
      vi.advanceTimersByTime(1600);
      await waitFor(() => {
        expect(screen.getByText(/1\.0\.7/)).toBeInTheDocument();
      });

      const checkbox = screen.getByRole("checkbox");
      fireEvent.click(checkbox);
      fireEvent.click(screen.getByRole("button", { name: "一键下载" }));

      await waitFor(() => {
        expect(screen.getByRole("button", { name: /取消自动安装|Cancel/ })).toBeInTheDocument();
      });

      fireEvent.click(screen.getByRole("button", { name: /取消自动安装|Cancel/ }));
      vi.advanceTimersByTime(4000);
      expect(sendSpy).not.toHaveBeenCalledWith("POST", "/api/system/update/open-installer", { silent: true });
      expect(closeSpy).not.toHaveBeenCalled();
    } finally {
      delete window.electronDesktop;
    }
  });
});
