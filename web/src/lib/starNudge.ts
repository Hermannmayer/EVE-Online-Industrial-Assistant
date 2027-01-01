/**
 * GitHub Star 一次性轻提示状态机：纯本地持久化，满足活跃阈值或版本升级后最多提示一次。
 */

import { safeStorageGet, safeStorageSet } from "./safeStorage";

export const STAR_NUDGE_STORAGE_KEY = "eve_github_star_nudge_v1";
const MAX_ACTIVE_DAYS = 10;

export interface StarNudgeState {
  launchCount: number;
  activeDays: string[];
  starred: boolean;
  dismissed: boolean;
  lastSeenVersion: string;
}

export interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

function defaultState(): StarNudgeState {
  return {
    launchCount: 0,
    activeDays: [],
    starred: false,
    dismissed: false,
    lastSeenVersion: "",
  };
}

function formatLocalDay(date: Date): string {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, "0");
  const d = String(date.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function readRaw(storage?: StorageLike): string | null {
  if (storage) {
    try {
      return storage.getItem(STAR_NUDGE_STORAGE_KEY);
    } catch {
      return null;
    }
  }
  return safeStorageGet(STAR_NUDGE_STORAGE_KEY);
}

function writeRaw(value: string, storage?: StorageLike): void {
  if (storage) {
    try {
      storage.setItem(STAR_NUDGE_STORAGE_KEY, value);
    } catch {
      // ignore storage quota errors
    }
    return;
  }
  safeStorageSet(STAR_NUDGE_STORAGE_KEY, value);
}

/** 读取并规范化本地 Star 提示状态，损坏 JSON 时回退到初始状态。 */
export function readStarNudgeState(storage?: StorageLike): StarNudgeState {
  const raw = readRaw(storage);
  if (!raw) return defaultState();
  try {
    const parsed = JSON.parse(raw) as Partial<StarNudgeState>;
    const launchCount =
      typeof parsed.launchCount === "number" && Number.isFinite(parsed.launchCount) && parsed.launchCount >= 0
        ? Math.floor(parsed.launchCount)
        : 0;
    const activeDays = Array.isArray(parsed.activeDays)
      ? Array.from(
          new Set(parsed.activeDays.filter((item): item is string => typeof item === "string" && item.length > 0))
        ).slice(-MAX_ACTIVE_DAYS)
      : [];
    return {
      launchCount,
      activeDays,
      starred: parsed.starred === true,
      dismissed: parsed.dismissed === true,
      lastSeenVersion: typeof parsed.lastSeenVersion === "string" ? parsed.lastSeenVersion.trim() : "",
    };
  } catch {
    return defaultState();
  }
}

/** 写入并持久化 Star 提示状态。 */
function saveStarNudgeState(state: StarNudgeState, storage?: StorageLike): StarNudgeState {
  writeRaw(JSON.stringify(state), storage);
  return state;
}

/**
 * 记录一次应用启动并检测是否刚完成版本升级。
 * 若提供非空 currentVersion 且与上次记录不同，则 upgraded 为 true。
 */
export function recordAppLaunch(
  currentVersion: string,
  now: Date = new Date(),
  storage?: StorageLike
): { state: StarNudgeState; upgraded: boolean } {
  const prev = readStarNudgeState(storage);
  const today = formatLocalDay(now);
  const normalizedVer = String(currentVersion || "").trim().replace(/^v/i, "");
  const nextDays = prev.activeDays.includes(today)
    ? prev.activeDays
    : [...prev.activeDays, today].slice(-MAX_ACTIVE_DAYS);
  const upgraded = Boolean(
    normalizedVer && prev.lastSeenVersion && prev.lastSeenVersion !== normalizedVer
  );
  const next: StarNudgeState = {
    ...prev,
    launchCount: prev.launchCount + 1,
    activeDays: nextDays,
    lastSeenVersion: normalizedVer || prev.lastSeenVersion,
  };
  saveStarNudgeState(next, storage);
  return { state: next, upgraded };
}

/**
 * 判断当前是否应展示一次性 Star 轻提示：
 * 一旦 starred 或 dismissed 为 true 即永不再提示；
 * 仅在累计活跃 >= 3 天且启动 >= 5 次，或刚升级到新版本时返回 true。
 */
export function shouldShowStarNudge(state: StarNudgeState, upgraded = false): boolean {
  if (state.starred || state.dismissed) return false;
  if (upgraded) return true;
  return state.activeDays.length >= 3 && state.launchCount >= 5;
}

/** 标记用户已点击前往 GitHub 点 Star，并永久关闭后续提示。 */
export function markStarred(storage?: StorageLike): StarNudgeState {
  const prev = readStarNudgeState(storage);
  return saveStarNudgeState({ ...prev, starred: true, dismissed: true }, storage);
}

/** 标记用户主动关闭提示，后续永不再弹出。 */
export function dismissStarNudge(storage?: StorageLike): StarNudgeState {
  const prev = readStarNudgeState(storage);
  return saveStarNudgeState({ ...prev, dismissed: true }, storage);
}
