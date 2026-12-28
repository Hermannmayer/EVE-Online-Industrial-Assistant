/** 库存蓝图绑定选择器弹窗（BlueprintPickerDialog）。 */

import React, { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend, fmtNum } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineBadge, RhineButton } from "../../ui/RhineControls";
import { RhineContextMenu, type RhineMenuItem } from "../../ui/RhineContextMenu";
import { useTableVirtualizer } from "../../table/useTableVirtualizer";

interface BlueprintPickerOption {
  id: number;
  is_bpo: boolean;
  type_label: string;
  me_level: number;
  te_level: number;
  available_runs: number | null;
  available_runs_text: string;
  hangar_id?: number | null;
  hangar_name: string;
  bound: boolean;
  occupied: boolean;
  disabled: boolean;
  runs_short: boolean;
  status: string;
  status_token: string;
}

interface BlueprintPickerData {
  plan_id: number;
  activity?: string;
  blueprint_type_id?: number | null;
  name?: string;
  is_blueprint?: boolean;
  kind_label?: string;
  need: number;
  runs: number;
  bound_ids: number[];
  capacity: number;
  empty_hint?: string;
  can_invent?: boolean;
  t1_blueprint_type_id?: number | null;
  t1_blueprint_name?: string;
  options: BlueprintPickerOption[];
}

