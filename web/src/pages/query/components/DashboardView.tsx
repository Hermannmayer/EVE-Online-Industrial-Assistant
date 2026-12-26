/** 看板视图，组合产线详情、资产折线图与挂单列表三栏。 */

import React from "react";
import { RhineSplitView } from "../../../components/ui/RhineControls";
import { AssetChartPanel, type AssetChartPanelProps } from "./AssetChartPanel";
import { OccupancyPanel, type OccupancyPanelProps } from "./OccupancyPanel";
import { OpenOrdersPanel, type OpenOrdersPanelProps } from "./OpenOrdersPanel";

interface DashboardViewProps {
  occupancy: OccupancyPanelProps;
  assetChart: AssetChartPanelProps;
  openOrders: OpenOrdersPanelProps;
}

export const DashboardView: React.FC<DashboardViewProps> = ({ occupancy, assetChart, openOrders }) => {
  return (
    <RhineSplitView
      direction="horizontal"
      initialRatio={0.22}
      persistKey="query_dashboard.left"
      minFirstPx={190}
      first={<OccupancyPanel {...occupancy} />}
      second={
        <RhineSplitView
          direction="horizontal"
          initialRatio={0.59}
          persistKey="query_dashboard.right"
          first={<AssetChartPanel {...assetChart} />}
          second={<OpenOrdersPanel {...openOrders} />}
        />
      }
    />
  );
};
