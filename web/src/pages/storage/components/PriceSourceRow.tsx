/**
 * 价格来源行：交易枢纽、价格类型与价格调整倍率的受控输入。
 */

import React, { useEffect, useState } from "react";
import { TRADE_HUBS } from "../../../theme/tokens";
import { PRICE_TYPE_OPTIONS, type PriceSettings } from "../types";

export interface PriceSourceRowProps {
  label: string;
  hub: string;
  priceType: "sell" | "buy" | "avg" | "tiered";
  mult: number;
  onChange: (patch: Partial<PriceSettings>) => void;
  hubKey: "mat_hub" | "prod_hub";
  typeKey: "mat_price_type" | "prod_price_type";
  multKey: "mat_mult" | "prod_mult";
}

export const PriceSourceRow: React.FC<PriceSourceRowProps> = ({
  label,
  hub,
  priceType,
  mult,
  onChange,
  hubKey,
  typeKey,
  multKey,
}) => {
  const [multText, setMultText] = useState(() => mult.toFixed(2));
  useEffect(() => {
    setMultText(mult.toFixed(2));
  }, [mult]);

  const commitMult = () => {
    const parsed = Number(multText);
    if (!Number.isFinite(parsed) || parsed <= 0) {
      setMultText(mult.toFixed(2));
      return;
    }
    const clamped = Math.min(10, Math.max(0.1, Number(parsed.toFixed(2))));
    setMultText(clamped.toFixed(2));
    if (Math.abs(clamped - mult) > 0.0001) {
      onChange({ [multKey]: clamped });
    }
  };

  return (
    <div className="inline-flex items-center gap-1.5">
      <span
        style={{ fontSize: "var(--fs-base)" }}
        className="font-semibold text-[var(--text-primary)] whitespace-nowrap"
      >
        {label}
      </span>
      <select
        value={hub}
        onChange={(e) => onChange({ [hubKey]: e.target.value })}
        style={{ fontSize: "var(--fs-base)" }}
        className="h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
      >
        {TRADE_HUBS.map((h) => (
          <option key={h.name} value={h.name}>
            {h.label}
          </option>
        ))}
      </select>
      <select
        value={priceType}
        onChange={(e) => onChange({ [typeKey]: e.target.value as "sell" | "buy" | "avg" | "tiered" })}
        style={{ fontSize: "var(--fs-base)" }}
        className="h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
      >
        {typeKey === "mat_price_type" && <option value="tiered">智能分级</option>}
        {PRICE_TYPE_OPTIONS.map((pt) => (
          <option key={pt.value} value={pt.value}>
            {typeKey === "mat_price_type" && pt.value === "sell" ? "卖价(扫货)" : pt.label}
          </option>
        ))}
        {priceType === "avg" && <option value="avg">均价</option>}
      </select>
      <input
        type="number"
        min={0.1}
        max={10}
        step={0.05}
        value={multText}
        onChange={(e) => setMultText(e.target.value)}
        onBlur={commitMult}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.currentTarget.blur();
          }
        }}
        title="价格调整倍率（0.10 ~ 10.00）"
        style={{ fontSize: "var(--fs-base)" }}
        className="w-20 h-7 px-2 text-right tabular-nums bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
      />
    </div>
  );
};
