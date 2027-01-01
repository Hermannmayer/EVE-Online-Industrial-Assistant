/** ESI 与本地老数据衔接健康诊断与一键修复向导弹窗。 */

import React, { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";
import { RhineBadge, RhineButton, RhineSelect } from "../../ui/RhineControls";
import { RhineDialog } from "../../ui/RhineDialog";

interface CharacterAlignment {
  already_linked: Array<{ local_name: string; esi_character_id: number; esi_name: string }>;
  auto_matchable: Array<{ local_name: string; esi_character_id: number; esi_name: string }>;
  unlinked_local: Array<{ local_name: string }>;
  unlinked_esi: Array<{ esi_character_id: number; esi_name: string }>;
}

interface HealthReport {
  ok: boolean;
  esi_configured: boolean;
  issue_count: number;
  characters: CharacterAlignment & {
    auto_matchable_count: number;
    unlinked_local_count: number;
    unlinked_esi_count: number;
  };
  manual_hangars: {
    esi_bound_count: number;
    manual_with_stock_count: number;
    items: Array<{ hangar_id: number; name: string; item_count: number; cost_item_count: number }>;
  };
  duplicate_blueprints: {
    duplicate_count: number;
    pairs: Array<Record<string, unknown>>;
  };
  industry_plans: {
    unbound_active_plans: number;
    pending_started_count: number;
  };
  ledger_costs: {
    local_cost_item_count: number;
    opening_lots_count: number;
    local_plan_lots_count: number;
  };
}

export interface EsiReconcileWizardDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onReconciled?: () => void;
}

