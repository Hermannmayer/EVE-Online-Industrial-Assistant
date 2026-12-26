/** 部分启动弹窗（PartialStartDialog）。 */

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiSend } from "../../../lib/api";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineButton, RhineInput } from "../../ui/RhineControls";
import type { IndustryPlanRow } from "./types";

interface PartialStartDialogProps {
  open: boolean;
  plan: IndustryPlanRow | null;
  onOpenChange: (open: boolean) => void;
  onStarted: () => void;
  onError?: (title: string, detail: string) => void;
}

export const PartialStartDialog: React.FC<PartialStartDialogProps> = ({
  open,
  plan,
  onOpenChange,
  onStarted,
  onError,
}) => {
  const { t } = useTranslation();
  const maxLines = Math.max(1, (plan?.parallels ?? 2) - 1);
  const [lines, setLines] = useState("1");
  const [charName, setCharName] = useState("");
  const [allowShort, setAllowShort] = useState(false);
  const [allowBpShort, setAllowBpShort] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!plan) return;
    setLines("1");
    setCharName(String(plan.char_name ?? plan.character ?? ""));
    setAllowShort(false);
    setAllowBpShort(false);
  }, [plan]);

  const handleConfirm = async () => {
    if (!plan) return;
    const n = Number(lines);
    if (!Number.isInteger(n) || n < 1 || n > maxLines) {
      onError?.(
        t("dialogs.industry.partialStart.error.invalidParams"),
        t("dialogs.industry.partialStart.error.linesRange", { max: maxLines })
      );
      return;
    }
    setSubmitting(true);
    try {
      const res = await apiSend<{ ok?: boolean; message?: string }>("POST", `/api/industry/plans/${plan.id}/status`, {
        action: "partial_start",
        lines: n,
        char_name: charName.trim() || undefined,
        allow_short: allowShort,
        allow_bp_short: allowBpShort,
      });
      if (!res.ok) {
        onError?.(
          t("dialogs.industry.partialStart.error.startFailed"),
          res.message || t("dialogs.industry.partialStart.error.unknown")
        );
      } else {
        onStarted();
        onOpenChange(false);
      }
    } catch (err) {
      onError?.(t("dialogs.industry.partialStart.error.startFailed"), String(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={
        plan
          ? t("dialogs.industry.partialStart.titleWithId", { id: plan.id })
          : t("dialogs.industry.partialStart.title")
      }
      subtitle={
        plan
          ? t("dialogs.industry.partialStart.subtitle", {
              name: plan.product_name ?? "",
              parallels: plan.parallels ?? 1,
            })
          : undefined
      }
      width={460}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>{t("dialogs.industry.partialStart.cancel")}</RhineButton>
          <RhineButton variant="primary" disabled={submitting} onClick={() => void handleConfirm()}>
            {submitting ? t("dialogs.industry.partialStart.submitting") : t("dialogs.industry.partialStart.confirm")}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <RhineInput
          label={t("dialogs.industry.partialStart.label.lines", { max: maxLines })}
          type="number"
          min={1}
          max={maxLines}
          value={lines}
          onChange={(e) => setLines(e.target.value)}
          className="w-28"
        />
        <RhineInput label={t("dialogs.industry.partialStart.label.character")} value={charName} onChange={(e) => setCharName(e.target.value)} className="w-full" />
        <div className="flex flex-col gap-1.5 text-[var(--text-secondary)]">
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={allowShort} onChange={(e) => setAllowShort(e.target.checked)} className="accent-[var(--primary)]" />
            <span>{t("dialogs.industry.partialStart.allowMaterialShort")}</span>
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={allowBpShort} onChange={(e) => setAllowBpShort(e.target.checked)} className="accent-[var(--primary)]" />
            <span>{t("dialogs.industry.partialStart.allowBlueprintShort")}</span>
          </label>
        </div>
      </div>
    </RhineDialog>
  );
};
