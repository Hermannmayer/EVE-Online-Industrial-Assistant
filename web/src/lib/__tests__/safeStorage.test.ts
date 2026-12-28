/** safeStorage 单元测试：验证正常读写删及存储异常时的安全降级。 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { safeStorageGet, safeStorageRemove, safeStorageSet } from "../safeStorage";

describe("safeStorage", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("正常写入、读取与删除键值", () => {
    expect(safeStorageSet("k1", "v1")).toBe(true);
    expect(safeStorageGet("k1")).toBe("v1");
    expect(safeStorageRemove("k1")).toBe(true);
    expect(safeStorageGet("k1")).toBeNull();
  });

  it("getItem 抛出异常时返回 null 且不向上抛出", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("SecurityError");
    });
    expect(safeStorageGet("k1")).toBeNull();
  });

  it("setItem 抛出 QuotaExceededError 时返回 false 且不向上抛出", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      const err = new Error("quota exceeded");
      err.name = "QuotaExceededError";
      throw err;
    });
    expect(safeStorageSet("k1", "v1")).toBe(false);
  });

  it("removeItem 抛出异常时返回 false 且不向上抛出", () => {
    vi.spyOn(Storage.prototype, "removeItem").mockImplementation(() => {
      throw new Error("Storage unavailable");
    });
    expect(safeStorageRemove("k1")).toBe(false);
  });
});
