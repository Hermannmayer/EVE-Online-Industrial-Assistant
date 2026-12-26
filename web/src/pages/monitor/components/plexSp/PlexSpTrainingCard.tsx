/** 角色 SP 训练档案与订阅参数卡片。 */

import React from "react";
import type { Dispatch, SetStateAction } from "react";
import { fmtNum } from "../../../../lib/api";
import { RhineButton, RhineCard, RhineInput } from "../../../../components/ui/RhineControls";
import type { TrainingProfile } from "../../types/plexSp";
import { fmtSignedIsk, valueToneClass } from "./plexSpFormat";

const REMAP_OPTIONS = [
  { key: "mapped", label: "专精 27/21" },
  { key: "balanced", label: "均衡 20/20" },
] as const;

const IMPLANT_OPTIONS = [
  { val: 0, label: "无" },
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
  { val: 500, label: "500 PLEX (原价)" },
  { val: 325, label: "325 PLEX (年卡折合)" },
  { val: 200, label: "200 PLEX (MCT折合)" },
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
  return (
    <RhineCard title="角色 SP 训练档案与订阅参数" className="shrink-0">
      <div className="p-2.5 flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2" style={{ fontSize: "var(--fs-sm)" }}>
          <div className="flex items-center gap-1">
            <span className="text-[var(--text-secondary)]">属性分配：</span>
            {REMAP_OPTIONS.map((opt) => (
              <RhineButton
                key={opt.key}
                size="compact"
                variant={remapMode === opt.key ? "primary" : "default"}
                onClick={() => setRemapMode(opt.key)}
              >
                {opt.label}
              </RhineButton>
            ))}
          </div>

          <div className="flex items-center gap-1">
            <span className="text-[var(--text-secondary)]">脑插：</span>
            {IMPLANT_OPTIONS.map((opt) => (
              <RhineButton
                key={opt.val}
                size="compact"
                variant={implantBonus === opt.val ? "primary" : "default"}
                onClick={() => setImplantBonus(opt.val)}
              >
                {opt.label}
              </RhineButton>
            ))}
          </div>

          <div className="flex items-center gap-1">
            <span className="text-[var(--text-secondary)]">生物学：</span>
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
            <span className="text-[var(--text-secondary)]">角色 SP：</span>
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
          <span className="text-[var(--text-secondary)]">单月订阅成本：</span>
          {MONTHLY_PLEX_PRESETS.map((opt) => (
            <RhineButton
              key={opt.val}
              size="compact"
              variant={monthlyPlex === opt.val ? "primary" : "default"}
              onClick={() => setMonthlyPlex(opt.val)}
            >
              {opt.label}
            </RhineButton>
          ))}
          <RhineInput
            label="自定义"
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
            <span className="text-[var(--text-secondary)]">训练速度：</span>
            <strong className="text-[var(--text-primary)] tabular-nums">
              {profile?.sp_per_hour != null ? `${fmtNum(profile.sp_per_hour, 0)} SP/h` : "—"}
            </strong>
          </span>
          <span>
            <span className="text-[var(--text-secondary)]">月产 SP：</span>
            <strong className="text-[var(--text-primary)] tabular-nums">
              {profile?.monthly_sp != null ? `${fmtNum(profile.monthly_sp, 0)} SP` : "—"}
            </strong>
          </span>
          <span>
            <span className="text-[var(--text-secondary)]">月可提取：</span>
            <strong className="text-[var(--accent-green)] tabular-nums">
              {profile?.monthly_extractions != null ? `${profile.monthly_extractions.toFixed(2)} 管/月` : "—"}
            </strong>
          </span>
          <span>
            <span className="text-[var(--text-secondary)]">单号月净盈亏：</span>
            <strong className={`tabular-nums ${valueToneClass(skillFarmMonthlyNet)}`}>
              {fmtSignedIsk(skillFarmMonthlyNet, 0)}
            </strong>
          </span>
        </div>
      </div>
    </RhineCard>
  );
};
