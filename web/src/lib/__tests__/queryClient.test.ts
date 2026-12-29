/** queryClient 单元测试：验证缓存命中、并发去重、forceFresh 与按域精确失效。 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { appQueryClient, fetchCached, invalidateQueriesForPath, STALE_TIME } from "../queryClient";

describe("queryClient", () => {
  beforeEach(() => {
    appQueryClient.clear();
  });

  it("在 staleTime 内二次调用命中缓存，queryFn 仅执行一次", async () => {
    const fn = vi.fn().mockResolvedValue({ total: 3 });
    const first = await fetchCached(["industry", "plans", "all"], fn, STALE_TIME.PLANS);
    const second = await fetchCached(["industry", "plans", "all"], fn, STALE_TIME.PLANS);
    expect(first).toEqual({ total: 3 });
    expect(second).toEqual({ total: 3 });
    expect(fn).toHaveBeenCalledTimes(1);
  });

  it("并发调用相同 queryKey 自动去重", async () => {
    const fn = vi.fn().mockImplementation(
      () => new Promise<{ ok: boolean }>((resolve) => setTimeout(() => resolve({ ok: true }), 10))
    );
    const [a, b] = await Promise.all([
      fetchCached(["pulse", "watchlist", "all"], fn, STALE_TIME.MARKET),
      fetchCached(["pulse", "watchlist", "all"], fn, STALE_TIME.MARKET),
    ]);
    expect(a).toEqual({ ok: true });
    expect(b).toEqual({ ok: true });
    expect(fn).toHaveBeenCalledTimes(1);
  });

  it("forceFresh 为 true 时跳过新鲜缓存并重新拉取", async () => {
    let seq = 0;
    const fn = vi.fn().mockImplementation(async () => ({ seq: ++seq }));
    const first = await fetchCached(["industry", "plans", "ready"], fn, STALE_TIME.PLANS);
    const refreshed = await fetchCached(["industry", "plans", "ready"], fn, STALE_TIME.PLANS, true);
    expect(first).toEqual({ seq: 1 });
    expect(refreshed).toEqual({ seq: 2 });
    expect(fn).toHaveBeenCalledTimes(2);
  });

  it("invalidateQueriesForPath 仅失效对应域而不影响其他域", async () => {
    const indFn = vi.fn().mockResolvedValue("ind-v1");
    const pulseFn = vi.fn().mockResolvedValue("pulse-v1");
    await fetchCached(["industry", "plans", "1"], indFn, STALE_TIME.PLANS);
    await fetchCached(["pulse", "watchlist", "1"], pulseFn, STALE_TIME.MARKET);

    invalidateQueriesForPath("/api/industry/plans/1?force=1");

    await fetchCached(["industry", "plans", "1"], indFn, STALE_TIME.PLANS);
    await fetchCached(["pulse", "watchlist", "1"], pulseFn, STALE_TIME.MARKET);
    expect(indFn).toHaveBeenCalledTimes(2);
    expect(pulseFn).toHaveBeenCalledTimes(1);
  });

  it("跨领域写操作联动失效受影响的缓存域（机库/数据同步/查询域）", async () => {
    const hangarsFn = vi.fn().mockResolvedValue(["h1"]);
    const queryFn = vi.fn().mockResolvedValue({ ok: true });
    const pulseFn = vi.fn().mockResolvedValue({ ok: true });

    await fetchCached(["inventory", "hangars"], hangarsFn, STALE_TIME.CATALOG);
    await fetchCached(["query", "item-materials", 34], queryFn, STALE_TIME.MARKET);
    await fetchCached(["pulse", "watchlist", "all"], pulseFn, STALE_TIME.MARKET);

    invalidateQueriesForPath("/api/system/hangars/1");
    await fetchCached(["inventory", "hangars"], hangarsFn, STALE_TIME.CATALOG);
    await fetchCached(["pulse", "watchlist", "all"], pulseFn, STALE_TIME.MARKET);
    expect(hangarsFn).toHaveBeenCalledTimes(2);
    expect(pulseFn).toHaveBeenCalledTimes(1);

    invalidateQueriesForPath("/api/system/data-sync/prices?force=true");
    await fetchCached(["query", "item-materials", 34], queryFn, STALE_TIME.MARKET);
    await fetchCached(["pulse", "watchlist", "all"], pulseFn, STALE_TIME.MARKET);
    expect(queryFn).toHaveBeenCalledTimes(2);
    expect(pulseFn).toHaveBeenCalledTimes(2);
  });

  it("估值域写操作联动失效 estimate/inventory/industry 而不影响 commerce", async () => {
    const estFn = vi.fn().mockResolvedValue({ ok: true });
    const invFn = vi.fn().mockResolvedValue({ ok: true });
    const comFn = vi.fn().mockResolvedValue({ ok: true });

    await fetchCached(["estimate", "summary"], estFn, STALE_TIME.MARKET);
    await fetchCached(["inventory", "items", 1], invFn, STALE_TIME.PLANS);
    await fetchCached(["commerce", "trade-cart"], comFn, STALE_TIME.PLANS);

    invalidateQueriesForPath("/api/estimate/add-to-hangar");
    await fetchCached(["estimate", "summary"], estFn, STALE_TIME.MARKET);
    await fetchCached(["inventory", "items", 1], invFn, STALE_TIME.PLANS);
    await fetchCached(["commerce", "trade-cart"], comFn, STALE_TIME.PLANS);

    expect(estFn).toHaveBeenCalledTimes(2);
    expect(invFn).toHaveBeenCalledTimes(2);
    expect(comFn).toHaveBeenCalledTimes(1);
  });
});
