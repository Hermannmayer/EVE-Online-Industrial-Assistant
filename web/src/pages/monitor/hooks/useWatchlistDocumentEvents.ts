/** 关注列表面板的窗口级鼠标与键盘事件 Hook。 */

import { useEffect } from "react";
import type { Dispatch, RefObject, SetStateAction } from "react";
import type { ContextMenuState, FullscreenChart } from "../types/watchlist";

export interface UseWatchlistDocumentEventsArgs {
  searchWrapRef: RefObject<HTMLDivElement | null>;
  setSuggestOpen: Dispatch<SetStateAction<boolean>>;
  setCtxMenu: Dispatch<SetStateAction<ContextMenuState | null>>;
  fullscreenChart: FullscreenChart | null;
  setFullscreenChart: Dispatch<SetStateAction<FullscreenChart | null>>;
}

export function useWatchlistDocumentEvents({
  searchWrapRef,
  setSuggestOpen,
  setCtxMenu,
  fullscreenChart,
  setFullscreenChart,
}: UseWatchlistDocumentEventsArgs) {
  useEffect(() => {
    const onDocDown = (ev: MouseEvent) => {
      if (searchWrapRef.current && !searchWrapRef.current.contains(ev.target as Node)) {
        setSuggestOpen(false);
      }
      setCtxMenu(null);
    };
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        setCtxMenu(null);
        setSuggestOpen(false);
        if (fullscreenChart) setFullscreenChart(null);
      }
    };
    window.addEventListener("mousedown", onDocDown);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", onDocDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [fullscreenChart]);
}
