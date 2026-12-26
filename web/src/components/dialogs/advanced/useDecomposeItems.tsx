/** 母项拆解表格的筛选、排序与排序指示器。 */
import { useMemo, useState } from "react";
import type { DecomposePreviewItem, DecomposeSortKey } from "./decomposeTypes";

export function useDecomposeItems(visibleItems: DecomposePreviewItem[]) {
  const [searchText, setSearchText] = useState("");
  const [sortKey, setSortKey] = useState<DecomposeSortKey>("save_amount");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");

  const displayItems = useMemo(() => {
    const kw = searchText.trim().toLowerCase();
    const filtered = kw
      ? visibleItems.filter(
          (it) =>
            String(it.name ?? "").toLowerCase().includes(kw) || String(it.product_type_id).includes(kw)
        )
      : visibleItems;

    const getVal = (it: DecomposePreviewItem): number | string | null => {
      switch (sortKey) {
        case "name":
          return String(it.name ?? `#${it.product_type_id}`);
        case "sub_level":
          return Number(it.sub_level ?? 0);
        case "demand":
          return Number(it.demand ?? 0);
        case "runs":
          return Number(it.runs ?? 1) * Number(it.parallels ?? 1);
        case "me_level":
          return Number(it.me_level ?? 0);
        case "duration_sec":
          return it.duration_sec == null ? null : Number(it.duration_sec);
        case "save_amount":
          return it.save_amount == null ? null : Number(it.save_amount);
        case "profit":
          return it.profit == null ? null : Number(it.profit);
      }
    };

    const dir = sortDir === "asc" ? 1 : -1;
    return [...filtered].sort((a, b) => {
      const va = getVal(a);
      const vb = getVal(b);
      if (va == null && vb == null) return 0;
      if (va == null) return 1;
      if (vb == null) return -1;
      if (typeof va === "string" && typeof vb === "string") {
        return va.localeCompare(vb, "zh-CN") * dir;
      }
      return (Number(va) - Number(vb)) * dir;
    });
  }, [visibleItems, searchText, sortKey, sortDir]);

  const toggleSort = (key: DecomposeSortKey) => {
    if (sortKey === key) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      setSortDir(key === "name" || key === "sub_level" || key === "save_amount" ? "asc" : "desc");
    }
  };

  const sortIndicator = (key: DecomposeSortKey) =>
    sortKey === key ? (
      <span className="ml-0.5 text-[10px] text-[var(--primary)]">{sortDir === "asc" ? "▲" : "▼"}</span>
    ) : null;

  return { searchText, setSearchText, displayItems, toggleSort, sortIndicator };
}
