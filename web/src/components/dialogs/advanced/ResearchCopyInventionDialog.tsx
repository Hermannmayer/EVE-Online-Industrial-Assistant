/** 研究、拷贝与 T2 发明排产弹窗。 */
import React, { useEffect, useMemo, useRef, useState } from "react";
import { Trans, useTranslation } from "react-i18next";
import { apiGet, apiSend, fmtNum } from "../../../lib/api";
import { RhineButton, RhineInput, RhineSearchField } from "../../ui/RhineControls";
import { RhineDialog } from "../../ui/RhineDialog";
import type { SuggestItem } from "./shared";
import type { HangarSelectItem, ResearchPreviewResp } from "./researchTypes";
import { ResearchPreviewPanel } from "./ResearchPreviewPanel";
export const ResearchCopyInventionDialog: React.FC<{
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onCreated: () => void;
  onError: (msg: string) => void;
  initialMode?: "research_material" | "research_time" | "copying" | "invention";
  initialTypeId?: number | null;
  initialName?: string;
  initialRuns?: number;
  initialParallels?: number;
}> = ({
  open,
  onOpenChange,
  onCreated,
  onError,
  initialMode,
  initialTypeId,
  initialName,
  initialRuns,
  initialParallels,
}) => {
  const { t } = useTranslation();
  const [mode, setMode] = useState<"research_material" | "research_time" | "copying" | "invention">("invention");
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SuggestItem[]>([]);
  const [selected, setSelected] = useState<SuggestItem | null>(null);
  const [targetBpId, setTargetBpId] = useState<number | null>(null);
  const [runs, setRuns] = useState(10);
  const [parallels, setParallels] = useState(1);
  const [currentLevel, setCurrentLevel] = useState(0);
  const [targetLevel, setTargetLevel] = useState(10);
  const [decryptorTypeId, setDecryptorTypeId] = useState<number | null>(null);
  const [charNames, setCharNames] = useState<string[]>([]);
  const [hangars, setHangars] = useState<HangarSelectItem[]>([]);
  const [executor, setExecutor] = useState("");
  const [hangarId, setHangarId] = useState<number | "">("");
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [preview, setPreview] = useState<ResearchPreviewResp | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [autoPickedRec, setAutoPickedRec] = useState(false);
  const suggestReqRef = useRef(0);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    void apiGet<{ names?: string[] }>("/api/system/characters")
      .then((r) => {
        if (cancelled) return;
        const list = Array.isArray(r.names) ? r.names : [];
        setCharNames(list);
      })
      .catch(() => {
        if (!cancelled) setCharNames([]);
      });
    void apiGet<{ items?: HangarSelectItem[] }>("/api/inventory/hangars")
      .then((r) => {
        if (cancelled) return;
        const list = Array.isArray(r.items) ? r.items : [];
        setHangars(list);
      })
      .catch(() => {
        if (!cancelled) setHangars([]);
      });

    const nextMode = initialMode ?? "invention";
    setMode(nextMode);
    setTargetBpId(null);
    setAutoPickedRec(false);
    setPreview(null);
    setHits([]);
    setNote("");
    if (initialTypeId && initialTypeId > 0) {
      setSelected({ type_id: initialTypeId, name: initialName || `#${initialTypeId}` });
      setQuery(initialName || `#${initialTypeId}`);
      setRuns(Math.max(1, initialRuns ?? (nextMode === "invention" ? 10 : 1)));
      setParallels(Math.max(1, initialParallels ?? 1));
    } else {
      setSelected(null);
      setQuery("");
      setRuns(nextMode === "invention" ? 10 : 1);
      setParallels(1);
    }
    if (nextMode === "research_material") {
      setCurrentLevel(0);
      setTargetLevel(10);
    } else if (nextMode === "research_time") {
      setCurrentLevel(0);
      setTargetLevel(20);
    }
    return () => {
      cancelled = true;
      suggestReqRef.current += 1;
    };
  }, [open, initialMode, initialTypeId, initialName, initialRuns, initialParallels]);

  const activeTypeId = selected?.blueprint_type_id || selected?.type_id || 0;

  useEffect(() => {
    if (!open || !activeTypeId) {
      setPreview(null);
      return;
    }
    let cancelled = false;
    setPreviewLoading(true);
    const qs = new URLSearchParams({
      type_id: String(activeTypeId),
      activity: mode,
      runs: String(Math.max(1, runs)),
      parallels: String(mode === "research_material" || mode === "research_time" ? 1 : Math.max(1, parallels)),
      current_level: String(Math.max(0, currentLevel)),
      target_level: String(Math.max(1, targetLevel)),
    });
    if (executor.trim()) qs.set("char_name", executor.trim());
    if (hangarId !== "") qs.set("mat_hangar_id", String(hangarId));
    if (mode === "invention" && targetBpId) qs.set("target_bp_id", String(targetBpId));

    void apiGet<ResearchPreviewResp>(`/api/industry/research/preview?${qs.toString()}`)
      .then((res) => {
        if (cancelled) return;
        setPreview(res);
        if (res.ok && mode === "invention" && Array.isArray(res.decryptor_comparison) && res.decryptor_comparison.length > 0 && !autoPickedRec) {
          const rec = res.decryptor_comparison.find((d) => d.recommended);
          if (rec) {
            setDecryptorTypeId(rec.decryptor_type_id);
            setAutoPickedRec(true);
          }
        }
        if (res.ok && (mode === "research_material" || mode === "research_time") && res.owned_bpos && res.owned_bpos.length > 0) {
          const best = res.owned_bpos[0];
          const bpoCur = mode === "research_material" ? best.me_level : best.te_level;
          const cap = mode === "research_material" ? 10 : 20;
          if (currentLevel === 0 && bpoCur > 0 && bpoCur < cap) {
            setCurrentLevel(bpoCur);
          }
        }
      })
      .catch(() => {
        if (!cancelled) setPreview(null);
      })
      .finally(() => {
        if (!cancelled) setPreviewLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, activeTypeId, mode, executor, hangarId, runs, parallels, currentLevel, targetLevel, targetBpId, autoPickedRec]);

  const selectedDecRow = useMemo(() => {
    const list = preview?.decryptor_comparison ?? [];
    return list.find((d) => d.decryptor_type_id === decryptorTypeId) ?? list[0] ?? null;
  }, [preview, decryptorTypeId]);

  const selectedHangar = useMemo(
    () => hangars.find((h) => h.id === hangarId) ?? null,
    [hangars, hangarId]
  );

  const isResearchEff = mode === "research_material" || mode === "research_time";
  const maxEff = mode === "research_material" ? 10 : 20;

  const handleSubmit = async () => {
    if (!selected || !activeTypeId) {
      onError(t("dialogs.advanced.researchCopyInvention.selectTargetFirst"));
      return;
    }
    const finalBpId =
      preview?.ok && preview.selected_blueprint_type_id
        ? preview.selected_blueprint_type_id
        : activeTypeId;
    const finalName =
      preview?.ok && preview.selected_blueprint_name
        ? preview.selected_blueprint_name
        : selected.bp_zh_name || selected.zh_name || selected.name || selected.en_name || String(finalBpId);

    setSaving(true);
    try {
      const modeLabel =
        mode === "research_material"
          ? t("dialogs.advanced.researchCopyInvention.noteResearchMaterial", {
              from: currentLevel,
              to: targetLevel,
            })
          : mode === "research_time"
          ? t("dialogs.advanced.researchCopyInvention.noteResearchTime", {
              from: currentLevel,
              to: targetLevel,
            })
          : mode === "copying"
          ? t("dialogs.advanced.researchCopyInvention.noteCopying", { parallels, runs })
          : t("dialogs.advanced.researchCopyInvention.noteInvention", {
              decryptor:
                selectedDecRow?.decryptor_name ??
                t("dialogs.advanced.researchCopyInvention.noDecryptor"),
              rate: ((selectedDecRow?.success_rate ?? 0) * 100).toFixed(1),
            });
      const finalNote = note.trim() ? `${modeLabel} · ${note.trim()}` : modeLabel;

      await apiSend("POST", "/api/industry/plans", {
        product_type_id: finalBpId,
        blueprint_type_id: finalBpId,
        product_name: finalName,
        activity: mode,
        runs: isResearchEff ? Math.max(1, Math.min(maxEff, targetLevel)) : Math.max(1, Math.floor(runs)),
        parallels: isResearchEff ? 1 : Math.max(1, Math.floor(parallels)),
        me_level: mode === "research_material" ? currentLevel : 0,
        te_level: mode === "research_time" ? currentLevel : 0,
        decryptor_type_id: mode === "invention" ? decryptorTypeId : null,
        success_rate: null,
        research_target_level: isResearchEff ? Math.max(1, Math.min(maxEff, targetLevel)) : 0,
        char_name: executor.trim(),
        mat_hangar_id: hangarId !== "" ? Number(hangarId) : null,
        solar_system_id: preview?.solar_system_id ?? selectedHangar?.solar_system_id ?? null,
        facility: selectedHangar?.name || preview?.facility_name || "",
        notes: finalNote,
      });
      onCreated();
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
      title={t("dialogs.advanced.researchCopyInvention.title")}
      subtitle={t("dialogs.advanced.researchCopyInvention.subtitle")}
      width={860}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>
            {t("dialogs.advanced.researchCopyInvention.cancel")}
          </RhineButton>
          <RhineButton
            variant="primary"
            disabled={saving || !selected || (mode === "invention" && preview !== null && !preview.ok)}
            onClick={() => void handleSubmit()}
          >
            {saving
              ? t("dialogs.advanced.researchCopyInvention.submitting")
              : t("dialogs.advanced.researchCopyInvention.submit")}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        {/* 模式切换 */}
        <div className="flex items-center gap-1.5 flex-wrap">
          {(
            [
              ["invention", "dialogs.advanced.researchCopyInvention.modeInvention"],
              ["copying", "dialogs.advanced.researchCopyInvention.modeCopying"],
              ["research_material", "dialogs.advanced.researchCopyInvention.modeResearchMaterial"],
              ["research_time", "dialogs.advanced.researchCopyInvention.modeResearchTime"],
            ] as const
          ).map(([k, labelKey]) => (
            <RhineButton
              key={k}
              variant={mode === k ? "primary" : "default"}
              onClick={() => {
                setMode(k);
                setTargetBpId(null);
                setAutoPickedRec(false);
                if (k === "research_material") {
                  setCurrentLevel(0);
                  setTargetLevel(10);
                } else if (k === "research_time") {
                  setCurrentLevel(0);
                  setTargetLevel(20);
                } else if (k === "invention" && runs < 1) {
                  setRuns(10);
                }
              }}
            >
              {t(labelKey)}
            </RhineButton>
          ))}
        </div>

        {/* 物品检索 + 角色/机库 */}
        <div className="grid grid-cols-1 md:grid-cols-12 gap-2.5">
          <div className="md:col-span-6 relative">
            <div className="text-[11px] text-[var(--text-secondary)] mb-1">
              {mode === "invention"
                ? t("dialogs.advanced.researchCopyInvention.targetInvention")
                : t("dialogs.advanced.researchCopyInvention.targetBlueprint")}
            </div>
            <RhineSearchField
              value={query}
              onChange={setQuery}
              onDebouncedChange={async (q) => {
                const reqId = ++suggestReqRef.current;
                if (!q.trim()) {
                  setHits([]);
                  return;
                }
                try {
                  const res = await apiGet<SuggestItem[]>(
                    `/api/industry/blueprints/suggest?q=${encodeURIComponent(q.trim())}&limit=12`
                  );
                  if (reqId !== suggestReqRef.current) return;
                  setHits(Array.isArray(res) ? res : []);
                } catch {
                  if (reqId === suggestReqRef.current) setHits([]);
                }
              }}
              placeholder={t("dialogs.advanced.researchCopyInvention.searchPlaceholder")}
              className="w-full"
            />
            {hits.length > 0 && (
              <div className="absolute left-0 right-0 top-full mt-1 z-30 max-h-52 overflow-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-xl">
                {hits.map((it) => {
                  const displayName = it.zh_name || it.name || it.en_name || String(it.type_id);
                  const bpLabel = it.bp_zh_name || it.bp_en_name || "";
                  return (
                    <button
                      key={`${it.type_id}-${it.blueprint_type_id ?? 0}`}
                      type="button"
                      onClick={() => {
                        setSelected(it);
                        setTargetBpId(null);
                        setAutoPickedRec(false);
                        setQuery(displayName);
                        setHits([]);
                      }}
                      className="w-full text-left px-2.5 py-1.5 hover:bg-[var(--bg-hover)] flex items-center justify-between gap-2 text-[12px] cursor-pointer"
                    >
                      <span className="text-[var(--text-bright)] truncate">
                        {displayName}
                        {bpLabel && <span className="ml-1.5 text-[10px] text-[var(--text-secondary)]">({bpLabel})</span>}
                      </span>
                      <span className="text-[11px] font-mono text-[var(--text-secondary)] shrink-0">#{it.blueprint_type_id ?? it.type_id}</span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          <label className="md:col-span-3 flex flex-col gap-1">
            <span className="text-[11px] text-[var(--text-secondary)]">
              {t("dialogs.advanced.researchCopyInvention.executorLabel")}
            </span>
            <select
              value={executor}
              onChange={(e) => setExecutor(e.target.value)}
              className="h-8 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[12px] text-[var(--text-primary)]"
            >
              <option value="">{t("dialogs.advanced.researchCopyInvention.executorDefault")}</option>
              {charNames.map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>

          <label className="md:col-span-3 flex flex-col gap-1">
            <span className="text-[11px] text-[var(--text-secondary)]">
              {t("dialogs.advanced.researchCopyInvention.hangarLabel")}
            </span>
            <select
              value={hangarId}
              onChange={(e) => setHangarId(e.target.value ? Number(e.target.value) : "")}
              className="h-8 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[12px] text-[var(--text-primary)]"
            >
              <option value="">{t("dialogs.advanced.researchCopyInvention.hangarDefault")}</option>
              {hangars.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.name || t("dialogs.advanced.researchCopyInvention.hangarFallback", { id: h.id })}{" "}
                  {h.solar_system_name ? `(${h.solar_system_name})` : ""}
                </option>
              ))}
            </select>
          </label>
        </div>

        {/* 发明多产物选择 */}
        {mode === "invention" && preview?.ok && (preview.outcomes?.length ?? 0) > 1 && (
          <div className="flex items-center gap-2 flex-wrap px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
            <span className="text-[11px] text-[var(--text-secondary)]">
              {t("dialogs.advanced.researchCopyInvention.sourceT1", {
                name: preview.t1_blueprint_name,
              })}
            </span>
            <select
              value={preview.selected_blueprint_type_id ?? ""}
              onChange={(e) => {
                setTargetBpId(Number(e.target.value));
                setAutoPickedRec(false);
              }}
              className="h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[12px] text-[var(--text-primary)]"
            >
              {(preview.outcomes ?? []).map((o) => (
                <option key={o.blueprint_type_id} value={o.blueprint_type_id}>
                  {t("dialogs.advanced.researchCopyInvention.outcomeOption", {
                    name: o.name,
                    probability: (o.base_probability * 100).toFixed(1),
                  })}
                </option>
              ))}
            </select>
          </div>
        )}

        {/* 模式专属参数 */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 items-end">
          {mode === "invention" && (
            <>
              <RhineInput
                label={t("dialogs.advanced.researchCopyInvention.runsLabel")}
                type="number"
                min={1}
                value={runs}
                onChange={(e) => setRuns(Math.max(1, Number(e.target.value) || 1))}
              />
              <RhineInput
                label={t("dialogs.advanced.researchCopyInvention.parallelsLabel")}
                type="number"
                min={1}
                max={50}
                value={parallels}
                onChange={(e) => setParallels(Math.min(50, Math.max(1, Number(e.target.value) || 1)))}
              />
              <div className="col-span-2 px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px] text-[var(--text-secondary)]">
                <Trans
                  i18nKey="dialogs.advanced.researchCopyInvention.totalAttempts"
                  values={{ count: runs * parallels }}
                  components={{ bold: <b className="text-[var(--text-bright)]" /> }}
                />
                {preview?.ok && (
                  <Trans
                    i18nKey="dialogs.advanced.researchCopyInvention.t1BpcRemaining"
                    values={{ count: fmtNum(preview.owned_t1_bpc_runs ?? 0) }}
                    components={{
                      bold: (
                        <b
                          className={
                            (preview.owned_t1_bpc_runs ?? 0) >= runs * parallels
                              ? "text-[var(--accent-green)]"
                              : "text-[var(--accent-yellow)]"
                          }
                        />
                      ),
                    }}
                  />
                )}
              </div>
            </>
          )}
          {mode === "copying" && (
            <>
              <RhineInput
                label={t("dialogs.advanced.researchCopyInvention.copiesLabel")}
                type="number"
                min={1}
                max={50}
                value={parallels}
                onChange={(e) => setParallels(Math.min(50, Math.max(1, Number(e.target.value) || 1)))}
              />
              <div className="flex items-end gap-1.5">
                <RhineInput
                  label={t("dialogs.advanced.researchCopyInvention.runsPerCopyLabel")}
                  type="number"
                  min={1}
                  max={preview?.max_production_limit || 10000}
                  value={runs}
                  onChange={(e) => setRuns(Math.max(1, Number(e.target.value) || 1))}
                  className="flex-1"
                />
                {preview?.max_production_limit ? (
                  <RhineButton
                    size="compact"
                    className="h-8"
                    onClick={() => setRuns(preview.max_production_limit!)}
                    title={t("dialogs.advanced.researchCopyInvention.fillMaxRunsTitle")}
                  >
                    {t("dialogs.advanced.researchCopyInvention.maxRunsButton", {
                      count: preview.max_production_limit,
                    })}
                  </RhineButton>
                ) : null}
              </div>
              <div className="col-span-2 px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px] text-[var(--text-secondary)]">
                <Trans
                  i18nKey="dialogs.advanced.researchCopyInvention.totalLicensedRuns"
                  values={{ count: fmtNum(runs * parallels) }}
                  components={{ bold: <b className="text-[var(--text-bright)]" /> }}
                />
                {preview?.owned_bpos?.length ? (
                  <Trans
                    i18nKey="dialogs.advanced.researchCopyInvention.ownedBposInline"
                    values={{ count: preview.owned_bpos.length }}
                    components={{ bold: <b className="text-[var(--accent-green)]" /> }}
                  />
                ) : (
                  <span className="text-[var(--accent-yellow)]">
                    {t("dialogs.advanced.researchCopyInvention.noOwnedBposInline")}
                  </span>
                )}
              </div>
            </>
          )}
          {isResearchEff && (
            <>
              <RhineInput
                label={t("dialogs.advanced.researchCopyInvention.currentLevelLabel", {
                  type: mode === "research_material" ? "ME" : "TE",
                })}
                type="number"
                min={0}
                max={maxEff - 1}
                value={currentLevel}
                onChange={(e) => setCurrentLevel(Math.min(maxEff - 1, Math.max(0, Number(e.target.value) || 0)))}
              />
              <RhineInput
                label={t("dialogs.advanced.researchCopyInvention.targetLevelLabel", {
                  max: maxEff,
                })}
                type="number"
                min={1}
                max={maxEff}
                value={targetLevel}
                onChange={(e) => setTargetLevel(Math.min(maxEff, Math.max(1, Number(e.target.value) || maxEff)))}
              />
              <div className="col-span-2 px-2.5 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px] text-[var(--text-secondary)]">
                {t("dialogs.advanced.researchCopyInvention.researchSerialNote")}
                {preview?.owned_bpos?.length ? (
                  <>
                    {t("dialogs.advanced.researchCopyInvention.bestBpoPrefix")}
                    <b className="text-[var(--accent-green)]">
                      ME{preview.owned_bpos[0].me_level}/TE{preview.owned_bpos[0].te_level}
                    </b>
                  </>
                ) : null}
              </div>
            </>
          )}
        </div>

        <ResearchPreviewPanel
          mode={mode} preview={preview} previewLoading={previewLoading}
          selectedDecRow={selectedDecRow} decryptorTypeId={decryptorTypeId}
          onSelectDecryptor={setDecryptorTypeId}
        />

        <RhineInput
          label={t("dialogs.advanced.researchCopyInvention.noteLabel")}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder={t("dialogs.advanced.researchCopyInvention.notePlaceholder")}
        />
      </div>
    </RhineDialog>
  );
};
