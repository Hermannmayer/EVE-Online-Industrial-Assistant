/**
 * 统一本地 FastAPI 请求封装。
 */

import i18n, { normalizeLanguage } from "../i18n";
import { getApiBaseUrl, getApiToken, isDesktopEnv, waitForBackendReady } from "./desktop";
import { invalidateQueriesForPath } from "./queryClient";

export function apiUrl(path: string): string {
  const base = getApiBaseUrl();
  if (!base || /^https?:\/\//i.test(path)) return path;
  return `${base}${path.startsWith("/") ? path : `/${path}`}`;
}

function withAuthHeaders(headers?: HeadersInit): Headers {
  const merged = new Headers(headers);
  const token = getApiToken();
  if (token) merged.set("X-App-Token", token);
  return merged;
}

export async function apiFetch(path: string, init?: RequestInit): Promise<Response> {
  if (!/^https?:\/\//i.test(path) && isDesktopEnv() && !getApiBaseUrl()) {
    await waitForBackendReady(init?.signal ?? undefined);
  }
  return fetch(apiUrl(path), { ...init, headers: withAuthHeaders(init?.headers) });
}

/** EventSource 无法自定义请求头，将一次性令牌附在事件流 URL 上供本地 Sidecar 校验。 */
export function apiEventSourceUrl(path: string): string {
  const url = apiUrl(path);
  const token = getApiToken();
  if (!token) return url;
  return `${url}${url.includes("?") ? "&" : "?"}token=${encodeURIComponent(token)}`;
}

const _inFlightGets = new Map<string, Promise<unknown>>();

export async function apiGet<T>(path: string, init?: { signal?: AbortSignal }): Promise<T> {
  if (init?.signal) {
    const resp = await apiFetch(path, {
      headers: { Accept: "application/json" },
      signal: init.signal,
    });
    if (!resp.ok) {
      const text = await resp.text().catch(() => "");
      throw new Error(text || `GET ${path} failed: ${resp.status}`);
    }
    return (await resp.json()) as T;
  }

  const existing = _inFlightGets.get(path);
  if (existing) {
    return (await existing) as T;
  }

  const promise = (async () => {
    const resp = await apiFetch(path, {
      headers: { Accept: "application/json" },
    });
    if (!resp.ok) {
      const text = await resp.text().catch(() => "");
      throw new Error(text || `GET ${path} failed: ${resp.status}`);
    }
    return (await resp.json()) as T;
  })().finally(() => {
    _inFlightGets.delete(path);
  });

  _inFlightGets.set(path, promise);
  return (await promise) as T;
}

export async function apiSend<T>(
  method: "POST" | "PUT" | "PATCH" | "DELETE",
  path: string,
  body?: unknown,
  opts?: { signal?: AbortSignal }
): Promise<T> {
  const resp = await apiFetch(path, {
    method,
    headers: {
      Accept: "application/json",
      ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
    },
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
    signal: opts?.signal,
  });
  if (!resp.ok) {
    const text = await resp.text().catch(() => "");
    throw new Error(text || `${method} ${path} failed: ${resp.status}`);
  }
  const data = (await resp.json()) as T;
  invalidateQueriesForPath(path);
  return data;
}

export function fmtIsk(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  const n = Number(value);
  if (Math.abs(n) >= 1e9) return `${(n / 1e9).toFixed(2)}B`;
  if (Math.abs(n) >= 1e6) return `${(n / 1e6).toFixed(2)}M`;
  if (Math.abs(n) >= 1e4) return `${(n / 1e3).toFixed(1)}K`;
  return n.toLocaleString(normalizeLanguage(i18n.resolvedLanguage ?? i18n.language), {
    maximumFractionDigits: digits,
  });
}

export function fmtNum(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  return Number(value).toLocaleString(normalizeLanguage(i18n.resolvedLanguage ?? i18n.language), {
    maximumFractionDigits: digits,
  });
}

/** 按 EVE 市场报价规则（4 位有效数字，最低 0.01 ISK）格式化价格字符串，用于展示与复制。 */
export function fmtEvePrice(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  const n = Number(value);
  if (n === 0) return "0";
  const sign = n < 0 ? "-" : "";
  const abs = Math.abs(n);
  if (abs < 0.01) return `${sign}0.01`;
  const exp = Math.floor(Math.log10(abs));
  if (exp >= 3) {
    const scale = 10 ** (exp - 3);
    return `${sign}${Math.round(abs / scale) * scale}`;
  }
  const decimals = Math.min(2, Math.max(0, 3 - exp));
  return `${sign}${Number(abs.toFixed(decimals)).toFixed(decimals).replace(/\.?0+$/, "")}`;
}
