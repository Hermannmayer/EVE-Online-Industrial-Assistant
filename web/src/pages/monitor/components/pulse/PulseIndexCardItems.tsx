/** 市场脉搏产业链卡片与指数卡片的纯展示项。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { fmtIsk, fmtNum } from "../../../../lib/api";
import { RhineBadge, RhineButton } from "../../../../components/ui/RhineControls";
import { CHAIN_COLORS, fmtPct, numOrNull, pctTone, strOr } from "./pulseFormat";

export const PulseChainCard: React.FC<{
  card: any;
  idx: number;
  cardKey: string;
  selectedKey?: string;
  onSelect?: (key: string) => void;
  onAskAi: (
    e: React.MouseEvent,
    key: string,
    name: string,
    prod7: number | null,
    cost7: number | null,
    spread7: number | null,
    chg1d: number | null
  ) => void;
}> = ({ card, idx, cardKey, selectedKey, onSelect, onAskAi }) => {
  const { t } = useTranslation();
  const key = cardKey;
  const name = strOr(card.name || card.label, key);
  const active = selectedKey ? selectedKey === key : idx === 0;
  const accent = strOr(card.color, CHAIN_COLORS[idx % CHAIN_COLORS.length]);
  const spread7 = numOrNull(card.spread_7d);
  const prod7 = numOrNull(card.product_chg_7d);
  const cost7 = numOrNull(card.cost_chg_7d);
  let chg1d = numOrNull(card.product_chg_1d ?? card.chg_1d);
  if (chg1d === null && Array.isArray(card.daily_chg_series)) {
    for (let i = card.daily_chg_series.length - 1; i >= 0; i--) {
      const v = numOrNull(card.daily_chg_series[i]);
      if (v !== null) {
        chg1d = v;
        break;
      }
    }
  }
  const dailyIsk = numOrNull(card.daily_isk_turnover);
  const memberCount = numOrNull(card.member_count);
  const badgeTone: "green" | "red" | "neutral" =
    spread7 === null ? "neutral" : spread7 > 0 ? "green" : spread7 < 0 ? "red" : "neutral";
  const badgeText =
    spread7 === null
      ? t("monitor.pulse.pendingSync")
      : spread7 > 0
      ? t("monitor.pulse.marginExpanding")
      : spread7 < 0
      ? t("monitor.pulse.marginContracting")
      : t("monitor.common.flat");
  const summaryText =
    spread7 === null
      ? t("monitor.pulse.summaryPending")
      : spread7 > 0
      ? t("monitor.pulse.summaryProductStronger")
      : spread7 < 0
      ? t("monitor.pulse.summaryMaterialStronger")
      : t("monitor.pulse.summaryInSync");

  const handleCardAskAi = (e: React.MouseEvent) => {
    onAskAi(e, key, name, prod7, cost7, spread7, chg1d);
  };

  return (
    <div
      key={key}
      role="button"
      tabIndex={0}
      onClick={() => onSelect?.(key)}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onSelect?.(key);
        }
      }}
      className={`text-left p-2.5 rounded-[2px] border transition-colors cursor-pointer min-w-0 ${
        active
          ? "bg-[var(--bg-surface-light)] border-2"
          : "bg-[var(--bg-surface)]/92 border-[var(--border)] hover:bg-[var(--bg-hover)]"
      }`}
      style={active ? { borderColor: accent } : undefined}
    >
      <div className="flex items-center justify-between gap-1.5 min-w-0">
        <div className="flex items-center gap-1.5 min-w-0">
          <span
            className="inline-block w-2 h-2 rounded-full shrink-0"
            style={{ backgroundColor: accent }}
          />
          <span className="font-semibold text-[var(--text-bright)] truncate" style={{ fontSize: "var(--fs-base)" }}>
            {name}
          </span>
        </div>
        <RhineButton size="compact" onClick={handleCardAskAi} className="shrink-0">
          {t("monitor.common.askAi")}
        </RhineButton>
      </div>
      {card.subtitle && (
        <div className="mt-0.5 text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-xs)" }}>
          {strOr(card.subtitle)}
        </div>
      )}
      <div className="mt-1 flex items-center justify-between gap-2">
        <div className={`font-bold tabular-nums ${pctTone(spread7)}`} style={{ fontSize: "calc(19px * var(--font-scale, 1))" }}>
          {fmtPct(spread7)}
        </div>
        <RhineBadge tone={badgeTone}>{badgeText}</RhineBadge>
      </div>
      <div className="mt-0.5 flex items-center justify-between gap-2 tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
        <span className={`font-medium truncate ${pctTone(spread7)}`}>{summaryText}</span>
        <span className="shrink-0 text-[var(--text-secondary)]">
          {t("monitor.pulse.today")} <span className={`font-semibold ${pctTone(chg1d)}`}>{fmtPct(chg1d)}</span>
        </span>
      </div>
      <div className="mt-1 flex items-center justify-between gap-2 text-[var(--text-secondary)] tabular-nums" style={{ fontSize: "var(--fs-xs)" }}>
        <span className="truncate">
          {t("monitor.pulse.product")} {fmtPct(prod7)} · {t("monitor.pulse.material")} {fmtPct(cost7)}
        </span>
        {dailyIsk !== null && dailyIsk > 0 && (
          <span className="shrink-0">{t("monitor.pulse.dailyAverage", { value: fmtIsk(dailyIsk) })}</span>
        )}
      </div>
      {memberCount === 0 && (
        <div className="mt-0.5 text-[var(--accent-yellow)]" style={{ fontSize: "var(--fs-xs)" }}>
          {t("monitor.pulse.noHistorySyncFirst")}
        </div>
      )}
    </div>
  );
};

export const PulseIndexCard: React.FC<{
  card: any;
  idx: number;
  cardKey: string;
  selectedKey?: string;
  onSelect?: (key: string) => void;
}> = ({ card, idx, cardKey, selectedKey, onSelect }) => {
  const { t } = useTranslation();
  const key = cardKey;
  const active = selectedKey ? selectedKey === key : idx === 0;
  const val = numOrNull(card.value);
  const windows: Array<{ labelKey: string; value: number | null }> = [
    { labelKey: "monitor.pulse.chg1d", value: numOrNull(card.chg1) },
    { labelKey: "monitor.common.chg7d", value: numOrNull(card.chg7) },
    { labelKey: "monitor.common.chg30d", value: numOrNull(card.chg30) },
    { labelKey: "monitor.pulse.chg90d", value: numOrNull(card.chg90) },
    { labelKey: "monitor.pulse.chg180d", value: numOrNull(card.chg180) },
  ];
  return (
    <button
      key={key}
      type="button"
      onClick={() => onSelect?.(key)}
      className={`text-left p-2.5 rounded-[2px] border transition-colors cursor-pointer min-w-0 ${
        active
          ? "bg-[var(--bg-surface-light)] border-2 border-[var(--primary)]"
          : "bg-[var(--bg-surface)]/92 border-[var(--border)] hover:bg-[var(--bg-hover)]"
      }`}
    >
      <div className="font-semibold text-[var(--text-primary)] truncate" style={{ fontSize: "var(--fs-base)" }}>
        {strOr(card.label || card.name, key)}
      </div>
      <div className="mt-0.5 font-bold text-[var(--text-bright)] tabular-nums" style={{ fontSize: "calc(18px * var(--font-scale, 1))" }}>
        {val !== null ? fmtNum(val, 2) : "—"}
      </div>
      <div className="text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-xs)" }}>
        {card.base_date ? `${strOr(card.base_date)} · ` : ""}
              {card.days !== undefined ? t("monitor.common.days", { days: String(card.days) }) : ""}
      </div>
      <div className="mt-1.5 grid grid-cols-5 gap-1 tabular-nums">
        {windows.map((w) => (
          <div key={w.labelKey} className="text-right min-w-0">
            <div className="text-[var(--text-secondary)]" style={{ fontSize: "calc(9px * var(--font-scale, 1))" }}>
              {t(w.labelKey)}
            </div>
            <div className={`font-semibold truncate ${pctTone(w.value)}`} style={{ fontSize: "calc(9px * var(--font-scale, 1))" }}>
              {w.value !== null ? `${w.value > 0 ? "+" : ""}${w.value.toFixed(1)}%` : "—"}
            </div>
          </div>
        ))}
      </div>
    </button>
  );
};
