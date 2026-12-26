/** 部分启动弹窗（PartialStartDialog）。 */

import React, { useEffect, useState } from "react";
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
      onError?.("参数无效", `线数必须在 1 到 ${maxLines} 之间`);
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
        onError?.("部分启动失败", res.message || "未知错误");
      } else {
        onStarted();
        onOpenChange(false);
      }
    } catch (err) {
      onError?.("部分启动失败", String(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={plan ? `部分启动 #${plan.id}` : "部分启动"}
      subtitle={plan ? `${plan.product_name ?? ""}（当前并行 ${plan.parallels ?? 1} 线）` : undefined}
      width={460}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={submitting} onClick={() => void handleConfirm()}>
            {submitting ? "拆分启动中..." : "拆分并启动"}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <RhineInput
          label={`本次启动线数 (1 ~ ${maxLines})`}
          type="number"
          min={1}
          max={maxLines}
          value={lines}
          onChange={(e) => setLines(e.target.value)}
          className="w-28"
        />
        <RhineInput label="执行人物" value={charName} onChange={(e) => setCharName(e.target.value)} className="w-full" />
        <div className="flex flex-col gap-1.5 text-[var(--text-secondary)]">
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={allowShort} onChange={(e) => setAllowShort(e.target.checked)} className="accent-[var(--primary)]" />
            <span>允许材料缺口强行启动</span>
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={allowBpShort} onChange={(e) => setAllowBpShort(e.target.checked)} className="accent-[var(--primary)]" />
            <span>允许蓝图缺口强行启动</span>
          </label>
        </div>
      </div>
    </RhineDialog>
  );
};
