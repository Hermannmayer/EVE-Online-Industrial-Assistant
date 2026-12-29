import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "../../../i18n";
import { AppraisalPopoutWindow, isNonEveNoiseText } from "../AppraisalPopoutWindow";

const apiSendMock = vi.fn();
const readFromClipboardMock = vi.fn();

vi.mock("../../../lib/api", () => ({
  apiSend: (...args: unknown[]) => apiSendMock(...args),
}));

vi.mock("../../../lib/desktop", () => ({
  readFromClipboard: () => readFromClipboardMock(),
  subscribeWindowEvent: () => () => {},
  closeToolWindow: vi.fn(),
  copyToClipboard: vi.fn().mockResolvedValue(true),
  formatBlueprintGameName: (v: string) => v,
}));

describe("AppraisalPopoutWindow", () => {
  beforeEach(async () => {
    vi.clearAllMocks();
    window.localStorage.clear();
    await i18n.changeLanguage("en-US");
  });

  it("detects non-EVE clipboard noise accurately", () => {
    expect(isNonEveNoiseText("")).toBe(true);
    expect(isNonEveNoiseText("https://example.com/foo")).toBe(true);
    expect(isNonEveNoiseText('{"foo":"bar"}')).toBe(true);
    expect(isNonEveNoiseText("Tritanium\t1000")).toBe(false);
    expect(isNonEveNoiseText("Rifter x2")).toBe(false);
  });

  it("blocks URL noise until user clicks Force Parse, then renders appraisal totals", async () => {
    readFromClipboardMock.mockResolvedValue("https://example.com/page");
    apiSendMock.mockResolvedValue({
      items: [
        {
          matched: true,
          type_id: 34,
          name: "Tritanium",
          raw_name: "Tritanium",
          qty: 1000,
          sell_total: 4500,
          buy_total: 4200,
        },
      ],
      totals: {
        volume: 10,
        sell: 4500,
        buy: 4200,
        avg: 4350,
        refine: 0,
        row_count: 1,
        matched_count: 1,
        unmatched_count: 0,
        refinable_count: 0,
      },
    });

    render(<AppraisalPopoutWindow />);
    await waitFor(() => {
      expect(screen.getByText("windows.appraisal.noiseHint")).toBeInTheDocument();
    });
    expect(apiSendMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "windows.appraisal.forceParse" }));
    await waitFor(() => {
      expect(apiSendMock).toHaveBeenCalledWith(
        "POST",
        "/api/estimate/parse",
        expect.objectContaining({ text: "https://example.com/page", hub: "Jita", discount: 1 }),
        expect.objectContaining({ signal: expect.any(AbortSignal) })
      );
      expect(screen.getByText("Tritanium")).toBeInTheDocument();
    });
  });
});
