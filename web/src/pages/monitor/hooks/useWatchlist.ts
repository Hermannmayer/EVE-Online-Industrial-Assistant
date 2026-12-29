/** 关注列表面板的组合 Hook：聚合数据、编辑、搜索与窗口事件。 */

import { useCallback, useMemo } from "react";
import { useTranslation } from "react-i18next";
import { useShellStore } from "../../../stores/useShellStore";
import { buildBomColumns } from "../components/watchlist/bomColumns";
import { buildBomOption, buildKlineOption } from "../components/watchlist/watchlistCharts";
import { useWatchlistData } from "./useWatchlistData";
import { useWatchlistDocumentEvents } from "./useWatchlistDocumentEvents";
import { useWatchlistEdit } from "./useWatchlistEdit";
import { useWatchlistSearch } from "./useWatchlistSearch";

export interface UseWatchlistArgs {
  onAskAi?: (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => void;
  sseVersion: number;
  active?: boolean;
}

export function useWatchlist({ onAskAi, sseVersion, active = true }: UseWatchlistArgs) {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const storeAskAi = useShellStore((s) => s.askAi);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);

  const dispatchAi = useCallback(
    (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => {
      if (onAskAi) {
        onAskAi(prompt, pills);
        return;
      }
      if (pills) {
        for (const p of pills) addAiContextPill(p);
      }
      storeAskAi(prompt);
    },
    [onAskAi, addAiContextPill, storeAskAi]
  );

  const data = useWatchlistData({ pushToast, sseVersion, active });
  const edit = useWatchlistEdit({
    activeItem: data.activeItem,
    items: data.items,
    selectedId: data.selectedId,
    detail: data.detail,
    klineDays: data.klineDays,
    showMaterials: data.showMaterials,
    setItems: data.setItems,
    setDetail: data.setDetail,
    setSelectedId: data.setSelectedId,
    loadList: data.loadList,
    loadDetail: data.loadDetail,
    checkAlerts: data.checkAlerts,
    pushToast,
    dispatchAi,
  });
  const search = useWatchlistSearch({
    loadList: data.loadList,
    setSelectedId: data.setSelectedId,
    filterRegion: data.filterRegion,
    setFilterRegion: data.setFilterRegion,
    pushToast,
  });
  useWatchlistDocumentEvents({
    searchWrapRef: search.searchWrapRef,
    setSuggestOpen: search.setSuggestOpen,
    setCtxMenu: edit.setCtxMenu,
    fullscreenChart: edit.fullscreenChart,
    setFullscreenChart: edit.setFullscreenChart,
  });

  const klineOption = useMemo(() => buildKlineOption(data.detail, t), [data.detail, t]);
  const bomChartOption = useMemo(() => buildBomOption(data.detail), [data.detail]);
  const bomColumns = useMemo(() => buildBomColumns(t), [t]);

  return { data, edit, search, klineOption, bomChartOption, bomColumns };
}
