/** LP 商店面板顶部引导横幅的展示组件。 */

import React from "react";
import { RhineBadge } from "../../../../components/ui/RhineControls";
import type { LpResponse } from "../../types/lpStore";

export interface LpSummaryBannerProps {
  data: LpResponse | null;
  rowsCount: number;
}

export const LpSummaryBanner: React.FC<LpSummaryBannerProps> = ({ data, rowsCount }) => (
  <div
    className="shrink-0 flex items-center justify-between gap-2 px-2.5 py-1.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
    style={{ fontSize: "var(--fs-sm)" }}
  >
    <span className="text-[var(--text-secondary)]">
      对比 LP 消耗、现金 ISK、附加材料/BOM 成本与吉他成交深度；点击 BPC 行可展开缺口原料拆解。
    </span>
    <div className="flex items-center gap-1.5 shrink-0">
      <RhineBadge tone="neutral">
        销售税 {data?.sales_tax_pct != null ? `${data.sales_tax_pct.toFixed(2)}%` : "—"} · 中介费{" "}
        {data?.broker_fee_pct != null ? `${data.broker_fee_pct.toFixed(2)}%` : "—"}
      </RhineBadge>
      <span className="text-[var(--text-secondary)] tabular-nums">
        {rowsCount} / {data?.total ?? 0} 条 · {data?.updated_at ? `更新于 ${data.updated_at}` : "未同步"}
      </span>
    </div>
  </div>
);
