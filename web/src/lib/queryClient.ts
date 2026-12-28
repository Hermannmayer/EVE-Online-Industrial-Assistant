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

const DOMAIN_PREFIX_MAP: readonly (readonly [string, string])[] = [
  ["/api/industry/", "industry"],
  ["/api/pulse/", "pulse"],
  ["/api/commerce/", "commerce"],
  ["/api/inventory/", "inventory"],
  ["/api/market/", "market"],
  ["/api/system/", "system"],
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

/** 写操作成功后按 API 路径前缀精确失效对应领域的 React Query 缓存。 */
export function invalidateQueriesForPath(apiPath: string): void {
  const clean = apiPath.split("?")[0] ?? apiPath;
  for (const [prefix, domain] of DOMAIN_PREFIX_MAP) {
    if (clean.startsWith(prefix)) {
      void appQueryClient.invalidateQueries({ queryKey: [domain] });
      return;
    }
  }
}
