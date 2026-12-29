/** PLEX 与 SP 面板的主 Hook，聚合数据、图表与表格列状态。 */

import { usePlexSpCharts } from "./usePlexSpCharts";
import { usePlexSpColumns } from "./usePlexSpColumns";
import { usePlexSpData } from "./usePlexSpData";

export function usePlexSp(regionId: number, refreshToken: number, isActive = true) {
  const dataState = usePlexSpData(regionId, refreshToken, isActive);
  const chartState = usePlexSpCharts(dataState.data);
  const spCostColumns = usePlexSpColumns();

  return {
    ...dataState,
    ...chartState,
    spCostColumns,
  };
}
