/** 按库存一键填充可开工流程弹窗。 */

import React, { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend, fmtNum } from "../../../lib/api";
import { RhineButton, RhineInput } from "../../ui/RhineControls";
import { RhineDialog } from "../../ui/RhineDialog";
import { getHangarDisplayLabel } from "../StorageDialogs";
import type { HangarRow } from "./types";

/* ============================================================================
 * 3. 按库存一键填充可开工流程弹窗 (StartableFillDialog)
 * ========================================================================== */
export interface StartableCandidate {
  product_type_id?: number;
  type_id?: number;
  blueprint_type_id?: number;
  product_name?: string;
  name?: string;
  max_runs?: number;
  runs?: number;
  parallels?: number;
  me?: number;
  me_level?: number;
  te?: number;
  te_level?: number;
  missing_count?: number;
  material_count?: number;
}

export const StartableFillDialog: React.FC<{
  open: boolean;
  candidates: StartableCandidate[];
  hangarId?: number | null;
  depositHangarId?: number | null;
  charName?: string;
  onOpenChange: (o: boolean) => void;
  onCreated: (count: number) => void;
  onError: (msg: string) => void;
}> = ({
  open,
  candidates,
  hangarId: propHangarId,
  depositHangarId: propDepositHangarId,
  charName: propCharName,
  onOpenChange,
  onCreated,
  onError,
}) => {
  const { t } = useTranslation();
  const [loadedCandidates, setLoadedCandidates] = useState<StartableCandidate[]>([]);
  const [loading, setLoading] = useState(false);
  const [hangars, setHangars] = useState<HangarRow[]>([]);
  const [hangarId, setHangarId] = useState<number | "">("");
  const [depositHangarId, setDepositHangarId] = useState<number | "">("");
  const [charName, setCharName] = useState("");
  const [selected, setSelected] = useState<Record<number, boolean>>({});
  const [runsMap, setRunsMap] = useState<Record<number, number>>({});
  const [saving, setSaving] = useState(false);

  const effectiveCandidates = candidates.length > 0 ? candidates : loadedCandidates;

  const initSelection = (list: StartableCandidate[]) => {
    const sel: Record<number, boolean> = {};
    const rm: Record<number, number> = {};
    list.forEach((c, idx) => {
      const r = Number(c.max_runs ?? c.runs ?? 0);
      sel[idx] = r > 0 && Number(c.missing_count ?? 0) === 0;
      rm[idx] = Math.max(1, r || 1);
    });
    setSelected(sel);
    setRunsMap(rm);
  };

  const onErrorRef = useRef(onError);
  onErrorRef.current = onError;
  const candidatesRef = useRef(candidates);
  candidatesRef.current = candidates;
  const candidatesKey = candidates.map((c) => `${c.product_type_id ?? c.type_id ?? ""}:${c.max_runs ?? c.runs ?? ""}`).join(",");
  const startableReqRef = useRef(0);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setHangarId(propHangarId ?? "");
    setDepositHangarId(propDepositHangarId ?? "");
    setCharName(propCharName ?? "");
    void apiGet<{ items?: HangarRow[] }>("/api/inventory/hangars")
      .then((r) => {
        if (!cancelled) setHangars(Array.isArray(r.items) ? r.items : []);
      })
      .catch(() => {
        if (!cancelled) setHangars([]);
      });

    const currentCandidates = candidatesRef.current;
    if (currentCandidates.length > 0) {
      startableReqRef.current += 1;
      initSelection(currentCandidates);
    } else {
      const reqId = ++startableReqRef.current;
      setLoading(true);
      const q = propHangarId ? `?hangar_id=${propHangarId}` : "";
      void apiGet<{ hangar_id?: number | null; items?: StartableCandidate[] }>(`/api/industry/startable${q}`)
        .then((res) => {
          if (cancelled || reqId !== startableReqRef.current) return;
          const list = Array.isArray(res.items) ? res.items : [];
          setLoadedCandidates(list);
          if (res.hangar_id && !propHangarId) setHangarId(res.hangar_id);
          initSelection(list);
        })
        .catch((err) => {
          if (!cancelled && reqId === startableReqRef.current) onErrorRef.current(String(err));
        })
        .finally(() => {
          if (!cancelled && reqId === startableReqRef.current) setLoading(false);
        });
    }
    return () => {
      cancelled = true;
      startableReqRef.current += 1;
    };
  }, [open, candidatesKey, propHangarId, propDepositHangarId, propCharName]);

  const reloadByHangar = async (nextHid: number | "") => {
    setHangarId(nextHid);
    if (candidates.length > 0) return;
    const reqId = ++startableReqRef.current;
    setLoading(true);
    try {
      const q = nextHid !== "" ? `?hangar_id=${nextHid}` : "";
      const res = await apiGet<{ items?: StartableCandidate[] }>(`/api/industry/startable${q}`);
      if (reqId !== startableReqRef.current) return;
      const list = Array.isArray(res.items) ? res.items : [];
      setLoadedCandidates(list);
      initSelection(list);
    } catch (err) {
      if (reqId !== startableReqRef.current) return;
      onError(String(err));
    } finally {
      if (reqId === startableReqRef.current) setLoading(false);
    }
  };

  const checkedList = effectiveCandidates
    .map((c, idx) => ({ c, idx }))
    .filter(({ idx }) => selected[idx]);

  const handleBatchCreate = async () => {
    if (checkedList.length === 0) return;
    setSaving(true);
    try {
      const items = checkedList
        .map(({ c, idx }) => {
          const tid = Number(c.product_type_id ?? c.type_id ?? 0);
          if (!tid) return null;
          return {
            product_type_id: tid,
            name: c.product_name || c.name || String(tid),
            blueprint_type_id: c.blueprint_type_id,
            me_level: Number(c.me_level ?? c.me ?? 0),
            te_level: Number(c.te_level ?? c.te ?? 0),
            runs: Math.max(1, runsMap[idx] ?? 1),
            parallels: Math.max(1, Number(c.parallels ?? 1)),
          };
        })
        .filter((x): x is NonNullable<typeof x> => x !== null);

      const res = await apiSend<{ ok?: boolean; created?: number; failed?: string[] }>(
        "POST",
        "/api/industry/startable/fill",
        {
          items,
          hangar_id: hangarId !== "" ? Number(hangarId) : undefined,
          deposit_hangar_id: depositHangarId !== "" ? Number(depositHangarId) : undefined,
          char_name: charName.trim(),
        }
      );
      if (Array.isArray(res.failed) && res.failed.length > 0) {
        onError(
          t("dialogs.extended.startableFill.partialFailed", {
            failed: res.failed.join(t("dialogs.extended.startableFill.nameSeparator")),
          })
        );
      }
      onCreated(Number(res.created ?? items.length));
      onOpenChange(false);
    } catch (err) {
      onError(String(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("dialogs.extended.startableFill.title")}
      subtitle={t("dialogs.extended.startableFill.subtitle", {
        count: effectiveCandidates.length,
      })}
      width={720}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>
            {t("dialogs.extended.startableFill.cancel")}
          </RhineButton>
          <RhineButton variant="primary" disabled={saving || checkedList.length === 0} onClick={() => void handleBatchCreate()}>
            {saving
              ? t("dialogs.extended.startableFill.saving")
              : t("dialogs.extended.startableFill.createRows", { count: checkedList.length })}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
          <label className="flex items-center gap-1.5">
            <span className="text-[var(--text-secondary)] shrink-0">
              {t("dialogs.extended.startableFill.materialHangar")}
            </span>
            <select
              value={hangarId}
              onChange={(e) => void reloadByHangar(e.target.value ? Number(e.target.value) : "")}
              className="flex-1 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
            >
              <option value="">{t("dialogs.extended.startableFill.defaultMaterialHangar")}</option>
              {hangars.map((h) => (
                <option key={h.id} value={h.id}>
                  {getHangarDisplayLabel(h)}
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-1.5">
            <span className="text-[var(--text-secondary)] shrink-0">
              {t("dialogs.extended.startableFill.depositHangar")}
            </span>
            <select
              value={depositHangarId}
              onChange={(e) => setDepositHangarId(e.target.value ? Number(e.target.value) : "")}
              className="flex-1 h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
            >
              <option value="">{t("dialogs.extended.startableFill.defaultDepositHangar")}</option>
              {hangars.map((h) => (
                <option key={h.id} value={h.id}>
                  {getHangarDisplayLabel(h)}
                </option>
              ))}
            </select>
          </label>
          <RhineInput
            label={t("dialogs.extended.startableFill.character")}
            placeholder={t("dialogs.extended.startableFill.optional")}
            value={charName}
            onChange={(e) => setCharName(e.target.value)}
            className="w-full"
          />
        </div>

        {loading ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">
            {t("dialogs.extended.startableFill.loading")}
          </div>
        ) : effectiveCandidates.length === 0 ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">
            {t("dialogs.extended.startableFill.empty")}
          </div>
        ) : (
          <div className="max-h-[52vh] overflow-auto border border-[var(--border)] rounded-[2px]">
            <table className="w-full text-left border-collapse text-[12px]">
              <thead className="sticky top-0 bg-[var(--bg-surface)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  <th className="px-2 py-1.5 w-8">
                    {t("dialogs.extended.startableFill.columnSelect")}
                  </th>
                  <th className="px-2 py-1.5">
                    {t("dialogs.extended.startableFill.columnProduct")}
                  </th>
                  <th className="px-2 py-1.5 text-right">
                    {t("dialogs.extended.startableFill.columnMaxRuns")}
                  </th>
                  <th className="px-2 py-1.5 text-right">ME</th>
                  <th className="px-2 py-1.5 text-right w-28">
                    {t("dialogs.extended.startableFill.columnRuns")}
                  </th>
                </tr>
              </thead>
              <tbody>
                {effectiveCandidates.map((c, idx) => (
                  <tr key={idx} className="border-b border-[var(--border)]/40 hover:bg-[var(--row-hover-bg)]">
                    <td className="px-2 py-1.5">
                      <input
                        type="checkbox"
                        checked={!!selected[idx]}
                        onChange={(e) => setSelected((p) => ({ ...p, [idx]: e.target.checked }))}
                        className="accent-[var(--primary)]"
                      />
                    </td>
                    <td className="px-2 py-1.5 text-[var(--text-bright)]">{c.product_name || c.name}</td>
                    <td className="px-2 py-1.5 text-right font-mono text-[var(--accent-green)]">
                      {fmtNum(c.max_runs ?? c.runs ?? 0)}
                    </td>
                    <td className="px-2 py-1.5 text-right font-mono text-[var(--text-secondary)]">
                      {c.me_level ?? c.me ?? 0}
                    </td>
                    <td className="px-2 py-1.5 text-right">
                      <input
                        type="number"
                        min={1}
                        value={runsMap[idx] ?? 1}
                        onChange={(e) => setRunsMap((p) => ({ ...p, [idx]: Math.max(1, Number(e.target.value) || 1) }))}
                        className="w-20 h-6 px-1.5 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] font-mono"
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </RhineDialog>
  );
};
