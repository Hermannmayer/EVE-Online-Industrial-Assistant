/** 部分启动弹窗（PartialStartDialog）。 */

import React, { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineButton } from "../../ui/RhineControls";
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
  const totalLines = Math.max(2, Number(plan?.parallels ?? 2));
  const maxLines = Math.max(1, totalLines - 1);
  const runsPerLine = Math.max(1, Number(plan?.runs ?? 1));
  const [lines, setLines] = useState("1");
  const [charName, setCharName] = useState("");
  const [charNames, setCharNames] = useState<string[]>([]);
  const [charsLoading, setCharsLoading] = useState(false);
  const [allowShort, setAllowShort] = useState(false);
  const [allowBpShort, setAllowBpShort] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!open || !plan) return;
    setLines("1");
    setCharName(String(plan.char_name ?? plan.character ?? "").trim());
    setAllowShort(false);
    setAllowBpShort(false);

    let cancelled = false;
    setCharsLoading(true);
    void apiGet<{ names?: string[] }>("/api/system/characters")
      .then((res) => {
        if (cancelled) return;
        const list = Array.isArray(res.names)
          ? res.names.map((n) => String(n).trim()).filter(Boolean)
          : [];
        setCharNames(list);
      })
      .catch(() => {
        if (!cancelled) setCharNames([]);
      })
      .finally(() => {
        if (!cancelled) setCharsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, plan]);

  const charOptions = useMemo(() => {
    const seen = new Set<string>();
    const options: string[] = [];
    for (const name of charNames) {
      if (!seen.has(name)) {
        seen.add(name);
        options.push(name);
      }
    }
    const current = charName.trim();
    if (current && !seen.has(current)) {
      options.unshift(current);
    }
    return options;
  }, [charNames, charName]);

  const parsedLines = Number(lines);
  const validLines = Number.isInteger(parsedLines) && parsedLines >= 1 && parsedLines <= maxLines;
  const startLines = validLines ? parsedLines : Math.min(Math.max(1, Math.round(parsedLines) || 1), maxLines);
  const remainLines = Math.max(0, totalLines - startLines);
  const startTotalRuns = startLines * runsPerLine;
  const remainTotalRuns = remainLines * runsPerLine;

  const quickPresets = useMemo(() => {
    const half = Math.max(1, Math.floor(totalLines / 2));
    const list: { key: string; label: string; value: number }[] = [
      { key: "one", label: "1", value: 1 },
    ];
    if (half > 1 && half < maxLines) {
      list.push({
        key: "half",
        label: t("dialogs.industry.partialStart.preset.half", { count: half }),
        value: half,
      });
    }
    if (maxLines > 1) {
      list.push({
        key: "max",
        label: t("dialogs.industry.partialStart.preset.max", { count: maxLines }),
        value: maxLines,
      });
    }
    return list;
  }, [maxLines, totalLines, t]);

  const stepLines = (delta: number) => {
    const next = Math.min(maxLines, Math.max(1, startLines + delta));
    setLines(String(next));
  };

  const handleConfirm = async () => {
    if (!plan) return;
    if (!validLines) {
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
        lines: parsedLines,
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

  const shortfallCount = Number(plan?.shortfall_count ?? 0);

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
      width={480}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>{t("dialogs.industry.partialStart.cancel")}</RhineButton>
          <RhineButton
            variant="primary"
            disabled={submitting || !validLines}
            onClick={() => void handleConfirm()}
          >
            {submitting
              ? t("dialogs.industry.partialStart.submitting")
              : t("dialogs.industry.partialStart.confirmCount", { count: startLines })}
          </RhineButton>
        </>
      }
    >
      <form
        className="space-y-3.5 text-[12px]"
        onSubmit={(e) => {
          e.preventDefault();
          if (!submitting && validLines) void handleConfirm();
        }}
      >
        <div className="space-y-2">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[var(--text-secondary)]">
              {t("dialogs.industry.partialStart.label.lines", { max: maxLines })}
            </span>
            <div className="flex items-center gap-1">
              {quickPresets.map((preset) => {
                const active = startLines === preset.value && validLines;
                return (
                  <button
                    key={preset.key}
                    type="button"
                    onClick={() => setLines(String(preset.value))}
                    className={`px-2 py-0.5 rounded-[2px] border text-[11px] tabular-nums transition-colors cursor-pointer ${
                      active
                        ? "bg-[var(--primary)]/15 border-[var(--primary)] text-[var(--primary)] font-medium"
                        : "bg-[var(--bg-surface-light)] border-[var(--border)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:border-[var(--primary)]/50"
                    }`}
                  >
                    {preset.label}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => stepLines(-1)}
              disabled={startLines <= 1}
              aria-label={t("dialogs.industry.partialStart.aria.decreaseLines")}
              className="h-8 w-8 shrink-0 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-primary)] hover:border-[var(--primary)]/60 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
            >
              -
            </button>
            <input
              type="number"
              min={1}
              max={maxLines}
              value={lines}
              onChange={(e) => setLines(e.target.value)}
              className="h-8 w-20 shrink-0 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] px-2 text-center tabular-nums text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
            />
            <button
              type="button"
              onClick={() => stepLines(1)}
              disabled={startLines >= maxLines}
              aria-label={t("dialogs.industry.partialStart.aria.increaseLines")}
              className="h-8 w-8 shrink-0 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-primary)] hover:border-[var(--primary)]/60 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
            >
              +
            </button>
            {maxLines > 1 && (
              <input
                type="range"
                min={1}
                max={maxLines}
                step={1}
                value={startLines}
                onChange={(e) => setLines(e.target.value)}
                className="flex-1 min-w-0 accent-[var(--primary)] cursor-pointer"
              />
            )}
          </div>

          <div className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] text-[11px] tabular-nums">
            <span className="text-[var(--text-primary)]">
              {t("dialogs.industry.partialStart.preview.start", {
                lines: startLines,
                runs: runsPerLine,
                total: startTotalRuns,
              })}
            </span>
            <span className="text-[var(--text-secondary)]">
              {t("dialogs.industry.partialStart.preview.remain", {
                lines: remainLines,
                runs: runsPerLine,
                total: remainTotalRuns,
              })}
            </span>
          </div>
        </div>

        <label className="flex flex-col gap-1">
          <span className="text-[var(--text-secondary)]">
            {t("dialogs.industry.partialStart.label.character")}
          </span>
          <select
            value={charName}
            onChange={(e) => setCharName(e.target.value)}
            disabled={charsLoading && charOptions.length === 0}
            className="h-8 w-full px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[12px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)] transition-colors cursor-pointer"
          >
            <option value="">{t("dialogs.industry.partialStart.characterDefault")}</option>
            {charOptions.map((name) => (
              <option key={name} value={name}>
                {charNames.includes(name)
                  ? name
                  : t("dialogs.industry.partialStart.characterCurrentUnlisted", { name })}
              </option>
            ))}
          </select>
        </label>

        <div className="space-y-1.5 px-2.5 py-2 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)]/70">
          {shortfallCount > 0 && (
            <div className="text-[11px] text-[var(--accent-yellow)]">
              {t("dialogs.industry.partialStart.shortfallHint", { count: shortfallCount })}
            </div>
          )}
          <div className="flex flex-col gap-1.5 text-[var(--text-secondary)]">
            <label className="flex items-center gap-2 cursor-pointer hover:text-[var(--text-primary)] transition-colors">
              <input
                type="checkbox"
                checked={allowShort}
                onChange={(e) => setAllowShort(e.target.checked)}
                className="accent-[var(--primary)]"
              />
              <span>{t("dialogs.industry.partialStart.allowMaterialShort")}</span>
            </label>
            <label className="flex items-center gap-2 cursor-pointer hover:text-[var(--text-primary)] transition-colors">
              <input
                type="checkbox"
                checked={allowBpShort}
                onChange={(e) => setAllowBpShort(e.target.checked)}
                className="accent-[var(--primary)]"
              />
              <span>{t("dialogs.industry.partialStart.allowBlueprintShort")}</span>
            </label>
          </div>
        </div>
      </form>
    </RhineDialog>
  );
};
