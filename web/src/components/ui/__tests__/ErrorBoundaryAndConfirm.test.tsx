import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import React from "react";
import { ErrorBoundary, buildErrorDiagnosticReport } from "../ErrorBoundary";
import { RhineConfirmHost } from "../RhineConfirmHost";
import { useShellStore } from "../../../stores/useShellStore";
import pkg from "../../../../package.json";

const Boom: React.FC = () => {
  throw new Error("boom-render token=secret-abc C:\\Users\\Alice\\secret");
};

describe("ErrorBoundary and RhineConfirmHost", () => {
  beforeEach(() => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    useShellStore.setState({
      confirmDialog: { open: false, message: "", resolve: null },
    });
  });

  it("renders alert fallback when child throws and copies sanitized diagnostics", async () => {
    const writeClipboard = vi.fn().mockResolvedValue({ ok: true });
    const openExternal = vi.fn().mockResolvedValue({ ok: true });
    window.electronDesktop = {
      write_clipboard: writeClipboard,
      open_external_url: openExternal,
    };
    window.history.replaceState({}, "", "/industry/plans");

    render(
      <ErrorBoundary>
        <Boom />
      </ErrorBoundary>
    );
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.getByText(/boom-render/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /复制诊断信息|Copy diagnostics/ }));
    await waitFor(() => expect(writeClipboard).toHaveBeenCalledTimes(1));

    const payload = writeClipboard.mock.calls[0][0] as string;
    expect(payload).toContain(pkg.version);
    expect(payload).toContain("/industry/plans");
    expect(payload).toContain("boom-render");
    expect(payload).not.toContain("secret-abc");
    expect(payload).not.toContain("Alice");

    fireEvent.click(screen.getByRole("button", { name: /反馈此问题|Report issue/ }));
    expect(openExternal).toHaveBeenCalledWith(
      "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/issues/new"
    );
  });

  it("truncates componentStack to 15 lines in diagnostic report", () => {
    const longStack = Array.from({ length: 25 }, (_, i) => `at Comp${i} (/Users/bob/app.tsx:${i + 1})`).join("\n");
    const report = buildErrorDiagnosticReport({
      error: new Error("stack-check"),
      componentStack: longStack,
      route: "/market",
      isDesktop: false,
    });
    expect(report).toContain("Environment: Web");
    expect(report).toContain("Comp14");
    expect(report).not.toContain("Comp15");
    expect(report).not.toContain("/Users/bob");
  });

  it("resolves confirm promise true on confirm and false on cancel", async () => {
    render(<RhineConfirmHost />);
    const p1 = useShellStore.getState().openConfirm({
      title: "Delete Item",
      message: "Sure?",
      confirmText: "Yes",
      cancelText: "No",
    });
    expect(await screen.findByText("Sure?")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Yes" }));
    expect(await p1).toBe(true);

    const p2 = useShellStore.getState().openConfirm({
      title: "Delete Item 2",
      message: "Cancel me?",
      confirmText: "Yes",
      cancelText: "No",
    });
    expect(await screen.findByText("Cancel me?")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "No" }));
    expect(await p2).toBe(false);
  });
});
