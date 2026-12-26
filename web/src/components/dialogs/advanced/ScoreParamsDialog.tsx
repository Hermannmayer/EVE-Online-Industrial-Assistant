/** 可制造清单评分参数弹窗。 */
import React, { useEffect, useState } from "react";
import { apiGet, apiSend } from "../../../lib/api";
import { TRADE_HUBS } from "../../../theme/tokens";
import { RhineButton, RhineInput, RhineSearchField } from "../../ui/RhineControls";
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
}> = ({ open, onOpenChange, onSaved, initialParams, title = "评分参数设置" }) => {
  const [params, setParams] = useState<MfgScoreParams>(DEFAULT_MFG_SCORE_PARAMS);
  const [characters, setCharacters] = useState<string[]>([]);
  const [sysQuery, setSysQuery] = useState("");
  const [sysHits, setSysHits] = useState<SystemHit[]>([]);
  const [sysLabel, setSysLabel] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) return;
    setError("");
    setSysQuery("");
    setSysHits([]);
    void Promise.all([
      apiGet<{ names?: string[] }>("/api/system/characters").catch(() => ({ names: [] })),
      apiGet<Record<string, unknown>>("/api/system/settings").catch(() => ({} as Record<string, unknown>)),
    ]).then(([charsRes, settings]) => {
      const names = Array.isArray(charsRes.names) ? charsRes.names : [];
      setCharacters(names);
      const saved = (settings.mfg_score_params ?? {}) as Partial<MfgScoreParams>;
      const merged: MfgScoreParams = {
        ...DEFAULT_MFG_SCORE_PARAMS,
        ...saved,
        ...(initialParams ?? {}),
      };
      setParams(merged);
      setSysLabel(merged.system_id ? `星系 ID #${merged.system_id}` : "默认（按机库星系）");
    });
  }, [open, initialParams]);

  const handleSystemSearch = async (q: string) => {
    const kw = q.trim();
    if (!kw) {
      setSysHits([]);
      return;
    }
    try {
      const res = await apiGet<SystemHit[]>(`/api/system/search/systems?q=${encodeURIComponent(kw)}&limit=20`);
      setSysHits(Array.isArray(res) ? res : []);
    } catch {
      setSysHits([]);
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
      setError(`保存评分参数失败：${String(err)}`);
    } finally {
      setSaving(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      subtitle="配置枢纽、人物、税率、蓝图 ME/TE、价格源与制造星系"
      width={600}
      error={error}
      footer={
        <>
          <RhineButton
            onClick={() => {
              setParams(DEFAULT_MFG_SCORE_PARAMS);
              setSysLabel("默认（按机库星系）");
            }}
          >
            恢复默认
          </RhineButton>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={saving} onClick={() => void handleSave()}>
            {saving ? "保存中..." : "确定"}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3" style={{ fontSize: "var(--fs-base)" }}>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <label className="flex flex-col gap-1 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            <span>贸易中心（枢纽）</span>
            <select
              value={params.hub}
              onChange={(e) => setParams((p) => ({ ...p, hub: e.target.value }))}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1.5 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
              style={{ fontSize: "var(--fs-base)" }}
            >
              {TRADE_HUBS.map((h) => (
                <option key={h.name} value={h.name}>{h.label}</option>
              ))}
            </select>
          </label>

          <label className="flex flex-col gap-1 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            <span>人物配置</span>
            <select
              value={params.char_name}
              onChange={(e) => setParams((p) => ({ ...p, char_name: e.target.value }))}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1.5 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
              style={{ fontSize: "var(--fs-base)" }}
            >
              <option value="">（默认/无技能加成）</option>
              {characters.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </label>
        </div>

        <div className="grid grid-cols-3 gap-3">
          <RhineInput
            label="设施税(%)"
            type="number"
            step="0.1"
            min={0}
            max={100}
            value={params.tax}
            onChange={(e) => setParams((p) => ({ ...p, tax: Math.min(100, Math.max(0, Number(e.target.value) || 0)) }))}
            className="w-full"
          />
          <RhineInput
            label="蓝图 ME"
            type="number"
            min={0}
            max={10}
            value={params.bp_me}
            onChange={(e) => setParams((p) => ({ ...p, bp_me: Math.min(10, Math.max(0, Number(e.target.value) || 0)) }))}
            className="w-full"
          />
          <RhineInput
            label="蓝图 TE"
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
            <span>材料价格源</span>
            <select
              value={params.price_type_mat}
              onChange={(e) => setParams((p) => ({ ...p, price_type_mat: e.target.value }))}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1.5 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
              style={{ fontSize: "var(--fs-base)" }}
            >
              <option value="sell">最低卖价 (sell)</option>
              <option value="buy">最高买价 (buy)</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            <span>成品价格源</span>
            <select
              value={params.price_type_prod}
              onChange={(e) => setParams((p) => ({ ...p, price_type_prod: e.target.value }))}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1.5 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
              style={{ fontSize: "var(--fs-base)" }}
            >
              <option value="sell">最低卖价 (sell)</option>
              <option value="buy">最高买价 (buy)</option>
            </select>
          </label>
        </div>

        <div className="space-y-1.5 pt-1 border-t border-[var(--border)]/60">
          <div className="flex items-center justify-between text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            <span>制造星系：{sysLabel}</span>
            {params.system_id !== null && (
              <RhineButton
                size="compact"
                onClick={() => {
                  setParams((p) => ({ ...p, system_id: null }));
                  setSysLabel("默认（按机库星系）");
                }}
              >
                清除
              </RhineButton>
            )}
          </div>
          <div className="relative">
            <RhineSearchField
              value={sysQuery}
              onChange={setSysQuery}
              onDebouncedChange={(q) => void handleSystemSearch(q)}
              placeholder="搜索星系名称覆盖制造系统成本指数..."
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
                      setSysLabel(`${s.name} (#${s.solar_system_id})`);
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
