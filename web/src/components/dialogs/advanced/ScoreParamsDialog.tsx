/** 可制造清单评分参数弹窗。 */
import React, { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { TRADE_HUBS } from "../../../theme/tokens";
import { RhineButton, RhineInput, RhineSearchField, RhineSelect } from "../../ui/RhineControls";
import { RhineDialog } from "../../ui/RhineDialog";
export interface MfgScoreParams {
  hub: string;
  char_name: string;
  tax: number;
  bp_me: number;
  bp_te: number;
  price_type_mat: "sell" | "buy" | string;
  price_type_prod: "sell" | "buy" | string;
  system_id: number | null;
}

interface SystemHit {
  solar_system_id: number;
  name: string;
  security?: number;
}

const DEFAULT_MFG_SCORE_PARAMS: MfgScoreParams = {
  hub: "Jita",
  char_name: "",
  tax: 0,
  bp_me: 0,
  bp_te: 0,
  price_type_mat: "sell",
  price_type_prod: "sell",
  system_id: null,
};

export const ScoreParamsDialog: React.FC<{
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onSaved: (params?: MfgScoreParams) => void;
  initialParams?: Partial<MfgScoreParams>;
  title?: string;
}> = ({ open, onOpenChange, onSaved, initialParams, title }) => {
  const { t } = useTranslation();
  const [params, setParams] = useState<MfgScoreParams>(DEFAULT_MFG_SCORE_PARAMS);
  const [characters, setCharacters] = useState<string[]>([]);
  const [sysQuery, setSysQuery] = useState("");
  const [sysHits, setSysHits] = useState<SystemHit[]>([]);
  const [sysName, setSysName] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const sysSearchReqRef = useRef(0);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setError("");
    setSysQuery("");
    setSysHits([]);
    setSysName("");
    void Promise.all([
      apiGet<{ names?: string[] }>("/api/system/characters").catch(() => ({ names: [] })),
      apiGet<Record<string, unknown>>("/api/system/settings").catch(() => ({} as Record<string, unknown>)),
    ]).then(([charsRes, settings]) => {
      if (cancelled) return;
      const names = Array.isArray(charsRes.names) ? charsRes.names : [];
      setCharacters(names);
      const saved = (settings.mfg_score_params ?? {}) as Partial<MfgScoreParams>;
      const merged: MfgScoreParams = {
        ...DEFAULT_MFG_SCORE_PARAMS,
        ...saved,
        ...(initialParams ?? {}),
      };
      setParams(merged);
    });
    return () => {
      cancelled = true;
      sysSearchReqRef.current += 1;
    };
  }, [open, initialParams]);

  const sysLabel =
    params.system_id === null
      ? t("dialogs.advanced.scoreParams.systemDefault")
      : sysName
      ? `${sysName} (#${params.system_id})`
      : t("dialogs.advanced.scoreParams.systemId", { id: params.system_id });

  const handleSystemSearch = async (q: string) => {
    const reqId = ++sysSearchReqRef.current;
    const kw = q.trim();
    if (!kw) {
      setSysHits([]);
      return;
    }
    try {
      const res = await apiGet<SystemHit[]>(`/api/system/search/systems?q=${encodeURIComponent(kw)}&limit=20`);
      if (reqId !== sysSearchReqRef.current) return;
      setSysHits(Array.isArray(res) ? res : []);
    } catch {
      if (reqId === sysSearchReqRef.current) setSysHits([]);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    setError("");
    try {
      await apiSend("PATCH", "/api/system/settings", { mfg_score_params: params });
      onSaved(params);
      onOpenChange(false);
    } catch (err) {
      setError(t("dialogs.advanced.scoreParams.saveFailed", { error: String(err) }));
    } finally {
      setSaving(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={title ?? t("dialogs.advanced.scoreParams.title")}
      subtitle={t("dialogs.advanced.scoreParams.subtitle")}
      width={600}
      error={error}
      footer={
        <>
          <RhineButton
            onClick={() => {
              setParams(DEFAULT_MFG_SCORE_PARAMS);
              setSysName("");
            }}
          >
            {t("dialogs.advanced.scoreParams.restoreDefaults")}
          </RhineButton>
          <RhineButton onClick={() => onOpenChange(false)}>
            {t("dialogs.advanced.scoreParams.cancel")}
          </RhineButton>
          <RhineButton variant="primary" disabled={saving} onClick={() => void handleSave()}>
            {saving
              ? t("dialogs.advanced.scoreParams.saving")
              : t("dialogs.advanced.scoreParams.confirm")}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3" style={{ fontSize: "var(--fs-base)" }}>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <label className="flex flex-col gap-1 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            <span>{t("dialogs.advanced.scoreParams.hubLabel")}</span>
            <RhineSelect
              value={params.hub}
              onChange={(val) => setParams((p) => ({ ...p, hub: val }))}
              options={TRADE_HUBS.map((h) => ({ value: h.name, label: h.label }))}
              className="w-full"
            />
          </label>

          <label className="flex flex-col gap-1 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            <span>{t("dialogs.advanced.scoreParams.characterLabel")}</span>
            <RhineSelect
              value={params.char_name}
              onChange={(val) => setParams((p) => ({ ...p, char_name: val }))}
              options={[
                { value: "", label: t("dialogs.advanced.scoreParams.charDefault") },
                ...characters.map((c) => ({ value: c, label: c })),
              ]}
              className="w-full"
            />
          </label>
        </div>

        <div className="grid grid-cols-3 gap-3">
          <RhineInput
            label={t("dialogs.advanced.scoreParams.facilityTax")}
            type="number"
            step="0.1"
            min={0}
            max={100}
            value={params.tax}
            onChange={(e) => setParams((p) => ({ ...p, tax: Math.min(100, Math.max(0, Number(e.target.value) || 0)) }))}
            className="w-full"
          />
          <RhineInput
            label={t("dialogs.advanced.scoreParams.blueprintMe")}
            type="number"
            min={0}
            max={10}
            value={params.bp_me}
            onChange={(e) => setParams((p) => ({ ...p, bp_me: Math.min(10, Math.max(0, Number(e.target.value) || 0)) }))}
            className="w-full"
          />
          <RhineInput
            label={t("dialogs.advanced.scoreParams.blueprintTe")}
            type="number"
            min={0}
            max={20}
            value={params.bp_te}
            onChange={(e) => setParams((p) => ({ ...p, bp_te: Math.min(20, Math.max(0, Number(e.target.value) || 0)) }))}
            className="w-full"
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1 border-t border-[var(--border)]/60">
          <label className="flex flex-col gap-1 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            <span>{t("dialogs.advanced.scoreParams.materialPriceSource")}</span>
            <RhineSelect
              value={params.price_type_mat}
              onChange={(val) => setParams((p) => ({ ...p, price_type_mat: val }))}
              options={[
                { value: "sell", label: t("dialogs.advanced.scoreParams.priceSell") },
                { value: "buy", label: t("dialogs.advanced.scoreParams.priceBuy") },
              ]}
              className="w-full"
            />
          </label>
          <label className="flex flex-col gap-1 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            <span>{t("dialogs.advanced.scoreParams.productPriceSource")}</span>
            <RhineSelect
              value={params.price_type_prod}
              onChange={(val) => setParams((p) => ({ ...p, price_type_prod: val }))}
              options={[
                { value: "sell", label: t("dialogs.advanced.scoreParams.priceSell") },
                { value: "buy", label: t("dialogs.advanced.scoreParams.priceBuy") },
              ]}
              className="w-full"
            />
          </label>
        </div>

        <div className="space-y-1.5 pt-1 border-t border-[var(--border)]/60">
          <div className="flex items-center justify-between text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            <span>{t("dialogs.advanced.scoreParams.manufacturingSystem", { system: sysLabel })}</span>
            {params.system_id !== null && (
              <RhineButton
                size="compact"
                onClick={() => {
                  setParams((p) => ({ ...p, system_id: null }));
                  setSysName("");
                }}
              >
                {t("dialogs.advanced.scoreParams.clear")}
              </RhineButton>
            )}
          </div>
          <div className="relative">
            <RhineSearchField
              value={sysQuery}
              onChange={setSysQuery}
              onDebouncedChange={(q) => void handleSystemSearch(q)}
              placeholder={t("dialogs.advanced.scoreParams.systemSearchPlaceholder")}
              className="w-full"
            />
            {sysHits.length > 0 && (
              <div className="absolute left-0 right-0 top-full mt-1 z-30 max-h-40 overflow-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-xl">
                {sysHits.map((s) => (
                  <button
                    key={s.solar_system_id}
                    type="button"
                    onClick={() => {
                      setParams((p) => ({ ...p, system_id: s.solar_system_id }));
                      setSysName(s.name);
                      setSysQuery("");
                      setSysHits([]);
                    }}
                    className="w-full text-left px-2.5 py-1.5 hover:bg-[var(--bg-hover)] flex items-center justify-between cursor-pointer"
                  >
                    <span className="text-[var(--text-bright)]">{s.name}</span>
                    <span className="font-mono text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                      {typeof s.security === "number" ? s.security.toFixed(1) : ""} · #{s.solar_system_id}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </RhineDialog>
  );
};
