import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import {
  clearAiPopoutAlive,
  isAiPopoutAlive,
  markAiPopoutAlive,
  publishAiBridge,
  subscribeAiBridge,
  type AiBridgeMessage,
} from "../aiBridge";

describe("aiBridge cross-window communication", () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("tracks popout liveness with 8000ms TTL", () => {
    const t0 = new Date("2026-01-01T00:00:00Z").getTime();
    vi.setSystemTime(t0);
    expect(isAiPopoutAlive()).toBe(false);

    markAiPopoutAlive();
    expect(isAiPopoutAlive()).toBe(true);

    vi.setSystemTime(t0 + 7999);
    expect(isAiPopoutAlive()).toBe(true);

    vi.setSystemTime(t0 + 8001);
    expect(isAiPopoutAlive()).toBe(false);

    markAiPopoutAlive();
    clearAiPopoutAlive();
    expect(isAiPopoutAlive()).toBe(false);
  });

  it("dispatches storage events, deduplicates envelope ids, and ignores malformed JSON", () => {
    const received: AiBridgeMessage[] = [];
    const unsub = subscribeAiBridge((msg) => received.push(msg));

    const msg: AiBridgeMessage = { type: "ai_session_sync", sessionId: "s-1", ts: Date.now() };
    const payload = JSON.stringify({ id: "env-dedup-1", msg });
    window.dispatchEvent(new StorageEvent("storage", { key: "eve-ai-bridge:msg", newValue: payload }));
    window.dispatchEvent(new StorageEvent("storage", { key: "eve-ai-bridge:msg", newValue: payload }));
    window.dispatchEvent(new StorageEvent("storage", { key: "eve-ai-bridge:msg", newValue: "{broken" }));
    window.dispatchEvent(new StorageEvent("storage", { key: "other-key", newValue: payload }));

    expect(received).toHaveLength(1);
    expect(received[0]).toEqual(msg);

    unsub();
    const payload2 = JSON.stringify({ id: "env-dedup-2", msg });
    window.dispatchEvent(new StorageEvent("storage", { key: "eve-ai-bridge:msg", newValue: payload2 }));
    expect(received).toHaveLength(1);
  });

  it("handles localStorage QuotaExceededError gracefully when publishing", () => {
    const setSpy = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("QuotaExceededError");
    });
    expect(() =>
      publishAiBridge({ type: "ai_popout_opened", sessionId: "s-2", ts: Date.now() })
    ).not.toThrow();
    expect(setSpy).toHaveBeenCalled();
  });

  it("evicts old envelope ids past 64-entry cap", () => {
    const received: string[] = [];
    const unsub = subscribeAiBridge((msg) => {
      if (msg.type === "ai_session_sync") received.push(msg.sessionId);
    });

    for (let i = 0; i < 66; i += 1) {
      const payload = JSON.stringify({
        id: `cap-${i}`,
        msg: { type: "ai_session_sync", sessionId: `s-${i}`, ts: i },
      });
      window.dispatchEvent(new StorageEvent("storage", { key: "eve-ai-bridge:msg", newValue: payload }));
    }
    const replayFirst = JSON.stringify({
      id: "cap-0",
      msg: { type: "ai_session_sync", sessionId: "s-0-replay", ts: 99 },
    });
    window.dispatchEvent(new StorageEvent("storage", { key: "eve-ai-bridge:msg", newValue: replayFirst }));
    expect(received).toContain("s-0-replay");
    unsub();
  });
});
