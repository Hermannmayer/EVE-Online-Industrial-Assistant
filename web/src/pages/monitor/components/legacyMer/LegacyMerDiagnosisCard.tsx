/** 经典 MER 面板的市场诊断条。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineCard } from "../../../../components/ui/RhineControls";
import type { MerDiagnosis } from "../../types/legacyMer";
import { diagToneClass } from "./legacyMerFormat";

interface LegacyMerDiagnosisCardProps {
  diagnosis: MerDiagnosis[];
}

export const LegacyMerDiagnosisCard: React.FC<LegacyMerDiagnosisCardProps> = ({ diagnosis }) => {
  const { t } = useTranslation();
  if (diagnosis.length === 0) return null;
  return (
    <RhineCard
      title={t("monitor.mer.diagnosisTitle")}
      className="shrink-0"
    >
      <div className="px-3 py-2 flex flex-col gap-1" style={{ fontSize: "var(--fs-sm)" }}>
        {diagnosis.map((d, i) => (
          <div key={i} className={`leading-relaxed ${diagToneClass(d.tone)}`}>
            · {d.text}
          </div>
        ))}
      </div>
    </RhineCard>
  );
};
