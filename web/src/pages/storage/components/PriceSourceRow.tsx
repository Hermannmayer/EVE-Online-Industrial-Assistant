/**
 * 价格来源行：交易枢纽、价格类型与价格调整倍率的受控输入。
 */

import React, { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { RhineSelect } from "../../../components/ui/RhineControls";
import { MarketSourceSelect } from "../../../components/commerce/MarketSourceSelect";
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
  const { t } = useTranslation();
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

  const hubOptions = useMemo(
    () =>
      TRADE_HUBS.map((h) => ({
        value: h.name,
        label: t(`storage.hubs.${h.name}`, { defaultValue: h.label }),
      })),
    [t]
  );

  const priceTypeOptions = useMemo(() => {
    const opts: Array<{ value: string; label: string }> = [];
    if (typeKey === "mat_price_type") {
      opts.push({ value: "tiered", label: t("storage.priceType.tiered") });
    }
    for (const pt of PRICE_TYPE_OPTIONS) {
      opts.push({
        value: pt.value,
        label:
          typeKey === "mat_price_type" && pt.value === "sell"
            ? t("storage.priceType.sellSweep")
            : t(pt.labelKey),
      });
    }
    if (priceType === "avg") {
      opts.push({ value: "avg", label: t("storage.priceType.avg") });
    }
    return opts;
  }, [typeKey, priceType, t]);

  return (
    <div className="inline-flex items-center gap-1.5">
      <span
        style={{ fontSize: "var(--fs-base)" }}
        className="font-semibold text-[var(--text-primary)] whitespace-nowrap"
      >
        {label}
      </span>
      <MarketSourceSelect
        value={hub}
        onChange={(val) => onChange({ [hubKey]: val })}
        valueMode="hub_or_source_id"
        ariaLabel={t("storage.price.hubAria", { label })}
        className="min-w-[116px] max-w-[160px]"
      />
      <RhineSelect
        value={priceType}
        onChange={(val) => onChange({ [typeKey]: val as "sell" | "buy" | "avg" | "tiered" })}
        options={priceTypeOptions}
        ariaLabel={t("storage.price.typeAria", { label })}
        className="min-w-[96px]"
      />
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
        title={t("storage.price.multiplierTip")}
        style={{ fontSize: "var(--fs-base)" }}
        className="w-20 h-7 px-2 text-right tabular-nums bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
      />
    </div>
  );
};
