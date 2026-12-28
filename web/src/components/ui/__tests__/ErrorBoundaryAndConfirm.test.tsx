import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import React from "react";
import { ErrorBoundary } from "../ErrorBoundary";
import { RhineConfirmHost } from "../RhineConfirmHost";
import { useShellStore } from "../../../stores/useShellStore";

const Boom: React.FC = () => {
  throw new Error("boom-render");
};

describe("ErrorBoundary and RhineConfirmHost", () => {
  beforeEach(() => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    useShellStore.setState({
      confirmDialog: { open: false, message: "", resolve: null },
    });
  });

  it("renders alert fallback when child throws", () => {
    render(
      <ErrorBoundary>
        <Boom />
      </ErrorBoundary>
    );
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.getByText(/boom-render/)).toBeInTheDocument();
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
