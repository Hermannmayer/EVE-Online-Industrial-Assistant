/** 人物产线占用总览弹窗（CharUsageDialog）。 */

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../../../lib/api";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineBadge } from "../../ui/RhineControls";

interface OccupancyRow {
  name: string;
  statusText: string;
  statusToken: string;
  lines: { line: string; label: string; active: number; max: number; cap: number }[];
}

interface CharUsageDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export const CharUsageDialog: React.FC<CharUsageDialogProps> = ({ open, onOpenChange }) => {
  const { t } = useTranslation();
  const [summary, setSummary] = useState("");
  const [rows, setRows] = useState<OccupancyRow[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    void apiGet<{ summary?: string; rows?: OccupancyRow[] }>("/api/industry/summary/char_usage")
      .then((res) => {
        setSummary(res.summary ?? "");
        setRows(res.rows ?? []);
      })
      .catch(() => setRows([]))
      .finally(() => setLoading(false));
  }, [open]);

  return (
    <RhineDialog open={open} onOpenChange={onOpenChange} title={t("dialogs.industry.charUsage.title")} subtitle={summary} width={660}>
      {loading ? (
        <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">{t("dialogs.industry.charUsage.loading")}</div>
      ) : rows.length === 0 ? (
        <div className="py-10 text-center text-[12px] text-[var(--text-secondary)]">{t("dialogs.industry.charUsage.empty")}</div>
      ) : (
        <div className="space-y-2.5">
          {rows.map((r) => (
            <div key={r.name} className="p-2.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[12px] font-semibold text-[var(--text-bright)]">{r.name}</span>
                <RhineBadge tone={r.statusToken === "ACCENT_RED" ? "red" : r.statusToken === "ACCENT_GREEN" ? "green" : "primary"}>
                  {r.statusText}
                </RhineBadge>
              </div>
              <div className="grid grid-cols-3 gap-2 text-[11px]">
                {r.lines.map((ln) => {
                  const pct = ln.max > 0 ? Math.min(100, (ln.active / ln.max) * 100) : 0;
                  return (
                    <div key={ln.line} className="space-y-1">
                      <div className="flex justify-between text-[var(--text-secondary)]">
                        <span>{ln.label}</span>
                        <span>
                          {ln.active}/{ln.max}
                        </span>
                      </div>
                      <div className="h-2 bg-[var(--bg-dark)] border border-[var(--border)]/60 rounded-[1px] overflow-hidden">
                        <div
                          className={`h-full ${ln.active > ln.max ? "bg-[var(--accent-red)]" : "bg-[var(--primary)]"}`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      )}
    </RhineDialog>
  );
};
