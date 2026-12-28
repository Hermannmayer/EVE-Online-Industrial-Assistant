/** 拉取系统已配置人物列表与孤儿引用人物信息，供工业表格与编辑弹窗下拉框复用。 */

import { useCallback, useEffect, useState } from "react";
import { apiGet } from "../../../lib/api";

interface SystemCharactersResponse {
  names?: string[];
  orphan_names?: string[];
  orphan_counts?: Record<string, number>;
}

export interface SystemCharactersState {
  names: string[];
  orphanNames: string[];
  orphanCounts: Record<string, number>;
  loading: boolean;
  reload: () => void;
}

export function useSystemCharacters(enabled = true): SystemCharactersState {
  const [names, setNames] = useState<string[]>([]);
  const [orphanNames, setOrphanNames] = useState<string[]>([]);
  const [orphanCounts, setOrphanCounts] = useState<Record<string, number>>({});
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    if (!enabled) return;
    setLoading(true);
    try {
      const res = await apiGet<SystemCharactersResponse>("/api/system/characters");
      setNames(Array.isArray(res?.names) ? res.names.filter(Boolean) : []);
      setOrphanNames(Array.isArray(res?.orphan_names) ? res.orphan_names.filter(Boolean) : []);
      setOrphanCounts(res?.orphan_counts && typeof res.orphan_counts === "object" ? res.orphan_counts : {});
    } catch {
      setNames([]);
      setOrphanNames([]);
      setOrphanCounts({});
    } finally {
      setLoading(false);
    }
  }, [enabled]);

  useEffect(() => {
    if (!enabled) return;
    void load();
  }, [enabled, load]);

  return {
    names,
    orphanNames,
    orphanCounts,
    loading,
    reload: () => void load(),
  };
}
