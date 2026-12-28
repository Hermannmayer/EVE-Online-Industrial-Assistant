import { describe, it, expect, vi, beforeEach } from "vitest";
import { apiUrl, apiEventSourceUrl, apiGet, apiSend, fmtEvePrice, fmtIsk, fmtNum } from "../api";
import { _resetBackendAuthForTest } from "../desktop";

describe("api utilities & EVE 4-sig-fig price formatting", () => {
  beforeEach(() => {
    _resetBackendAuthForTest();
    delete (window as unknown as Record<string, unknown>).electronDesktop;
  });

  it("injects X-App-Token and builds EventSource query URL", async () => {
    (window as unknown as Record<string, unknown>).electronDesktop = {
      apiBaseUrl: "http://127.0.0.1:8765/",
      apiToken: "tok-123",
    };

    expect(apiUrl("/api/health")).toBe("http://127.0.0.1:8765/api/health");
    expect(apiEventSourceUrl("/api/events")).toBe("http://127.0.0.1:8765/api/events?token=tok-123");
    expect(apiEventSourceUrl("/api/events?a=1")).toBe("http://127.0.0.1:8765/api/events?a=1&token=tok-123");

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(
      async () => new Response(JSON.stringify({ ok: true }), { status: 200 })
    );
    const ac = new AbortController();
    await apiGet("/api/ping", { signal: ac.signal });
    const [url, init] = fetchSpy.mock.calls[0]!;
    expect(url).toBe("http://127.0.0.1:8765/api/ping");
    expect((init?.headers as Headers).get("X-App-Token")).toBe("tok-123");
    expect(init?.signal).toBe(ac.signal);

    await apiSend("POST", "/api/items", { x: 1 }, { signal: ac.signal });
    const [, postInit] = fetchSpy.mock.calls[1]!;
    expect(postInit?.method).toBe("POST");
    expect(postInit?.signal).toBe(ac.signal);
    expect(postInit?.body).toBe(JSON.stringify({ x: 1 }));
  });

  it("formats EVE prices to 4 significant digits with 0.01 floor", () => {
    expect(fmtEvePrice(0)).toBe("0");
    expect(fmtEvePrice(0.004)).toBe("0.01");
    expect(fmtEvePrice(9.999)).toBe("10");
    expect(fmtEvePrice(100.0)).toBe("100");
    expect(fmtEvePrice(1000.0)).toBe("1000");
    expect(fmtEvePrice(123456)).toBe("123500");
    expect(fmtEvePrice(12345678)).toBe("12350000");
    expect(fmtEvePrice(Number.NaN)).toBe("—");
    expect(fmtEvePrice(null)).toBe("—");
  });

  it("formats ISK and numbers safely across magnitudes", () => {
    expect(fmtIsk(1_500_000_000)).toBe("1.50B");
    expect(fmtIsk(2_500_000)).toBe("2.50M");
    expect(fmtIsk(15_000)).toBe("15.0K");
    expect(fmtIsk(null)).toBe("—");
    expect(fmtNum(undefined)).toBe("—");
    expect(fmtNum(Number.NaN)).toBe("—");
  });

  it("deduplicates concurrent apiGet calls without AbortSignal and isolates signaled calls", async () => {
    let resolveFirst: ((r: Response) => void) | null = null;
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(
      () =>
        new Promise<Response>((resolve) => {
          resolveFirst = resolve;
        })
    );

    const p1 = apiGet<{ v: number }>("/api/test/dedup");
    const p2 = apiGet<{ v: number }>("/api/test/dedup");
    expect(fetchSpy).toHaveBeenCalledTimes(1);

    resolveFirst!(new Response(JSON.stringify({ v: 42 }), { status: 200 }));
    const [r1, r2] = await Promise.all([p1, p2]);
    expect(r1).toEqual({ v: 42 });
    expect(r2).toEqual({ v: 42 });

    fetchSpy.mockImplementation(async () => new Response(JSON.stringify({ v: 99 }), { status: 200 }));
    const r3 = await apiGet<{ v: number }>("/api/test/dedup");
    expect(r3).toEqual({ v: 99 });
    expect(fetchSpy).toHaveBeenCalledTimes(2);

    const ac = new AbortController();
    await Promise.all([
      apiGet("/api/test/dedup"),
      apiGet("/api/test/dedup", { signal: ac.signal }),
    ]);
    expect(fetchSpy).toHaveBeenCalledTimes(4);
  });

  it("queues requests until backend_ready arrives, supports AbortSignal, and switches port on restart", async () => {
    let pushReady: ((auth: { apiBaseUrl: string; apiToken: string }) => void) | null = null;
    (window as unknown as Record<string, unknown>).electronDesktop = {
      apiBaseUrl: "",
      apiToken: "",
      on_backend_ready: (cb: (auth: { apiBaseUrl: string; apiToken: string }) => void) => {
        pushReady = cb;
        return () => {
          if (pushReady === cb) pushReady = null;
        };
      },
    };

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(
      async () => new Response(JSON.stringify({ ok: true }), { status: 200 })
    );

    const ac = new AbortController();
    const abortedPromise = apiGet("/api/aborted", { signal: ac.signal });
    ac.abort();
    await expect(abortedPromise).rejects.toThrow();

    const pending = apiGet("/api/queued");
    expect(fetchSpy).not.toHaveBeenCalled();

    pushReady!({ apiBaseUrl: "http://127.0.0.1:18111", apiToken: "tok-a" });
    await pending;
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(fetchSpy.mock.calls[0]![0]).toBe("http://127.0.0.1:18111/api/queued");
    expect((fetchSpy.mock.calls[0]![1]?.headers as Headers).get("X-App-Token")).toBe("tok-a");

    pushReady!({ apiBaseUrl: "http://127.0.0.1:18222", apiToken: "tok-b" });
    await apiGet("/api/after-restart");
    expect(fetchSpy.mock.calls[1]![0]).toBe("http://127.0.0.1:18222/api/after-restart");
    expect((fetchSpy.mock.calls[1]![1]?.headers as Headers).get("X-App-Token")).toBe("tok-b");
  });
});
