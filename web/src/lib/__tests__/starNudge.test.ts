/**
 * starNudge 状态机单元测试：验证一次性提示阈值、升级触发、Star/关闭永久抑制与损坏数据恢复。
 */

import { beforeEach, describe, expect, it } from "vitest";
import {
  dismissStarNudge,
  markStarred,
  readStarNudgeState,
  recordAppLaunch,
  shouldShowStarNudge,
  STAR_NUDGE_STORAGE_KEY,
} from "../starNudge";

describe("starNudge state machine", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("首次启动不触发提示，且满足 3 个不同自然日与 5 次启动后才触发", () => {
    const day1 = new Date(2027, 0, 1, 10, 0, 0);
    const day2 = new Date(2027, 0, 2, 10, 0, 0);
    const day3 = new Date(2027, 0, 3, 10, 0, 0);

    let res = recordAppLaunch("1.1.0", day1);
    expect(res.upgraded).toBe(false);
    expect(shouldShowStarNudge(res.state, res.upgraded)).toBe(false);

    res = recordAppLaunch("1.1.0", day1);
    expect(shouldShowStarNudge(res.state, res.upgraded)).toBe(false);

    res = recordAppLaunch("1.1.0", day2);
    res = recordAppLaunch("1.1.0", day2);
    expect(res.state.launchCount).toBe(4);
    expect(res.state.activeDays.length).toBe(2);
    expect(shouldShowStarNudge(res.state, res.upgraded)).toBe(false);

    res = recordAppLaunch("1.1.0", day3);
    expect(res.state.launchCount).toBe(5);
    expect(res.state.activeDays.length).toBe(3);
    expect(shouldShowStarNudge(res.state, res.upgraded)).toBe(true);
  });

  it("点击去点 Star 后标记 starred 与 dismissed，后续即使升级也永不再提示", () => {
    recordAppLaunch("1.1.0", new Date(2027, 0, 1));
    const afterStar = markStarred();
    expect(afterStar.starred).toBe(true);
    expect(afterStar.dismissed).toBe(true);

    const afterUpgrade = recordAppLaunch("1.2.0", new Date(2027, 0, 5));
    expect(afterUpgrade.upgraded).toBe(true);
    expect(shouldShowStarNudge(afterUpgrade.state, afterUpgrade.upgraded)).toBe(false);
  });

  it("点击不再提示后永久抑制", () => {
    recordAppLaunch("1.1.0", new Date(2027, 0, 1));
    const afterDismiss = dismissStarNudge();
    expect(afterDismiss.dismissed).toBe(true);
    expect(afterDismiss.starred).toBe(false);

    const afterUpgrade = recordAppLaunch("1.3.0", new Date(2027, 0, 9));
    expect(shouldShowStarNudge(afterUpgrade.state, afterUpgrade.upgraded)).toBe(false);
  });

  it("未抑制时版本号变化会触发一次提示", () => {
    recordAppLaunch("1.1.0", new Date(2027, 0, 1));
    const res = recordAppLaunch("1.1.1", new Date(2027, 0, 1));
    expect(res.upgraded).toBe(true);
    expect(shouldShowStarNudge(res.state, res.upgraded)).toBe(true);
  });

  it("localStorage JSON 损坏时安全回退到初始状态", () => {
    window.localStorage.setItem(STAR_NUDGE_STORAGE_KEY, "{broken-json");
    const state = readStarNudgeState();
    expect(state).toEqual({
      launchCount: 0,
      activeDays: [],
      starred: false,
      dismissed: false,
      lastSeenVersion: "",
    });
  });
});
