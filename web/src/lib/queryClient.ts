/** 全局 React Query 客户端、分层 staleTime 常量与按 API 域精确失效工具。 */

import { QueryClient } from "@tanstack/react-query";

export const appQueryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 0,
      refetchOnWindowFocus: false,
      gcTime: 10 * 60_000,
    },
  },
});

export const STALE_TIME = {
  /** 工业计划与槽位统计：30 秒。 */
  PLANS: 30_000,
  /** 行情、关注列表、合同列表与详情：2 分钟。 */
  MARKET: 120_000,
  /** 静态分类目录、角色列表等：30 分钟。 */
  CATALOG: 1_800_000,
} as const;

const ALL_DOMAINS: readonly string[] = [
  "system",
  "industry",
  "inventory",
  "pulse",
  "commerce",
  "market",
  "query",
  "estimate",
];

/** 写操作路径前缀到受影响缓存域的映射（更具体的前缀在前，跨领域联动显式列出）。 */
const DOMAIN_PREFIX_MAP: readonly (readonly [string, readonly string[]])[] = [
  ["/api/system/hangars", ["system", "inventory"]],
  ["/api/system/backups/restore", ALL_DOMAINS],
  ["/api/system/data-sync", ALL_DOMAINS],
  ["/api/industry/", ["industry"]],
  ["/api/pulse/", ["pulse"]],
  ["/api/commerce/", ["commerce"]],
  ["/api/inventory/", ["inventory", "industry"]],
  ["/api/estimate/", ["estimate", "inventory", "industry"]],
  ["/api/market/", ["market", "query"]],
  ["/api/query/", ["query"]],
  ["/api/financial/", ["financial", "query"]],
  ["/api/ai/", ["ai"]],
  ["/api/system/", ["system"]],
];

/** 使用 React Query 缓存与并发去重拉取只读数据；forceFresh 为 true 时强制拉新。 */
export function fetchCached<T>(
  queryKey: readonly unknown[],
  queryFn: () => Promise<T>,
  staleTime: number,
  forceFresh = false
): Promise<T> {
  return appQueryClient.fetchQuery({
    queryKey,
    queryFn,
    staleTime: forceFresh ? 0 : staleTime,
  });
}

/** 写操作成功后按 API 路径前缀精确失效对应领域（含必要跨领域依赖）的 React Query 缓存。 */
export function invalidateQueriesForPath(apiPath: string): void {
  const clean = apiPath.split("?")[0] ?? apiPath;
  for (const [prefix, domains] of DOMAIN_PREFIX_MAP) {
    if (clean.startsWith(prefix)) {
      for (const domain of domains) {
        void appQueryClient.invalidateQueries({ queryKey: [domain] });
      }
      return;
    }
  }
}
