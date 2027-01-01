/** 经营总览 Tab 3：无损复用现有产线占用面板（OccupancyPanel）与挂单面板（OpenOrdersPanel）。 */

import React from "react";
import type { NavKey } from "../../../theme/tokens";
import { OccupancyPanel } from "../../query/components/OccupancyPanel";
import { OpenOrdersPanel, type OpenOrdersPanelProps } from "../../query/components/OpenOrdersPanel";
import type { DashboardResp } from "../../query/types";

interface FinancialOpsTabProps {
  dashboard: DashboardResp | null;
  setNav: (nav: NavKey) => void;
  openOrders: OpenOrdersPanelProps;
}

export const FinancialOpsTab: React.FC<FinancialOpsTabProps> = ({
  dashboard,
  setNav,
  openOrders,
}) => {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-2 h-full min-h-0 overflow-hidden">
      <div className="min-h-0 h-full">
        <OccupancyPanel dashboard={dashboard} setNav={setNav} />
      </div>
      <div className="min-h-0 h-full">
        <OpenOrdersPanel {...openOrders} />
      </div>
    </div>
  );
};