export const BlueprintPickerDialog: React.FC<{
  open: boolean;
  planId: number | null;
  planName?: string;
  onOpenChange: (o: boolean) => void;
  onSaved: () => void;
  onError: (msg: string) => void;
  onCreatePrereq?: (req: {
    mode: "invention" | "copying";
    typeId: number;
    name: string;
    runs: number;
    parallels: number;
  }) => void;
}> = ({ open, planId, planName, onOpenChange, onSaved, onError, onCreatePrereq }) => {
  const { t } = useTranslation();
  const [data, setData] = useState<BlueprintPickerData | null>(null);
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [optMenu, setOptMenu] = useState<{ x: number; y: number; opt: BlueprintPickerOption } | null>(null);

  const onBpErrorRef = useRef(onError);
  onBpErrorRef.current = onError;

  useEffect(() => {
    if (!open || !planId) return;
    let cancelled = false;
    setLoading(true);
    setError("");
    void apiGet<BlueprintPickerData>(`/api/industry/plans/${planId}/blueprints`)
      .then((res) => {
        if (cancelled) return;
        setData(res);
        setSelectedIds(new Set(res.bound_ids ?? []));
      })
      .catch((err) => {
        if (cancelled) return;
        setData(null);
        setError(String(err));
        onBpErrorRef.current(String(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, planId]);

  const need = data?.need ?? 1;
  const options = data?.options ?? [];
  const { scrollRef, indices, topPad, bottomPad } = useTableVirtualizer(options.length, { estimateSize: 32 });

  const toggleOption = (opt: BlueprintPickerOption, checked: boolean) => {
    if (opt.disabled) return;
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (checked) {
        if (next.size >= need) {
          setError(
            t("dialogs.industry.blueprintPicker.error.tooMany", {
              need,
              kind: data?.kind_label ?? t("dialogs.industry.blueprintPicker.blueprintFallback"),
            })
          );
          return prev;
        }
        next.add(opt.id);
      } else {
        next.delete(opt.id);
      }
      setError("");
      return next;
    });
  };

  const handleSave = async () => {
    if (!planId) return;
    setSaving(true);
    setError("");
    try {
      await apiSend("PUT", `/api/industry/plans/${planId}/blueprints`, {
        blueprint_ids: Array.from(selectedIds),
      });
      onSaved();
      onOpenChange(false);
    } catch (err) {
      const msg = String(err);
      setError(msg);
      onError(msg);
    } finally {
      setSaving(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("dialogs.industry.blueprintPicker.title")}
      subtitle={planId ? `#${planId} ${planName ?? data?.name ?? ""}` : undefined}
      width={720}
      error={error}
      footer={
        <div className="flex items-center justify-between w-full gap-2">
          <span className="text-[11px] text-[var(--text-secondary)]">
            {t("dialogs.industry.blueprintPicker.selectedPrefix")}
            <b className="text-[var(--text-bright)]">{selectedIds.size}</b>
            {t("dialogs.industry.blueprintPicker.selectedSuffix", { need })}
          </span>
          <div className="flex items-center gap-2">
            <RhineButton onClick={() => onOpenChange(false)}>{t("dialogs.industry.blueprintPicker.cancel")}</RhineButton>
            <RhineButton
              variant="primary"
              disabled={saving || loading || !planId || (data?.is_blueprint === false)}
              onClick={() => void handleSave()}
            >
              {saving ? t("dialogs.industry.blueprintPicker.saving") : t("dialogs.industry.blueprintPicker.done")}
            </RhineButton>
          </div>
        </div>
      }
    >
      <div className="space-y-3 text-[12px]">
        {loading ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">
            {t("dialogs.industry.blueprintPicker.loading")}
          </div>
        ) : !data ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">
            {t("dialogs.industry.blueprintPicker.loadFailed")}
          </div>
        ) : (
          <>
            <div className="px-2.5 py-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[var(--text-secondary)] flex items-center justify-between gap-2 flex-wrap">
              <span>
                {t("dialogs.industry.blueprintPicker.needPrefix")}
                <b className="text-[var(--text-bright)]">{data.need}</b>
                {t("dialogs.industry.blueprintPicker.needSuffix", {
                  name: data.name || "—",
                  kind: data.kind_label ?? t("dialogs.industry.blueprintPicker.blueprintFallback"),
                  runs: fmtNum(data.runs),
                })}
              </span>
              <div className="flex items-center gap-1.5 flex-wrap">
                {onCreatePrereq && data.can_invent && data.blueprint_type_id && (
                  <RhineButton
                    size="compact"
                    variant="primary"
                    onClick={() => {
                      const needTotal = Math.max(1, Number(data.need ?? 1) * Number(data.runs ?? 1));
                      onOpenChange(false);
                      onCreatePrereq({
                        mode: "invention",
                        typeId: Number(data.blueprint_type_id),
                        name: data.name || planName || "",
                        runs: needTotal,
                        parallels: 1,
                      });
                    }}
                  >
                    {t("dialogs.industry.blueprintPicker.prereqInvention")}
                  </RhineButton>
                )}
                {onCreatePrereq &&
                  data.is_blueprint !== false &&
                  (data.activity === "invention" || (data.activity === "manufacturing" && !data.can_invent)) &&
                  (data.t1_blueprint_type_id || data.blueprint_type_id) && (
                    <RhineButton
                      size="compact"
                      onClick={() => {
                        const targetBp = Number(data.t1_blueprint_type_id || data.blueprint_type_id);
                        const targetName = data.t1_blueprint_name || data.name || planName || "";
                        onOpenChange(false);
                        onCreatePrereq({
                          mode: "copying",
                          typeId: targetBp,
                          name: targetName,
                          runs: Math.max(1, Number(data.runs ?? 1)),
                          parallels: Math.max(1, Number(data.need ?? 1)),
                        });
                      }}
                    >
                      {t("dialogs.industry.blueprintPicker.prereqCopy")}
                    </RhineButton>
                  )}
                {selectedIds.size > 0 && (
                  <RhineButton size="compact" onClick={() => setSelectedIds(new Set())}>
                    {t("dialogs.industry.blueprintPicker.clearSelection")}
                  </RhineButton>
                )}
              </div>
            </div>

            {data.empty_hint ? (
              <div className="py-8 px-4 text-center text-[var(--accent-yellow)] border border-dashed border-[var(--border)] rounded-[2px]">
                {data.empty_hint}
              </div>
            ) : (
              <div ref={scrollRef} className="max-h-[52vh] overflow-auto border border-[var(--border)] rounded-[2px]">
                <table className="w-full text-left border-collapse text-[12px]">
                  <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                    <tr>
                      <th className="px-2 py-1.5 text-center w-10">{t("dialogs.industry.blueprintPicker.table.select")}</th>
                      <th className="px-2 py-1.5 w-16">{t("dialogs.industry.blueprintPicker.table.type")}</th>
                      <th className="px-2 py-1.5 text-center w-14">ME</th>
                      <th className="px-2 py-1.5 text-center w-14">TE</th>
                      <th className="px-2 py-1.5 text-right w-24">{t("dialogs.industry.blueprintPicker.table.availableRuns")}</th>
                      <th className="px-2 py-1.5 w-36">{t("dialogs.industry.blueprintPicker.table.hangar")}</th>
                      <th className="px-2 py-1.5">{t("dialogs.industry.blueprintPicker.table.status")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]/40">
                    {topPad > 0 && (
                      <tr aria-hidden="true">
                        <td colSpan={7} style={{ height: topPad, padding: 0, border: 0 }} />
                      </tr>
                    )}
                    {indices.map((idx) => {
                      const opt = options[idx];
                      const isChecked = selectedIds.has(opt.id);
                      return (
                        <tr
                          key={opt.id}
                          onContextMenu={(ev) => {
                            ev.preventDefault();
                            setOptMenu({ x: ev.clientX, y: ev.clientY, opt });
                          }}
                          className={
                            opt.disabled
                              ? "opacity-55 bg-[var(--bg-surface)]/50"
                              : "hover:bg-[var(--bg-hover)]/40 cursor-pointer"
                          }
                          onClick={() => !opt.disabled && toggleOption(opt, !isChecked)}
                        >
                          <td className="px-2 py-1.5 text-center" onClick={(e) => e.stopPropagation()}>
                            <input
                              type="checkbox"
                              checked={isChecked}
                              disabled={opt.disabled}
                              onChange={(e) => toggleOption(opt, e.target.checked)}
                              className="accent-[var(--primary)]"
                            />
                          </td>
                          <td className="px-2 py-1.5">{opt.type_label}</td>
                          <td className="px-2 py-1.5 text-center font-mono">{opt.me_level}</td>
                          <td className="px-2 py-1.5 text-center font-mono">{opt.te_level}</td>
                          <td className="px-2 py-1.5 text-right font-mono">{opt.available_runs_text}</td>
                          <td className="px-2 py-1.5 truncate max-w-[140px]" title={opt.hangar_name}>
                            {opt.hangar_name || "—"}
                          </td>
                          <td className="px-2 py-1.5">
                            {opt.occupied ? (
                              <RhineBadge tone="neutral">
                                {opt.status || t("dialogs.industry.blueprintPicker.badge.occupied")}
                              </RhineBadge>
                            ) : opt.runs_short ? (
                              <RhineBadge tone="yellow">
                                {opt.status || t("dialogs.industry.blueprintPicker.badge.runsShort")}
                              </RhineBadge>
                            ) : (
                              <RhineBadge tone="green">
                                {opt.status || t("dialogs.industry.blueprintPicker.badge.available")}
                              </RhineBadge>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                    {bottomPad > 0 && (
                      <tr aria-hidden="true">
                        <td colSpan={7} style={{ height: bottomPad, padding: 0, border: 0 }} />
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </div>

      <RhineContextMenu
        open={Boolean(optMenu)}
        x={optMenu?.x ?? 0}
        y={optMenu?.y ?? 0}
        onClose={() => setOptMenu(null)}
        items={
          optMenu
            ? (() => {
                const o = optMenu.opt;
                const checked = selectedIds.has(o.id);
                return [
                  {
                    key: "toggle",
                    label: checked
                      ? t("dialogs.industry.blueprintPicker.menu.unbindSelected")
                      : t("dialogs.industry.blueprintPicker.menu.select"),
                    icon: "check",
                    checked,
                    disabled: o.disabled,
                    onClick: () => toggleOption(o, !checked),
                  },
                  { key: "div-1", divider: true },
                  {
                    key: "copy-summary",
                    label: t("dialogs.industry.blueprintPicker.menu.copySummary"),
                    icon: "copy",
                    onClick: async () => {
                      const ok = await copyToClipboard(
                        t("dialogs.industry.blueprintPicker.menu.copySummaryText", {
                          type: o.type_label,
                          me: o.me_level,
                          te: o.te_level,
                          runs: o.available_runs_text,
                          hangar: o.hangar_name || "—",
                        })
                      );
                      if (!ok) onBpErrorRef.current("Clipboard write failed");
                    },
                  },
                  {
                    key: "copy-id",
                    label: t("dialogs.industry.blueprintPicker.menu.copyId", { id: o.id }),
                    icon: "copy",
                    onClick: async () => {
                      if (!(await copyToClipboard(String(o.id)))) onBpErrorRef.current("Clipboard write failed");
                    },
                  },
                  {
                    key: "copy-hangar",
                    label: t("dialogs.industry.blueprintPicker.menu.copyHangar"),
                    icon: "warehouse",
                    disabled: !o.hangar_name,
                    onClick: async () => {
                      if (!(await copyToClipboard(o.hangar_name))) onBpErrorRef.current("Clipboard write failed");
                    },
                  },
                ] satisfies RhineMenuItem[];
              })()
            : []
        }
      />
    </RhineDialog>
  );
};
