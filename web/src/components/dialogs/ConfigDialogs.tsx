/**
 * 人物设置与机库设置弹窗（由侧栏底部快捷入口打开）。
 * 人物设置提供可编辑表单（新建/删除角色、产线槽位、税率与技能）+ 可选 JSON 高级视图。
 */

import React, { useEffect, useState } from "react";
import { RhineDialog } from "../ui/RhineDialog";
import { RhineButton, RhineInput, RhineSearchField } from "../ui/RhineControls";
import { useShellStore } from "../../stores/useShellStore";
import { apiGet, apiSend } from "../../lib/api";

export const CharSettingsDialog: React.FC = () => {
  const open = useShellStore((s) => s.activeDialog === "char-settings");
  const closeDialog = useShellStore((s) => s.closeDialog);
  const pushToast = useShellStore((s) => s.pushToast);

  const [names, setNames] = useState<string[]>([]);
  const [rootData, setRootData] = useState<Record<string, unknown>>({ characters: {} });
  const [selected, setSelected] = useState<string>("");
  const [newCharName, setNewCharName] = useState("");
  const [showRawJson, setShowRawJson] = useState(false);

  const charMap = (
    rootData.characters && typeof rootData.characters === "object"
      ? (rootData.characters as Record<string, Record<string, unknown>>)
      : {}
  );

  useEffect(() => {
    if (!open) return;
    void apiGet<{ names: string[]; data: Record<string, unknown> }>("/api/system/characters").then((res) => {
      const raw = res.data && typeof res.data === "object" ? res.data : {};
      const wrapped =
        raw.characters && typeof raw.characters === "object"
          ? raw
          : { characters: raw };
      const cmap = wrapped.characters as Record<string, Record<string, unknown>>;
      const list = res.names?.length ? res.names : Object.keys(cmap);
      setRootData(wrapped);
      setNames(list);
      if (list[0]) setSelected(list[0]);
    });
  }, [open]);

  const currentChar = selected ? charMap[selected] || null : null;

  const updateField = (field: string, value: unknown) => {
    if (!selected) return;
    setRootData((prev) => {
      const prevChars =
        prev.characters && typeof prev.characters === "object"
          ? (prev.characters as Record<string, Record<string, unknown>>)
          : {};
      const cur = prevChars[selected] || {};
      const skillKeys = new Set(["accounting", "broker_relations", "reprocessing"]);
      if (skillKeys.has(field)) {
        const curSkills =
          cur.skills && typeof cur.skills === "object" ? (cur.skills as Record<string, unknown>) : {};
        return {
          ...prev,
          characters: {
            ...prevChars,
            [selected]: { ...cur, [field]: value, skills: { ...curSkills, [field]: value } },
          },
        };
      }
      return {
        ...prev,
        characters: { ...prevChars, [selected]: { ...cur, [field]: value } },
      };
    });
  };

  const addCharacter = () => {
    const trimmed = newCharName.trim();
    if (!trimmed || charMap[trimmed]) return;
    setRootData((prev) => {
      const prevChars =
        prev.characters && typeof prev.characters === "object"
          ? (prev.characters as Record<string, Record<string, unknown>>)
          : {};
      return {
        ...prev,
        characters: {
          ...prevChars,
          [trimmed]: {
            mfg_slots: 10,
            react_slots: 10,
            research_slots: 10,
            skills: { accounting: 5, broker_relations: 5, reprocessing: 5 },
          },
        },
      };
    });
    setNames((prev) => [...prev, trimmed]);
    setSelected(trimmed);
    setNewCharName("");
  };

  const deleteCharacter = (name: string) => {
    if (!name) return;
    setRootData((prev) => {
      const prevChars =
        prev.characters && typeof prev.characters === "object"
          ? { ...(prev.characters as Record<string, Record<string, unknown>>) }
          : {};
      delete prevChars[name];
      return { ...prev, characters: prevChars };
    });
    setNames((prev) => {
      const next = prev.filter((n) => n !== name);
      if (selected === name) setSelected(next[0] || "");
      return next;
    });
  };

  const saveAll = async () => {
    await apiSend("PUT", "/api/system/characters", { data: rootData });
    pushToast("人物设置", "角色配置已保存并广播刷新", "success");
    closeDialog();
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={(v) => !v && closeDialog()}
      title="人物设置"
      subtitle="CHARACTER CONFIGURATION"
      width={760}
      height={540}
      footer={
        <>
          <RhineButton onClick={closeDialog}>取消</RhineButton>
          <RhineButton variant="primary" onClick={() => void saveAll()}>保存配置</RhineButton>
        </>
      }
    >
      <div className="flex h-full gap-4">
        <div className="w-48 shrink-0 border-r border-[var(--border)] pr-3 flex flex-col gap-1.5">
          <div className="flex gap-1">
            <input
              value={newCharName}
              onChange={(e) => setNewCharName(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && addCharacter()}
              placeholder="新角色名..."
              className="flex-1 min-w-0 px-2 py-1 text-[11px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] outline-none focus:border-[var(--primary)]"
            />
            <RhineButton size="compact" variant="primary" onClick={addCharacter}>
              +
            </RhineButton>
          </div>
          <div className="flex-1 overflow-auto space-y-1">
            {names.length === 0 ? (
              <div className="text-[12px] text-[var(--text-secondary)]">暂无角色</div>
            ) : (
              names.map((n) => (
                <div key={n} className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => setSelected(n)}
                    className={`flex-1 truncate text-left px-2 py-1.5 text-[12px] rounded-[2px] border cursor-pointer ${
                      selected === n
                        ? "bg-[var(--row-selected-bg)] border-[var(--primary)]/50 text-[var(--text-bright)]"
                        : "border-transparent hover:bg-[var(--bg-hover)]"
                    }`}
                  >
                    {n}
                  </button>
                  <button
                    type="button"
                    title="删除角色"
                    onClick={() => deleteCharacter(n)}
                    className="px-1.5 py-1 text-[11px] text-[var(--text-secondary)] hover:text-[var(--accent-red)] cursor-pointer"
                  >
                    ×
                  </button>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="flex-1 overflow-auto text-[12px] space-y-3">
          {currentChar ? (
            <>
              <div className="flex items-center justify-between">
                <div className="text-[13px] font-semibold text-[var(--text-bright)]">{selected}</div>
                <RhineButton size="compact" onClick={() => setShowRawJson((v) => !v)}>
                  {showRawJson ? "返回表单视图" : "高级 JSON"}
                </RhineButton>
              </div>
              {showRawJson ? (
                <pre className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px] overflow-auto max-h-[340px] selectable">
                  {JSON.stringify(currentChar, null, 2)}
                </pre>
              ) : (
                <div className="space-y-3">
                  <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2">
                    <div className="font-semibold text-[var(--text-bright)]">产线槽位上限</div>
                    <div className="grid grid-cols-3 gap-2">
                      <RhineInput
                        label="制造槽位"
                        type="number"
                        min={0}
                        max={20}
                        value={Number(currentChar.mfg_slots ?? 10)}
                        onChange={(e) => updateField("mfg_slots", Number(e.target.value))}
                      />
                      <RhineInput
                        label="反应槽位"
                        type="number"
                        min={0}
                        max={20}
                        value={Number(currentChar.react_slots ?? 10)}
                        onChange={(e) => updateField("react_slots", Number(e.target.value))}
                      />
                      <RhineInput
                        label="科研槽位"
                        type="number"
                        min={0}
                        max={20}
                        value={Number(currentChar.research_slots ?? 10)}
                        onChange={(e) => updateField("research_slots", Number(e.target.value))}
                      />
                    </div>
                  </div>
                  <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2">
                    <div className="font-semibold text-[var(--text-bright)]">商业与工业核心技能 (Lv 0~5)</div>
                    <div className="grid grid-cols-3 gap-2">
                      <RhineInput
                        label="会计学 (Accounting)"
                        type="number"
                        min={0}
                        max={5}
                        value={Number((currentChar.skills as Record<string, unknown> | undefined)?.accounting ?? currentChar.accounting ?? 5)}
                        onChange={(e) => updateField("accounting", Number(e.target.value))}
                      />
                      <RhineInput
                        label="中介关系 (Broker)"
                        type="number"
                        min={0}
                        max={5}
                        value={Number((currentChar.skills as Record<string, unknown> | undefined)?.broker_relations ?? currentChar.broker_relations ?? 5)}
                        onChange={(e) => updateField("broker_relations", Number(e.target.value))}
                      />
                      <RhineInput
                        label="精炼效率 (Reproc)"
                        type="number"
                        min={0}
                        max={5}
                        value={Number((currentChar.skills as Record<string, unknown> | undefined)?.reprocessing ?? currentChar.reprocessing ?? 5)}
                        onChange={(e) => updateField("reprocessing", Number(e.target.value))}
                      />
                    </div>
                  </div>
                </div>
              )}
            </>
          ) : (
            <div className="text-[var(--text-secondary)]">请选择或新建一个角色进行配置</div>
          )}
        </div>
      </div>
    </RhineDialog>
  );
};

interface HangarRow {
  id: number;
  name: string;
  system_id?: number | null;
  facility_tax?: number;
}

export const HangarSettingsDialog: React.FC = () => {
  const open = useShellStore((s) => s.activeDialog === "hangar-settings");
  const closeDialog = useShellStore((s) => s.closeDialog);
  const pushToast = useShellStore((s) => s.pushToast);

  const [hangars, setHangars] = useState<HangarRow[]>([]);
  const [newName, setNewName] = useState("");
  const [newTax, setNewTax] = useState(0.01);
  const [sysQuery, setSysQuery] = useState("");
  const [systems, setSystems] = useState<{ solar_system_id: number; name: string; security: number }[]>([]);
  const [selectedSysId, setSelectedSysId] = useState<number | null>(null);
  const [defaultMatId, setDefaultMatId] = useState<number | "">("");
  const [defaultOutId, setDefaultOutId] = useState<number | "">("");

  const reload = () => {
    void apiGet<{ hangars: HangarRow[]; defaults?: { mat?: number; output?: number; research?: number; trade?: number } }>(
      "/api/system/hangars"
    ).then((res) => {
      setHangars(res.hangars || []);
      if (res.defaults?.mat) setDefaultMatId(res.defaults.mat);
      if (res.defaults?.output) setDefaultOutId(res.defaults.output);
    });
  };

  useEffect(() => {
    if (open) reload();
  }, [open]);

  const saveDefaults = async (matId: number | "", outId: number | "") => {
    setDefaultMatId(matId);
    setDefaultOutId(outId);
    try {
      await apiSend("PUT", "/api/system/hangars/defaults", {
        mat: matId || null,
        output: outId || null,
      });
      pushToast("默认机库", "已更新默认原料/产出机库", "success");
    } catch (err) {
      pushToast("保存默认机库失败", String(err), "error");
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={(v) => !v && closeDialog()}
      title="机库设置"
      subtitle="HANGAR & FACILITY CONFIG"
      width={740}
      height={540}
      footer={<RhineButton onClick={closeDialog}>关闭</RhineButton>}
    >
      <div className="space-y-4 text-[12px]">
        <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2">
          <div className="font-semibold text-[var(--text-bright)]">新增机库</div>
          <div className="flex flex-wrap items-center gap-2">
            <RhineInput placeholder="机库名称" value={newName} onChange={(e) => setNewName(e.target.value)} />
            <RhineSearchField
              placeholder="搜索星系..."
              value={sysQuery}
              onChange={setSysQuery}
              onDebouncedChange={async (q) => {
                if (!q.trim()) {
                  setSystems([]);
                  return;
                }
                const list = await apiGet<{ solar_system_id: number; name: string; security: number }[]>(
                  `/api/system/search/systems?q=${encodeURIComponent(q)}&limit=10`
                );
                setSystems(list || []);
              }}
              className="w-40"
            />
            <RhineInput
              placeholder="设施税率"
              type="number"
              step={0.005}
              min={0}
              max={0.5}
              value={newTax}
              onChange={(e) => setNewTax(Number(e.target.value))}
              className="w-24"
            />
            <RhineButton
              variant="primary"
              onClick={async () => {
                if (!newName.trim()) return;
                await apiSend("POST", "/api/system/hangars", {
                  name: newName.trim(),
                  system_id: selectedSysId,
                  facility_tax: newTax,
                });
                setNewName("");
                setSelectedSysId(null);
                setSysQuery("");
                pushToast("机库设置", "已新增机库", "success");
                reload();
              }}
            >
              添加
            </RhineButton>
          </div>
          {systems.length > 0 && (
            <div className="flex flex-wrap gap-1 pt-1">
              {systems.map((s) => (
                <button
                  key={s.solar_system_id}
                  type="button"
                  onClick={() => {
                    setSelectedSysId(s.solar_system_id);
                    setSysQuery(s.name);
                    setSystems([]);
                  }}
                  className="px-2 py-0.5 text-[11px] bg-[var(--bg-surface-light)] border border-[var(--border)] hover:border-[var(--primary)] cursor-pointer"
                >
                  {s.name} ({s.security?.toFixed(2)})
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] grid grid-cols-2 gap-3">
          <label className="flex flex-col gap-1">
            <span className="text-[var(--text-secondary)]">默认原料机库</span>
            <select
              value={defaultMatId}
              onChange={(e) => void saveDefaults(e.target.value ? Number(e.target.value) : "", defaultOutId)}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
            >
              <option value="">未指定</option>
              {hangars.map((h) => (
                <option key={h.id} value={h.id}>{h.name}</option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-[var(--text-secondary)]">默认成品入库机库</span>
            <select
              value={defaultOutId}
              onChange={(e) => void saveDefaults(defaultMatId, e.target.value ? Number(e.target.value) : "")}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
            >
              <option value="">未指定</option>
              {hangars.map((h) => (
                <option key={h.id} value={h.id}>{h.name}</option>
              ))}
            </select>
          </label>
        </div>

        <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1.5">
          <div className="font-semibold text-[var(--text-bright)]">现有机库 ({hangars.length})</div>
          {hangars.length === 0 ? (
            <div className="text-[var(--text-secondary)]">暂无机库配置</div>
          ) : (
            hangars.map((h) => (
              <div key={h.id} className="flex items-center justify-between py-1.5 border-b border-[var(--border)]/40 last:border-b-0">
                <div>
                  <span className="font-medium">{h.name}</span>
                  {h.facility_tax !== undefined && (
                    <span className="ml-2 text-[11px] text-[var(--text-secondary)]">
                      税率 {(Number(h.facility_tax) * 100).toFixed(1)}%
                    </span>
                  )}
                </div>
                <RhineButton
                  size="compact"
                  variant="danger"
                  onClick={async () => {
                    await apiSend("DELETE", `/api/system/hangars/${h.id}`);
                    pushToast("机库设置", `已删除机库 ${h.name}`, "info");
                    reload();
                  }}
                >
                  删除
                </RhineButton>
              </div>
            ))
          )}
        </div>
      </div>
    </RhineDialog>
  );
};
