/**
 * 统一多空间市场源下拉选择器：无自定义源时仅展示五大交易中心；有自定义源时自动分组并支持搜索与安等色点。
 */

import React, { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { RhineSelect, type RhineSelectOption } from "../ui/RhineSelect";
import {
  formatSourceSyncAge,
  securityToDot,
  toLegacyHubOrSourceId,
  useMarketSources,
  type MarketSourceItem,
} from "../../hooks/useMarketSources";

export interface MarketSourceSelectProps {
  value: string;
  onChange: (value: string, source?: MarketSourceItem) => void;
  valueMode?: "source_id" | "hub_or_source_id" | "region_id";
  size?: "xs" | "compact" | "default";
  className?: string;
  ariaLabel?: string;
  disabled?: boolean;
  "data-testid"?: string;
}

function optionValueFor(src: MarketSourceItem, mode: "source_id" | "hub_or_source_id" | "region_id"): string {
  if (mode === "source_id") return src.source_id;
  if (mode === "region_id") return String(src.region_id);
  return toLegacyHubOrSourceId(src);
}

export const MarketSourceSelect: React.FC<MarketSourceSelectProps> = ({
  value,
  onChange,
  valueMode = "hub_or_source_id",
  size = "compact",
  className = "max-w-[160px]",
  ariaLabel,
  disabled = false,
  "data-testid": dataTestId,
}) => {
  const { t } = useTranslation();
  const { enabledSources, hasCustomSources } = useMarketSources();

  const sourceByVal = useMemo(() => {
    const map = new Map<string, MarketSourceItem>();
    for (const s of enabledSources) {
      map.set(optionValueFor(s, valueMode), s);
    }
    return map;
  }, [enabledSources, valueMode]);

  const options = useMemo<RhineSelectOption[]>(() => {
    if (enabledSources.length === 0) {
      return ["Jita", "Amarr", "Dodixie", "Rens", "Hek"].map((hub) => ({
        value: hub,
        label: hub,
        badgeDot: "highsec",
      }));
    }
    const buildOpt = (s: MarketSourceItem, group?: string): RhineSelectOption => {
      const isErr = s.status === "auth_error" || s.status === "not_found";
      const age = formatSourceSyncAge(s.last_sync_at);
      const secText = s.security_status !== null ? s.security_status.toFixed(1) : "";
      const parts: string[] = [];
      if (hasCustomSources && s.full_name && s.full_name !== s.short_label) parts.push(s.full_name);
      if (secText) parts.push(secText);
      if (isErr) parts.push(t(`common.marketSource.status.${s.status}`));
      else if (age) parts.push(age);
      return {
        value: optionValueFor(s, valueMode),
        label: s.short_label,
        group,
        badgeDot: isErr ? "error" : securityToDot(s.security_status),
        subtitle: hasCustomSources ? parts.join(" · ") : undefined,
        searchText: `${s.short_label} ${s.full_name} ${s.group_tag} ${s.source_id}`,
      };
    };

    if (!hasCustomSources) {
      return enabledSources.filter((s) => s.is_builtin).map((s) => buildOpt(s));
    }
    const builtins = enabledSources.filter((s) => s.is_builtin).map((s) => buildOpt(s, t("common.marketSource.groups.builtin")));
    const customRegions = enabledSources
      .filter((s) => !s.is_builtin && s.kind !== "structure")
      .map((s) => buildOpt(s, t("common.marketSource.groups.customLocations")));
    const structures = enabledSources
      .filter((s) => !s.is_builtin && s.kind === "structure")
      .map((s) => buildOpt(s, t("common.marketSource.groups.structures")));
    return [...builtins, ...customRegions, ...structures];
  }, [enabledSources, hasCustomSources, t, valueMode]);

  const selected = sourceByVal.get(value);
  const triggerTitle = selected
    ? [
        selected.full_name,
        selected.security_status !== null ? `sec ${selected.security_status.toFixed(2)}` : "",
        selected.status !== "ok" ? t(`common.marketSource.status.${selected.status}`) : "",
      ]
        .filter(Boolean)
        .join(" · ")
    : value;

  return (
    <RhineSelect
      value={value}
      onChange={(nextVal) => onChange(nextVal, sourceByVal.get(nextVal))}
      options={options}
      size={size}
      className={className}
      ariaLabel={ariaLabel ?? t("common.marketSource.selectAria")}
      title={triggerTitle}
      disabled={disabled}
      searchable={enabledSources.length > 8}
      searchPlaceholder={t("common.marketSource.searchPlaceholder")}
      triggerLabel={selected?.short_label}
      data-testid={dataTestId}
    />
  );
};