export const EsiReconcileWizardDialog: React.FC<EsiReconcileWizardDialogProps> = ({
  open,
  onOpenChange,
  onReconciled,
}) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const openDialog = useShellStore((s) => s.openDialog);

  const [report, setReport] = useState<HealthReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [charMappings, setCharMappings] = useState<Record<string, string>>({});

  const loadHealth = useCallback(async (signal?: { cancelled: boolean }) => {
    setLoading(true);
    setError("");
    try {
      const res = await apiGet<HealthReport>("/api/system/esi/reconcile/health");
      if (!signal?.cancelled) {
        setReport(res);
      }
    } catch (err) {
      if (!signal?.cancelled) {
        setError(String(err));
      }
    } finally {
      if (!signal?.cancelled) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    if (!open) return;
    const signal = { cancelled: false };
    void loadHealth(signal);
    return () => {
      signal.cancelled = true;
    };
  }, [open, loadHealth]);

  const runAction = async (key: string, fn: () => Promise<string>) => {
    if (busyKey) return;
    setBusyKey(key);
    setError("");
    try {
      const msg = await fn();
      pushToast(t("esiReconcile.doneTitle"), msg, "success");
      await loadHealth();
      onReconciled?.();
    } catch (err) {
      const msg = String(err);
      setError(msg);
      pushToast(t("esiReconcile.failTitle"), msg, "error");
    } finally {
      setBusyKey(null);
    }
  };

  const handleAutoAlign = () =>
    void runAction("align_auto", async () => {
      const res = await apiSend<{ updated_count?: number }>("POST", "/api/system/esi/reconcile/align-characters", {
        auto_match: true,
      });
      return t("esiReconcile.alignDone", { count: res.updated_count ?? 0 });
    });

  const handleManualAlign = () => {
    const mappings: Record<string, number> = {};
    for (const [localName, cidStr] of Object.entries(charMappings)) {
      const cid = Number(cidStr);
      if (Number.isFinite(cid) && cid > 0) {
        mappings[localName] = cid;
      }
    }
    if (Object.keys(mappings).length === 0) return;
    void runAction("align_manual", async () => {
      const res = await apiSend<{ updated_count?: number }>("POST", "/api/system/esi/reconcile/align-characters", {
        auto_match: true,
        mappings,
      });
      setCharMappings({});
      return t("esiReconcile.alignDone", { count: res.updated_count ?? 0 });
    });
  };

  const handleMergeBlueprints = () =>
    void runAction("merge_bp", async () => {
      const res = await apiSend<{ merged?: number }>("POST", "/api/inventory/blueprints/dedup-merge", {
        dry_run: false,
      });
      return t("esiReconcile.mergeBpDone", { count: res.merged ?? 0 });
    });

  const handleReconcilePlans = () =>
    void runAction("reconcile_plans", async () => {
      await apiSend("POST", "/api/industry/esi-jobs/reconcile-dedup");
      return t("esiReconcile.reconcilePlansDone");
    });

  const handleImportOpening = () =>
    void runAction("import_opening", async () => {
      const res = await apiSend<{ imported?: number }>("POST", "/api/system/esi/reconcile/import-opening-costs", {});
      return t("esiReconcile.importOpeningDone", { count: res.imported ?? 0 });
    });

  const handleClearOpening = () =>
    void runAction("clear_opening", async () => {
      const res = await apiSend<{ removed?: number }>("DELETE", "/api/system/esi/reconcile/opening-costs");
      return t("esiReconcile.clearOpeningDone", { count: res.removed ?? 0 });
    });

  const handleSyncAll = () =>
    void runAction("sync_all", async () => {
      const res = await apiSend<{ summary?: string }>("POST", "/api/system/esi/sync-all", { force: false });
      return res.summary || t("esiReconcile.syncAllDone");
    });

  const esiOptions = [
    { value: "", label: t("esiReconcile.selectEsiChar") },
    ...(report?.characters.unlinked_esi ?? []).map((c) => ({
      value: String(c.esi_character_id),
      label: `${c.esi_name} (${c.esi_character_id})`,
    })),
  ];

  const charIssue = (report?.characters.auto_matchable_count ?? 0) + (report?.characters.unlinked_local_count ?? 0);
  const dupBpCount = report?.duplicate_blueprints.duplicate_count ?? 0;
  const planIssue =
    (report?.industry_plans.pending_started_count ?? 0) + (report?.industry_plans.unbound_active_plans ?? 0);
  const localCostCount = report?.ledger_costs.local_cost_item_count ?? 0;
  const openingCount = report?.ledger_costs.opening_lots_count ?? 0;
  const manualWithStock = report?.manual_hangars.manual_with_stock_count ?? 0;

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("esiReconcile.title")}
      subtitle={t("esiReconcile.subtitle")}
      width={680}
      error={error}
      footer={
        <>
          <RhineButton disabled={loading || Boolean(busyKey)} onClick={() => void loadHealth()}>
            {t("esiReconcile.rescan")}
          </RhineButton>
          <RhineButton
            variant="primary"
            disabled={loading || Boolean(busyKey) || !report?.esi_configured}
            onClick={handleSyncAll}
          >
            {busyKey === "sync_all" ? t("esiReconcile.syncingAll") : t("esiReconcile.syncAll")}
          </RhineButton>
          <RhineButton onClick={() => onOpenChange(false)}>{t("esiReconcile.close")}</RhineButton>
        </>
      }
    >
      <div className="space-y-2.5 text-[12px]" data-testid="esi-reconcile-wizard">
        {loading && !report && (
          <div className="py-6 text-center text-[var(--text-secondary)]">{t("esiReconcile.loading")}</div>
        )}

        {report && (
          <>
            <div className="flex items-center justify-between px-2.5 py-1.5 rounded-[var(--radius-panel)] border border-[var(--border)] bg-[var(--bg-muted)]/40">
              <span className="text-[11px] text-[var(--text-secondary)]">
                {t("esiReconcile.summary", { count: report.issue_count })}
              </span>
              <RhineBadge tone={report.issue_count === 0 ? "green" : "yellow"}>
                {report.issue_count === 0 ? t("esiReconcile.statusClean") : t("esiReconcile.statusNeedsAction")}
              </RhineBadge>
            </div>

            <div className="p-2.5 rounded-[var(--radius-panel)] border border-[var(--border)] bg-[var(--bg-surface)] space-y-2">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="font-medium">{t("esiReconcile.chars.title")}</span>
                  <RhineBadge tone={charIssue === 0 ? "green" : "yellow"}>
                    {t("esiReconcile.chars.badge", {
                      auto: report.characters.auto_matchable_count,
                      unlinked: report.characters.unlinked_local_count,
                    })}
                  </RhineBadge>
                </div>
                <RhineButton
                  size="compact"
                  disabled={Boolean(busyKey) || report.characters.auto_matchable_count === 0}
                  onClick={handleAutoAlign}
                >
                  {t("esiReconcile.chars.autoBtn")}
                </RhineButton>
              </div>
              <p className="text-[11px] text-[var(--text-secondary)]">{t("esiReconcile.chars.desc")}</p>
              {report.characters.unlinked_local.length > 0 && report.characters.unlinked_esi.length > 0 && (
                <div className="space-y-1.5 pt-1 border-t border-[var(--border)]/60">
                  {report.characters.unlinked_local.map((loc) => (
                    <div key={loc.local_name} className="flex items-center justify-between gap-2">
                      <span className="text-[11px] truncate">{loc.local_name}</span>
                      <RhineSelect
                        size="compact"
                        value={charMappings[loc.local_name] ?? ""}
                        onChange={(val) => setCharMappings((prev) => ({ ...prev, [loc.local_name]: val }))}
                        options={esiOptions}
                        className="min-w-[200px]"
                      />
                    </div>
                  ))}
                  <div className="flex justify-end">
                    <RhineButton
                      size="compact"
                      variant="primary"
                      disabled={Boolean(busyKey) || !Object.values(charMappings).some(Boolean)}
                      onClick={handleManualAlign}
                    >
                      {t("esiReconcile.chars.bindBtn")}
                    </RhineButton>
                  </div>
                </div>
              )}
            </div>

            <div className="p-2.5 rounded-[var(--radius-panel)] border border-[var(--border)] bg-[var(--bg-surface)] space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="font-medium">{t("esiReconcile.hangars.title")}</span>
                  <RhineBadge tone={manualWithStock > 0 && report.manual_hangars.esi_bound_count > 0 ? "yellow" : "green"}>
                    {t("esiReconcile.hangars.badge", {
                      bound: report.manual_hangars.esi_bound_count,
                      manual: manualWithStock,
                    })}
                  </RhineBadge>
                </div>
                <RhineButton
                  size="compact"
                  onClick={() => {
                    onOpenChange(false);
                    openDialog("hangar-settings");
                  }}
                >
                  {t("esiReconcile.hangars.openBtn")}
                </RhineButton>
              </div>
              <p className="text-[11px] text-[var(--text-secondary)]">{t("esiReconcile.hangars.desc")}</p>
            </div>

            <div className="p-2.5 rounded-[var(--radius-panel)] border border-[var(--border)] bg-[var(--bg-surface)] space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="font-medium">{t("esiReconcile.blueprints.title")}</span>
                  <RhineBadge tone={dupBpCount === 0 ? "green" : "yellow"}>
                    {t("esiReconcile.blueprints.badge", { count: dupBpCount })}
                  </RhineBadge>
                </div>
                <RhineButton
                  size="compact"
                  disabled={Boolean(busyKey) || dupBpCount === 0}
                  onClick={handleMergeBlueprints}
                >
                  {t("esiReconcile.blueprints.mergeBtn")}
                </RhineButton>
              </div>
              <p className="text-[11px] text-[var(--text-secondary)]">{t("esiReconcile.blueprints.desc")}</p>
            </div>

            <div className="p-2.5 rounded-[var(--radius-panel)] border border-[var(--border)] bg-[var(--bg-surface)] space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="font-medium">{t("esiReconcile.plans.title")}</span>
                  <RhineBadge tone={planIssue === 0 ? "green" : "yellow"}>
                    {t("esiReconcile.plans.badge", {
                      pending: report.industry_plans.pending_started_count,
                      unbound: report.industry_plans.unbound_active_plans,
                    })}
                  </RhineBadge>
                </div>
                <RhineButton
                  size="compact"
                  disabled={Boolean(busyKey) || !report.esi_configured}
                  onClick={handleReconcilePlans}
                >
                  {t("esiReconcile.plans.btn")}
                </RhineButton>
              </div>
              <p className="text-[11px] text-[var(--text-secondary)]">{t("esiReconcile.plans.desc")}</p>
            </div>

            <div className="p-2.5 rounded-[var(--radius-panel)] border border-[var(--border)] bg-[var(--bg-surface)] space-y-1.5">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <div className="flex items-center gap-2">
                  <span className="font-medium">{t("esiReconcile.costs.title")}</span>
                  <RhineBadge tone={openingCount > 0 ? "green" : localCostCount > 0 ? "yellow" : "neutral"}>
                    {t("esiReconcile.costs.badge", {
                      local: localCostCount,
                      opening: openingCount,
                      planLots: report.ledger_costs.local_plan_lots_count,
                    })}
                  </RhineBadge>
                </div>
                <div className="flex items-center gap-1.5">
                  {openingCount > 0 && (
                    <RhineButton size="compact" disabled={Boolean(busyKey)} onClick={handleClearOpening}>
                      {t("esiReconcile.costs.clearBtn")}
                    </RhineButton>
                  )}
                  <RhineButton
                    size="compact"
                    variant={openingCount === 0 && localCostCount > 0 ? "primary" : "default"}
                    disabled={Boolean(busyKey) || localCostCount === 0}
                    onClick={handleImportOpening}
                  >
                    {t("esiReconcile.costs.importBtn")}
                  </RhineButton>
                </div>
              </div>
              <p className="text-[11px] text-[var(--text-secondary)]">{t("esiReconcile.costs.desc")}</p>
            </div>
          </>
        )}
      </div>
    </RhineDialog>
  );
};
