/** PLEX 与 SP 面板的顶部引导条，展示数据口径与刷新、AI 诊断入口。 */

import React from "react";
import { fmtIsk } from "../../../../lib/api";
import { RhineBadge, RhineButton } from "../../../../components/ui/RhineControls";
import type { PlexResponse } from "../../types/plexSp";
import { fmtSignedIsk } from "./plexSpFormat";

interface PlexSpIntroBarProps {
  data: PlexResponse | null;
  loading: boolean;
  onRefresh: () => void;
  onAskAi?: (prompt: string, pills?: Array<{ id: string; label: string; type: string }>) => void;
}

export const PlexSpIntroBar: React.FC<PlexSpIntroBarProps> = ({ data, loading, onRefresh, onAskAi }) => {
  const pct90 = data?.percentiles?.pct_90d;
  const pct365 = data?.percentiles?.pct_365d;

  return (
    <div
      className="shrink-0 flex items-center justify-between gap-2 px-2.5 py-1.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
      style={{ fontSize: "var(--fs-sm)" }}
    >
      <span className="text-[var(--text-secondary)]">
        PLEX 月卡、技能提取/注入盈亏与 SP 获取成本对比。
        {data?.price_basis_text ? ` · ${data.price_basis_text}` : ""}
      </span>
      <div className="flex items-center gap-1.5 shrink-0">
        {loading && <RhineBadge tone="cyan">刷新中...</RhineBadge>}
        <RhineButton size="compact" onClick={onRefresh}>
          刷新
        </RhineButton>
        {onAskAi && (
          <RhineButton
            size="compact"
            onClick={() =>
              onAskAi(
                `请分析当前 PLEX（${fmtIsk(data?.plex_price, 2)} ISK，90日分位 ${pct90 ?? "—"}%，年分位 ${pct365 ?? "—"}%）与技能农场（单管净利 ${fmtSignedIsk(data?.brain_net_profit)}，单月盈亏平衡 ${fmtIsk(data?.breakeven_plex_isk, 2)} ISK/PLEX）的收益与操作建议。`,
                [
                  { id: "44992", label: "PLEX", type: "item" },
                  { id: "40520", label: "大型技能注入器", type: "item" },
                ]
              )
            }
          >
            问 AI 诊断
          </RhineButton>
        )}
      </div>
    </div>
  );
};
