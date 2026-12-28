import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { renderHook, act, waitFor } from "@testing-library/react";
import { useCharSettings } from "../useCharSettings";
import * as api from "../../../../lib/api";
import { useShellStore } from "../../../../stores/useShellStore";

function createDeferred<T>() {
  let resolve!: (val: T) => void;
  let reject!: (err: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("useCharSettings (Batch 0.2 /calc-market race guard & standings payload)", () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    useShellStore.setState({ activeDialog: "char-settings", toasts: [] });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("drops stale out-of-order /calc-market responses and sends standings key", async () => {
    const d1 = createDeferred<Record<string, unknown>>();
    const d2 = createDeferred<Record<string, unknown>>();
    const payloads: unknown[] = [];
    let callIdx = 0;

    vi.spyOn(api, "apiGet").mockImplementation(async (path: string) => {
      if (path === "/api/system/characters/schema") {
        return {
          categories: [{ name: "Trade", icon: "coin", skills: ["Accounting"] }],
          implants: [],
          trade_hubs: [{ key: "jita", name: "Jita", faction_label: "F", corp_label: "C" }],
        };
      }
      if (path === "/api/system/characters") {
        return {
          names: ["main"],
          data: {
            characters: {
              main: {
                skills: { Accounting: 3 },
                market: { jita: { faction_standing: 1, corp_standing: 1 } },
                implants: [null, null, null],
              },
            },
          },
        };
      }
      return {};
    });

    vi.spyOn(api, "apiSend").mockImplementation(async (_m, path: string, body?: unknown) => {
      if (path === "/api/system/characters/calc-market") {
        payloads.push(body);
        callIdx += 1;
        return callIdx === 1 ? d1.promise : d2.promise;
      }
      return {};
    });

    const { result } = renderHook(() => useCharSettings());

    await waitFor(() => {
      expect(result.current.names).toEqual(["main"]);
    });

    await act(async () => {
      vi.advanceTimersByTime(250);
    });
    await waitFor(() => {
      expect(callIdx).toBe(1);
    });
    expect(payloads[0]).toHaveProperty("standings");

    await act(async () => {
      result.current.setSkillLevel("Accounting", 5);
    });
    await act(async () => {
      vi.advanceTimersByTime(250);
    });
    await waitFor(() => {
      expect(callIdx).toBe(2);
    });

    await act(async () => {
      d2.resolve({ results: { jita: "NEW_FEE" } });
      await d2.promise;
    });
    expect(result.current.marketResults.jita).toBe("NEW_FEE");

    await act(async () => {
      d1.resolve({ results: { jita: "STALE_FEE" } });
      await d1.promise;
    });
    expect(result.current.marketResults.jita).toBe("NEW_FEE");
  });
});
