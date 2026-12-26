/**
 * 通用表格排序状态与指示器 hook。
 */

import { useCallback, useState } from "react";
import type { SortDir } from "./types";

export function useTableSort<K extends string>(defaultKey: K, defaultDir: SortDir = "desc") {
  const [sortKey, setSortKey] = useState<K>(defaultKey);
  const [sortDir, setSortDir] = useState<SortDir>(defaultDir);

  const toggleSort = useCallback(
    (key: K, preferDir: SortDir = "desc") => {
      if (sortKey === key) {
        setSortDir((d) => (d === "asc" ? "desc" : "asc"));
      } else {
        setSortKey(key);
        setSortDir(preferDir);
      }
    },
    [sortKey]
  );

  const indicator = useCallback(
    (key: K) =>
      sortKey === key ? (
        <span className="ml-0.5 text-[10px] text-[var(--primary)]">{sortDir === "asc" ? "▲" : "▼"}</span>
      ) : null,
    [sortKey, sortDir]
  );

  return { sortKey, sortDir, toggleSort, indicator };
}
