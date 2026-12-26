/** 角色 SP 训练档案与订阅参数卡片。 */

import React from "react";
import type { Dispatch, SetStateAction } from "react";
import { useTranslation } from "react-i18next";
import { fmtNum } from "../../../../lib/api";
import { RhineButton, RhineCard, RhineInput } from "../../../../components/ui/RhineControls";
import type { TrainingProfile } from "../../types/plexSp";
import { fmtSignedIsk, valueToneClass } from "./plexSpFormat";

const REMAP_OPTIONS = [
  { key: "mapped", labelKey: "monitor.plex.remapSpecialized" },
  { key: "balanced", labelKey: "monitor.plex.remapBalanced" },
] as const;

const IMPLANT_OPTIONS = [
  { val: 0, labelKey: "monitor.plex.none" },
  { val: 3, label: "+3" },
  { val: 4, label: "+4" },
  { val: 5, label: "+5" },
] as const;

const TIER_OPTIONS = [
  { key: "lt5m", label: "<5M" },
  { key: "5to50m", label: "5–50M" },
  { key: "50to80m", label: "50–80M" },
  { key: "gt80m", label: ">80M" },
] as const;

const MONTHLY_PLEX_PRESETS = [
  { val: 500, labelKey: "monitor.plex.plexPresetBase" },
  { val: 325, labelKey: "monitor.plex.plexPresetYearly" },
  { val: 200, labelKey: "monitor.plex.plexPresetMct" },
] as const;

interface PlexSpTrainingCardProps {
  remapMode: string;
  setRemapMode: Dispatch<SetStateAction<string>>;
  implantBonus: number;
  setImplantBonus: Dispatch<SetStateAction<number>>;
  biologyLevel: number;
  setBiologyLevel: Dispatch<SetStateAction<number>>;
  spTier: string;
  setSpTier: Dispatch<SetStateAction<string>>;
  monthlyPlex: number;
  setMonthlyPlex: Dispatch<SetStateAction<number>>;
  updateMonthlyPlex: (raw: string) => void;
  profile: TrainingProfile | null | undefined;
  skillFarmMonthlyNet: number | null | undefined;
}

export const PlexSpTrainingCard: React.FC<PlexSpTrainingCardProps> = ({
  remapMode,
  setRemapMode,
  implantBonus,
  setImplantBonus,
  biologyLevel,
  setBiologyLevel,
  spTier,
  setSpTier,
  monthlyPlex,
  setMonthlyPlex,
  updateMonthlyPlex,
  profile,
  skillFarmMonthlyNet,
}) => {
  const { t } = useTranslation();
  return (
    <RhineCard title={t("monitor.plex.trainingCardTitle")} className="shrink-0">
      <div className="p-2.5 flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2" style={{ fontSize: "var(--fs-sm)" }}>
          <div className="flex items-center gap-1">
            <span className="text-[var(--text-secondary)]">{t("monitor.plex.attributeAllocation")}</span>
            {REMAP_OPTIONS.map((opt) => (
              <RhineButton
                key={opt.key}
                size="compact"
                variant={remapMode === opt.key ? "primary" : "default"}
                onClick={() => setRemapMode(opt.key)}
              >
                {t(opt.labelKey)}
              </RhineButton>
            ))}
          </div>

          <div className="flex items-center gap-1">
            <span className="text-[var(--text-secondary)]">{t("monitor.plex.implantsLabel")}</span>
            {IMPLANT_OPTIONS.map((opt) => (
              <RhineButton
                key={opt.val}
                size="compact"
                variant={implantBonus === opt.val ? "primary" : "default"}
                onClick={() => setImplantBonus(opt.val)}
              >
                {"labelKey" in opt ? t(opt.labelKey) : opt.label}
              </RhineButton>
            ))}
          </div>

          <div className="flex items-center gap-1">
            <span className="text-[var(--text-secondary)]">{t("monitor.plex.biologyLabel")}</span>
            {[0, 1, 2, 3, 4, 5].map((lv) => (
              <RhineButton
                key={lv}
                size="compact"
                variant={biologyLevel === lv ? "primary" : "default"}
                onClick={() => setBiologyLevel(lv)}
              >
                Lv{lv}
              </RhineButton>
            ))}
          </div>

          <div className="flex items-center gap-1">
            <span className="text-[var(--text-secondary)]">{t("monitor.plex.characterSpLabel")}</span>
            {TIER_OPTIONS.map((opt) => (
              <RhineButton
                key={opt.key}
                size="compact"
                variant={spTier === opt.key ? "primary" : "default"}
                onClick={() => setSpTier(opt.key)}
              >
                {opt.label}
              </RhineButton>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2" style={{ fontSize: "var(--fs-sm)" }}>
          <span className="text-[var(--text-secondary)]">{t("monitor.plex.monthlySubscriptionCost")}</span>
          {MONTHLY_PLEX_PRESETS.map((opt) => (
            <RhineButton
              key={opt.val}
              size="compact"
              variant={monthlyPlex === opt.val ? "primary" : "default"}
              onClick={() => setMonthlyPlex(opt.val)}
            >
              {t(opt.labelKey)}
            </RhineButton>
          ))}
          <RhineInput
            label={t("monitor.plex.custom")}
            type="number"
            min={50}
            max={1000}
            value={monthlyPlex}
            onChange={(e) => updateMonthlyPlex(e.target.value)}
            className="w-20 py-0.5 tabular-nums"
          />
        </div>

        <div className="flex flex-wrap items-center gap-5 pt-1 border-t border-[var(--border)]/60" style={{ fontSize: "var(--fs-sm)" }}>
          <span>
            <span className="text-[var(--text-secondary)]">{t("monitor.plex.trainingSpeed")}</span>
            <strong className="text-[var(--text-primary)] tabular-nums">
              {profile?.sp_per_hour != null ? `${fmtNum(profile.sp_per_hour, 0)} SP/h` : "—"}
            </strong>
          </span>
          <span>
            <span className="text-[var(--text-secondary)]">{t("monitor.plex.monthlySpProduced")}</span>
            <strong className="text-[var(--text-primary)] tabular-nums">
              {profile?.monthly_sp != null ? `${fmtNum(profile.monthly_sp, 0)} SP` : "—"}
            </strong>
          </span>
          <span>
            <span className="text-[var(--text-secondary)]">{t("monitor.plex.monthlyExtractable")}</span>
            <strong className="text-[var(--accent-green)] tabular-nums">
              {profile?.monthly_extractions != null
                ? t("monitor.plex.extractionsPerMonth", { value: profile.monthly_extractions.toFixed(2) })
                : "—"}
            </strong>
          </span>
          <span>
            <span className="text-[var(--text-secondary)]">{t("monitor.plex.monthlyNetPerAccount")}</span>
            <strong className={`tabular-nums ${valueToneClass(skillFarmMonthlyNet)}`}>
              {fmtSignedIsk(skillFarmMonthlyNet, 0)}
            </strong>
          </span>
        </div>
      </div>
    </RhineCard>
  );
};
