/** 关注列表面板的搜索建议防抖与添加关注 Hook。 */

import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { Dispatch, SetStateAction } from "react";
import { apiGet, apiSend } from "../../../lib/api";
import type { PickedItem, PushToast, SuggestItem } from "../types/watchlist";

export interface UseWatchlistSearchArgs {
  loadList: (keepSelection?: boolean, forceFresh?: boolean) => Promise<void>;
  setSelectedId: Dispatch<SetStateAction<number | null>>;
  filterRegion?: string;
  setFilterRegion?: (region: string) => void;
  pushToast: PushToast;
}

export function useWatchlistSearch({
  loadList,
  setSelectedId,
  filterRegion = "all",
  setFilterRegion,
  pushToast,
}: UseWatchlistSearchArgs) {
  const { t } = useTranslation();
  const [searchText, setSearchText] = useState("");
  const [suggests, setSuggests] = useState<SuggestItem[]>([]);
  const [suggestOpen, setSuggestOpen] = useState(false);
  const [pickedItem, setPickedItem] = useState<PickedItem | null>(null);
  const [addRegion, setAddRegion] = useState("Jita");
  const [addNote, setAddNote] = useState("");
  const [addHint, setAddHint] = useState("");
  const [adding, setAdding] = useState(false);
  const searchWrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const q = searchText.trim();
    if (!q) {
      setSuggests([]);
      setSuggestOpen(false);
      setPickedItem(null);
      return;
    }
    if (/^\d+$/.test(q)) {
      setPickedItem({ type_id: Number(q), name: `Type #${q}` });
      setSuggests([]);
      setSuggestOpen(false);
      return;
    }
    if (pickedItem && pickedItem.name === q) return;

    const timer = window.setTimeout(() => {
      void apiGet<SuggestItem[] | { items?: SuggestItem[] }>(
        `/api/query/suggest?q=${encodeURIComponent(q)}&limit=10`
      )
        .then((res) => {
          const list = Array.isArray(res) ? res : res?.items || [];
          setSuggests(list);
          setSuggestOpen(list.length > 0);
        })
        .catch(() => {
          setSuggests([]);
          setSuggestOpen(false);
        });
    }, 150);
    return () => window.clearTimeout(timer);
  }, [searchText, pickedItem]);

  const handleSearchChange = (value: string) => {
    setSearchText(value);
    setAddHint("");
    if (pickedItem && pickedItem.name !== value) setPickedItem(null);
  };

  const handlePickSuggestion = (s: SuggestItem) => {
    const label = s.zh_name || s.name || s.text || s.en_name || `Type #${s.type_id}`;
    setPickedItem({ type_id: s.type_id, name: label });
    setSearchText(label);
    setSuggestOpen(false);
  };

  const handleAdd = async () => {
    const tid =
      pickedItem?.type_id || (/^\d+$/.test(searchText.trim()) ? Number(searchText.trim()) : 0);
    if (!tid || tid <= 0) {
      setAddHint(t("monitor.watchlist.search.needItem"));
      return;
    }
    setAddHint("");
    setAdding(true);
    try {
      const res = await apiSend<{ ok: boolean; id?: number | null }>("POST", "/api/pulse/watchlist", {
        type_id: tid,
        region: addRegion,
        note: addNote.trim(),
      });
      setSearchText("");
      setPickedItem(null);
      setAddNote("");
      setSuggestOpen(false);
      if (filterRegion !== "all" && filterRegion !== addRegion && setFilterRegion) {
        setFilterRegion("all");
      }
      await loadList(false, true);
      if (res.id) setSelectedId(res.id);
      pushToast(
        t("monitor.common.watchlist"),
        t("monitor.watchlist.search.added", { id: tid }),
        "success"
      );
    } catch (err) {
      setAddHint(t("monitor.watchlist.search.addFailed", { error: String(err) }));
    } finally {
      setAdding(false);
    }
  };

  return {
    searchText,
    suggests,
    suggestOpen,
    setSuggestOpen,
    pickedItem,
    addRegion,
    setAddRegion,
    addNote,
    setAddNote,
    addHint,
    adding,
    searchWrapRef,
    handleSearchChange,
    handlePickSuggestion,
    handleAdd,
  };
}
