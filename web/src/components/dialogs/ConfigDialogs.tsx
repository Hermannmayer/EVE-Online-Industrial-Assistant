/**
 * 通用星系搜索对话框（SystemSearchDialog）、1:1 复刻人物设置 3 Tab（CharSettingsDialog）
 * 与机库设置双 Tab（HangarSettingsDialog，含百分数设施税、互斥改装件、四类默认机库与两步删除确认）。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { RhineDialog } from "../ui/RhineDialog";
import { RhineButton, RhineInput, RhineSearchField } from "../ui/RhineControls";
import { RhineIcon } from "../ui/RhineIcon";
import { useShellStore } from "../../stores/useShellStore";
import { apiGet, apiSend } from "../../lib/api";

/* ============================================================================
 * 1. 通用星系搜索选择对话框 (SystemSearchDialog)
 * ========================================================================== */
export interface SystemSearchRow {
  solar_system_id: number;
  name: string;
  zh_name?: string;
  en_name?: string;
  security: number;
}

function secColor(sec: number): string {
  if (sec >= 0.45) return "var(--accent-green)";
  if (sec > 0) return "var(--accent-yellow)";
  return "var(--accent-red)";
}

export const SystemSearchDialog: React.FC<{
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onSelect: (sys: SystemSearchRow) => void;
  title?: string;
}> = ({ open, onOpenChange, onSelect, title = "选择星系" }) => {
  const [query, setQuery] = useState("");
  const [rows, setRows] = useState<SystemSearchRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [error, setError] = useState("");

  const fetchSystems = useCallback(async (q: string) => {
    setLoading(true);
    setError("");
    try {
      const list = await apiGet<SystemSearchRow[]>(
        `/api/system/search/systems?q=${encodeURIComponent(q.trim())}&limit=60`
      );
      setRows(Array.isArray(list) ? list : []);
    } catch (err) {
      setError(`搜索星系失败：${String(err)}`);
      setRows([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setSelectedId(null);
    void fetchSystems("");
  }, [open, fetchSystems]);

  const selectedRow = useMemo(
    () => rows.find((r) => r.solar_system_id === selectedId) || null,
    [rows, selectedId]
  );

  const confirm = () => {
    if (!selectedRow) return;
    onSelect(selectedRow);
    onOpenChange(false);
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      subtitle="SYSTEM SELECTOR"
      width={560}
      height={480}
      error={error}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={!selectedRow} onClick={confirm}>
            确定
          </RhineButton>
        </>
      }
    >
      <div className="flex flex-col h-full gap-2.5" style={{ fontSize: "var(--fs-base)" }}>
        <RhineSearchField
          value={query}
          onChange={setQuery}
          onDebouncedChange={(q) => void fetchSystems(q)}
          onSubmit={(q) => void fetchSystems(q)}
          placeholder="输入星系名（如 Jita / 吉他）..."
          className="w-full"
        />

        <div className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
          <table className="w-full text-left border-collapse" style={{ fontSize: "var(--fs-sm)" }}>
            <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
              <tr>
                <th className="px-2.5 py-1.5 font-medium">星系名称</th>
                <th className="px-2.5 py-1.5 font-medium text-right w-24">安全等级</th>
                <th className="px-2.5 py-1.5 font-medium text-right w-28">星系 ID</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr>
                  <td colSpan={3} className="px-3 py-8 text-center text-[var(--text-secondary)]">
                    正在检索星系...
                  </td>
                </tr>
              ) : rows.length === 0 ? (
                <tr>
                  <td colSpan={3} className="px-3 py-8 text-center text-[var(--text-secondary)]">
                    未找到匹配星系
                  </td>
                </tr>
              ) : (
                rows.map((r) => {
                  const active = r.solar_system_id === selectedId;
                  const display = r.zh_name && r.en_name ? `${r.zh_name} (${r.en_name})` : r.name || r.zh_name || r.en_name || String(r.solar_system_id);
                  return (
                    <tr
                      key={r.solar_system_id}
                      onClick={() => setSelectedId(r.solar_system_id)}
                      onDoubleClick={() => {
                        setSelectedId(r.solar_system_id);
                        onSelect(r);
                        onOpenChange(false);
                      }}
                      className={`border-b border-[var(--border)]/40 cursor-pointer transition-colors ${
                        active ? "bg-[var(--row-selected-bg)] text-[var(--text-bright)]" : "hover:bg-[var(--bg-hover)]"
                      }`}
                    >
                      <td className="px-2.5 py-1.5 truncate">{display}</td>
                      <td className="px-2.5 py-1.5 text-right font-mono tabular-nums" style={{ color: secColor(Number(r.security ?? 0)) }}>
                        {Number(r.security ?? 0).toFixed(2)}
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono tabular-nums text-[var(--text-secondary)]">
                        {r.solar_system_id}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        <div className="flex items-center justify-between text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
          <span>共 {rows.length} 个匹配结果</span>
          <span>双击行或点击「确定」选中</span>
        </div>
      </div>
    </RhineDialog>
  );
};

/* ============================================================================
 * 2. 人物设置弹窗 (CharSettingsDialog) — 1:1 复刻 3 Tab
 * ========================================================================== */
interface SkillCategorySchema {
  name: string;
  icon: string;
  skills: string[];
}

interface ImplantOptionSchema {
  type_id: number;
  zh_name: string;
  en_name?: string;
  bonus_desc?: string;
  slot?: string;
}

interface TradeHubSchema {
  key: string;
  name: string;
  faction_label: string;
  corp_label: string;
}

interface CharSchema {
  categories: SkillCategorySchema[];
  implants: ImplantOptionSchema[];
  slot_titles: string[];
  trade_hubs: TradeHubSchema[];
}

const DEFAULT_SLOT_TITLES = ["插槽 A — 生产与研究", "插槽 B — 精炼与采矿", "插槽 C — 通用"];
const FALLBACK_HUBS: TradeHubSchema[] = [
  { key: "jita", name: "吉他 Jita", faction_label: "派系声望 (加达里 Caldari):", corp_label: "军团声望 (加达里海军 Caldari Navy):" },
  { key: "amarr", name: "艾玛 Amarr", faction_label: "派系声望 (艾玛 Amarr):", corp_label: "军团声望 (皇族 Emperor Family):" },
  { key: "dodixie", name: "多迪 Dodixie", faction_label: "派系声望 (盖伦特 Gallente):", corp_label: "军团声望 (盖伦特统计局):" },
  { key: "rens", name: "伦斯 Rens", faction_label: "派系声望 (米玛塔尔 Minmatar):", corp_label: "军团声望 (米玛塔尔矿业):" },
];

const ICON_FALLBACK_MAP: Record<string, string> = {
  settings: "gear-six",
  wrench: "gear-six",
};

function normalizeSchema(raw: Record<string, unknown> | null): CharSchema {
  if (!raw) {
    return { categories: [], implants: [], slot_titles: DEFAULT_SLOT_TITLES, trade_hubs: FALLBACK_HUBS };
  }
  const rawCats = (raw.categories ?? raw.skill_categories ?? []) as unknown[];
  const categories: SkillCategorySchema[] = rawCats.map((c) => {
    if (Array.isArray(c)) {
      return {
        name: String(c[0] || ""),
        icon: ICON_FALLBACK_MAP[String(c[1] || "gear-six")] || String(c[1] || "gear-six"),
        skills: Array.isArray(c[2]) ? c[2].map((s) => String(s)) : [],
      };
    }
    const obj = c as Record<string, unknown>;
    const iconRaw = String(obj.icon || obj.icon_key || "gear-six");
    return {
      name: String(obj.name || obj.label || ""),
      icon: ICON_FALLBACK_MAP[iconRaw] || iconRaw,
      skills: Array.isArray(obj.skills)
        ? obj.skills.map((s) => (typeof s === "string" ? s : String((s as Record<string, unknown>).name || "")))
        : [],
    };
  });

  const rawImps = (raw.implants ?? []) as Record<string, unknown>[];
  const implants: ImplantOptionSchema[] = rawImps.map((imp) => ({
    type_id: Number(imp.type_id ?? imp.typeId ?? 0),
    zh_name: String(imp.zh_name ?? imp.name ?? imp.label ?? ""),
    en_name: imp.en_name ? String(imp.en_name) : undefined,
    bonus_desc: imp.bonus_desc ?? imp.bonusDesc ? String(imp.bonus_desc ?? imp.bonusDesc) : "",
    slot: imp.slot ? String(imp.slot) : undefined,
  }));

  const rawSlots = (raw.slot_titles ?? raw.implant_slots ?? raw.slots) as unknown[];
  const slot_titles =
    Array.isArray(rawSlots) && rawSlots.length === 3
      ? rawSlots.map((s) => (typeof s === "string" ? s : String((s as Record<string, unknown>).title || "")))
      : DEFAULT_SLOT_TITLES;

  const rawHubs = (raw.trade_hubs ?? raw.hubs ?? []) as unknown[];
  const trade_hubs: TradeHubSchema[] =
    rawHubs.length > 0
      ? rawHubs.map((h) => {
          if (Array.isArray(h)) {
            return {
              key: String(h[0]),
              name: String(h[1]),
              faction_label: `派系声望 (${String(h[2])}):`,
              corp_label: `军团声望 (${String(h[3])}):`,
            };
          }
          const obj = h as Record<string, unknown>;
          return {
            key: String(obj.key || obj.id || ""),
            name: String(obj.name || obj.label || ""),
            faction_label: String(obj.faction_label || obj.factionLabel || `派系声望 (${obj.faction_name || obj.faction || ""}):`),
            corp_label: String(obj.corp_label || obj.corpLabel || `军团声望 (${obj.corp_name || obj.corp || ""}):`),
          };
        })
      : FALLBACK_HUBS;

  return { categories, implants, slot_titles, trade_hubs };
}

function makeDefaultChar(hubs: TradeHubSchema[]): Record<string, unknown> {
  const market: Record<string, { faction_standing: number; corp_standing: number }> = {};
  for (const h of hubs) {
    market[h.key] = { faction_standing: 5.0, corp_standing: 5.0 };
  }
  return { skills: {}, implants: [null, null, null], market };
}

export const CharSettingsDialog: React.FC = () => {
  const open = useShellStore((s) => s.activeDialog === "char-settings");
  const closeDialog = useShellStore((s) => s.closeDialog);
  const pushToast = useShellStore((s) => s.pushToast);

  const [schema, setSchema] = useState<CharSchema>({
    categories: [],
    implants: [],
    slot_titles: DEFAULT_SLOT_TITLES,
    trade_hubs: FALLBACK_HUBS,
  });
  const [schemaError, setSchemaError] = useState("");
  const [rootData, setRootData] = useState<Record<string, unknown>>({ characters: {} });
  const [names, setNames] = useState<string[]>([]);
  const [selected, setSelected] = useState("");
  const [nameDraft, setNameDraft] = useState("");
  const [addingChar, setAddingChar] = useState(false);
  const [newCharName, setNewCharName] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [tab, setTab] = useState<0 | 1 | 2>(0);
  const [catIndex, setCatIndex] = useState(0);
  const [marketResults, setMarketResults] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [esiBusy, setEsiBusy] = useState(false);
  const [esiStatus, setEsiStatus] = useState("");
  const [error, setError] = useState("");

  const calcTimerRef = useRef<number | null>(null);

  const charMap = useMemo(
    () =>
      rootData.characters && typeof rootData.characters === "object"
        ? (rootData.characters as Record<string, Record<string, unknown>>)
        : {},
    [rootData]
  );

  const currentChar = selected ? charMap[selected] || null : null;

  useEffect(() => {
    if (!open) return;
    setTab(0);
    setCatIndex(0);
    setConfirmDelete(false);
    setAddingChar(false);
    setNewCharName("");
    setError("");
    setSchemaError("");
    setEsiStatus("");

    void apiGet<Record<string, unknown>>("/api/system/characters/schema")
      .then((res) => setSchema(normalizeSchema(res)))
      .catch((err) => setSchemaError(`动态 Schema 接口暂未就绪：${String(err)}`));

    void apiGet<{ names: string[]; data: Record<string, unknown> }>("/api/system/characters")
      .then((res) => {
        const raw = res.data && typeof res.data === "object" ? res.data : {};
        const wrapped = raw.characters && typeof raw.characters === "object" ? raw : { characters: raw };
        const cmap = wrapped.characters as Record<string, Record<string, unknown>>;
        const list = res.names?.length ? res.names : Object.keys(cmap);
        setRootData(wrapped);
        setNames(list);
        if (list[0]) {
          setSelected(list[0]);
          setNameDraft(list[0]);
        } else {
          setSelected("");
          setNameDraft("");
        }
      })
      .catch((err) => setError(`读取角色配置失败：${String(err)}`));
  }, [open]);

  // 实时计算市场费率（防抖）
  const currentSkills = useMemo(() => {
    const raw = currentChar?.skills;
    return raw && typeof raw === "object" ? (raw as Record<string, number>) : {};
  }, [currentChar]);

  const currentMarket = useMemo(() => {
    const raw = currentChar?.market;
    return raw && typeof raw === "object"
      ? (raw as Record<string, { faction_standing?: number; corp_standing?: number }>)
      : {};
  }, [currentChar]);

  const currentImplants = useMemo(() => {
    const raw = currentChar?.implants;
    const arr = Array.isArray(raw) ? raw : [null, null, null];
    return [arr[0] ?? null, arr[1] ?? null, arr[2] ?? null] as (number | null)[];
  }, [currentChar]);

  useEffect(() => {
    if (!open || !currentChar) return;
    if (calcTimerRef.current) window.clearTimeout(calcTimerRef.current);
    calcTimerRef.current = window.setTimeout(() => {
      void apiSend<Record<string, unknown>>("POST", "/api/system/characters/calc-market", {
        skills: currentSkills,
        market: currentMarket,
      })
        .then((res) => {
          const next: Record<string, string> = {};
          const items = (res.results ?? res.hubs ?? res) as Record<string, unknown>;
          if (Array.isArray(items)) {
            schema.trade_hubs.forEach((h, idx) => {
              const row = items[idx] as Record<string, unknown> | string | undefined;
              if (typeof row === "string") next[h.key] = row;
              else if (row && typeof row === "object") {
                const broker = Number(row.broker_fee ?? row.broker ?? 0);
                const tax = Number(row.sales_tax ?? row.tax ?? 0);
                const relist = Number(row.relist_discount ?? row.relist ?? 0);
                const maxOrders = Number(row.max_orders ?? 15);
                next[h.key] = `经纪人费率: ${broker.toFixed(2)}% | 销售税率: ${tax.toFixed(2)}% | 改单折扣: ${relist.toFixed(0)}% | 最大订单: ${maxOrders}`;
              }
            });
          } else if (items && typeof items === "object") {
            for (const h of schema.trade_hubs) {
              const row = items[h.key] as Record<string, unknown> | string | undefined;
              if (typeof row === "string") next[h.key] = row;
              else if (row && typeof row === "object") {
                const broker = Number(row.broker_fee ?? row.broker ?? 0);
                const tax = Number(row.sales_tax ?? row.tax ?? 0);
                const relist = Number(row.relist_discount ?? row.relist ?? 0);
                const maxOrders = Number(row.max_orders ?? 15);
                next[h.key] = `经纪人费率: ${broker.toFixed(2)}% | 销售税率: ${tax.toFixed(2)}% | 改单折扣: ${relist.toFixed(0)}% | 最大订单: ${maxOrders}`;
              }
            }
          }
          setMarketResults(next);
        })
        .catch(() => {
          // calc-market 未就绪时保持空或上次结果，不中断编辑
        });
    }, 150);
    return () => {
      if (calcTimerRef.current) window.clearTimeout(calcTimerRef.current);
    };
  }, [open, currentChar, currentSkills, currentMarket, schema.trade_hubs]);

  const updateCurrentChar = (updater: (cur: Record<string, unknown>) => Record<string, unknown>) => {
    if (!selected) return;
    setRootData((prev) => {
      const prevChars =
        prev.characters && typeof prev.characters === "object"
          ? (prev.characters as Record<string, Record<string, unknown>>)
          : {};
      const cur = prevChars[selected] || makeDefaultChar(schema.trade_hubs);
      return {
        ...prev,
        characters: { ...prevChars, [selected]: updater(cur) },
      };
    });
  };

  const setSkillLevel = (skillName: string, level: number) => {
    const lv = Math.max(0, Math.min(5, Math.round(level)));
    updateCurrentChar((cur) => {
      const skills = cur.skills && typeof cur.skills === "object" ? (cur.skills as Record<string, number>) : {};
      return { ...cur, skills: { ...skills, [skillName]: lv } };
    });
  };

  const setImplantSlot = (slotIdx: number, typeId: number | null) => {
    updateCurrentChar((cur) => {
      const arr = Array.isArray(cur.implants) ? [...cur.implants] : [null, null, null];
      while (arr.length < 3) arr.push(null);
      arr[slotIdx] = typeId;
      return { ...cur, implants: arr.slice(0, 3) };
    });
  };

  const setHubStanding = (hubKey: string, field: "faction_standing" | "corp_standing", val: number) => {
    const clamped = Math.max(-10, Math.min(10, Number.isFinite(val) ? val : 0));
    updateCurrentChar((cur) => {
      const m =
        cur.market && typeof cur.market === "object"
          ? (cur.market as Record<string, { faction_standing?: number; corp_standing?: number }>)
          : {};
      const prevHub = m[hubKey] || { faction_standing: 5.0, corp_standing: 5.0 };
      return {
        ...cur,
        market: { ...m, [hubKey]: { ...prevHub, [field]: clamped } },
      };
    });
  };

  const commitRename = () => {
    const trimmed = nameDraft.trim();
    if (!selected || !trimmed || trimmed === selected) {
      setNameDraft(selected);
      return;
    }
    if (charMap[trimmed]) {
      setError(`角色名「${trimmed}」已存在`);
      setNameDraft(selected);
      return;
    }
    setError("");
    setRootData((prev) => {
      const prevChars =
        prev.characters && typeof prev.characters === "object"
          ? (prev.characters as Record<string, Record<string, unknown>>)
          : {};
      const nextChars: Record<string, Record<string, unknown>> = {};
      for (const [k, v] of Object.entries(prevChars)) {
        nextChars[k === selected ? trimmed : k] = v;
      }
      return { ...prev, characters: nextChars };
    });
    setNames((prev) => prev.map((n) => (n === selected ? trimmed : n)));
    setSelected(trimmed);
  };

  const confirmAddCharacter = () => {
    const trimmed = newCharName.trim();
    if (!trimmed) return;
    if (charMap[trimmed]) {
      setError(`角色名「${trimmed}」已存在`);
      return;
    }
    setError("");
    setRootData((prev) => {
      const prevChars =
        prev.characters && typeof prev.characters === "object"
          ? (prev.characters as Record<string, Record<string, unknown>>)
          : {};
      return {
        ...prev,
        characters: { ...prevChars, [trimmed]: makeDefaultChar(schema.trade_hubs) },
      };
    });
    setNames((prev) => [...prev, trimmed]);
    setSelected(trimmed);
    setNameDraft(trimmed);
    setNewCharName("");
    setAddingChar(false);
    setCatIndex(0);
  };

  const executeDeleteCharacter = () => {
    if (!selected || names.length <= 1) return;
    const delName = selected;
    setRootData((prev) => {
      const prevChars =
        prev.characters && typeof prev.characters === "object"
          ? { ...(prev.characters as Record<string, Record<string, unknown>>) }
          : {};
      delete prevChars[delName];
      return { ...prev, characters: prevChars };
    });
    const nextNames = names.filter((n) => n !== delName);
    setNames(nextNames);
    setSelected(nextNames[0] || "");
    setNameDraft(nextNames[0] || "");
    setConfirmDelete(false);
  };

  const runEsiImport = async (forceBrowser: boolean) => {
    if (esiBusy) return;
    setEsiBusy(true);
    setError("");
    setEsiStatus(forceBrowser ? "正在等待浏览器授权…" : "正在从 ESI 刷新技能…");
    try {
      const res = await apiSend<{
        ok: boolean;
        character_name: string;
        note: string;
        current: string;
        names: string[];
        data: Record<string, unknown>;
      }>("POST", "/api/system/characters/esi-import", {
        character_name: forceBrowser ? undefined : selected || undefined,
        force_browser: forceBrowser,
      });
      if (res.data) setRootData(res.data);
      if (Array.isArray(res.names)) setNames(res.names);
      if (res.current) {
        setSelected(res.current);
        setNameDraft(res.current);
      }
      setEsiStatus(res.note || "已从 ESI 导入");
      pushToast("从 ESI 导入完成", res.note || res.character_name, "success");
    } catch (err) {
      setEsiStatus("");
      setError(`从 ESI 导入失败：${String(err)}`);
    } finally {
      setEsiBusy(false);
    }
  };

  const saveAll = async () => {
    setSaving(true);
    setError("");
    try {
      await apiSend("PUT", "/api/system/characters", { data: rootData });
      pushToast("人物设置", "角色配置已保存并广播刷新", "success");
      closeDialog();
    } catch (err) {
      setError(`保存失败：${String(err)}`);
    } finally {
      setSaving(false);
    }
  };

  const allSkillsZero = useMemo(() => {
    const allNames = schema.categories.flatMap((c) => c.skills);
    if (allNames.length === 0) return false;
    return allNames.every((name) => Number(currentSkills[name] ?? 0) <= 0);
  }, [schema.categories, currentSkills]);

  const activeCategory = schema.categories[catIndex] || null;
  const canDelete = names.length > 1;

  return (
    <RhineDialog
      open={open}
      onOpenChange={(v) => !v && closeDialog()}
      title="人物设置"
      subtitle="CHARACTER CONFIGURATION"
      width={840}
      height={600}
      error={error || schemaError}
      footer={
        <>
          <RhineButton onClick={closeDialog}>取消</RhineButton>
          <RhineButton variant="primary" disabled={saving} onClick={() => void saveAll()}>
            {saving ? "保存中…" : "保存"}
          </RhineButton>
        </>
      }
    >
      <div className="flex flex-col h-full gap-3" style={{ fontSize: "var(--fs-base)" }}>
        {/* 顶部角色栏 */}
        <div className="shrink-0 p-2.5 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[var(--text-primary)]">当前人物:</span>
            <select
              value={selected}
              onChange={(e) => {
                const next = e.target.value;
                setSelected(next);
                setNameDraft(next);
                setConfirmDelete(false);
                setCatIndex(0);
              }}
              className="w-[155px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
            >
              {names.map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
            <input
              value={nameDraft}
              onChange={(e) => setNameDraft(e.target.value)}
              onBlur={commitRename}
              onKeyDown={(e) => e.key === "Enter" && commitRename()}
              placeholder="角色名"
              className="w-[160px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 outline-none focus:border-[var(--primary)]"
            />
            <RhineButton size="compact" onClick={() => setAddingChar((v) => !v)}>
              + 添加
            </RhineButton>
            <RhineButton
              size="compact"
              disabled={esiBusy}
              title="打开浏览器完成 EVE SSO 授权，支持一账号多角色逐个导入"
              onClick={() => void runEsiImport(true)}
            >
              {esiBusy ? "授权中…" : "+ 从 ESI"}
            </RhineButton>
            <RhineButton
              size="compact"
              variant="danger"
              disabled={!canDelete}
              title={canDelete ? "删除当前角色" : "至少需保留 1 个角色"}
              onClick={() => setConfirmDelete((v) => !v)}
            >
              删除
            </RhineButton>
          </div>

          {addingChar && (
            <div className="flex items-center gap-2 pt-1 border-t border-[var(--border)]/60">
              <RhineInput
                label="新角色名"
                value={newCharName}
                onChange={(e) => setNewCharName(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && confirmAddCharacter()}
                placeholder="输入角色名..."
                className="w-48"
              />
              <RhineButton size="compact" variant="primary" onClick={confirmAddCharacter}>
                确认添加
              </RhineButton>
              <RhineButton size="compact" onClick={() => { setAddingChar(false); setNewCharName(""); }}>
                取消
              </RhineButton>
            </div>
          )}

          {confirmDelete && canDelete && (
            <div
              className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-[2px] bg-[var(--accent-orange)]/10 border border-[var(--accent-orange)]"
              style={{ fontSize: "var(--fs-sm)" }}
            >
              <span className="text-[var(--accent-orange)]">确认删除角色「{selected}」及其全部技能/增效体/声望配置？</span>
              <div className="flex items-center gap-1.5 shrink-0">
                <RhineButton size="compact" variant="danger" onClick={executeDeleteCharacter}>
                  确认删除
                </RhineButton>
                <RhineButton size="compact" onClick={() => setConfirmDelete(false)}>
                  取消
                </RhineButton>
              </div>
            </div>
          )}
        </div>

        {/* 3 Tab 标签栏 */}
        <div className="shrink-0 flex items-center gap-1 border-b border-[var(--border)]">
          {["技能", "增效体", "市场费率"].map((label, idx) => {
            const active = tab === idx;
            return (
              <button
                key={label}
                type="button"
                onClick={() => setTab(idx as 0 | 1 | 2)}
                className={`px-3.5 py-1.5 border-b-2 transition-colors cursor-pointer ${
                  active
                    ? "border-[var(--primary)] text-[var(--text-bright)] font-semibold"
                    : "border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
                style={{ fontSize: "var(--fs-base)" }}
              >
                {label}
              </button>
            );
          })}
        </div>

        {/* Tab 正文 */}
        <div className="flex-1 min-h-0">
          {!currentChar ? (
            <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
              请选择或添加一个角色进行配置
            </div>
          ) : tab === 0 ? (
            /* Tab 1: 技能（左分类 + 右滑杆） */
            <div className="flex h-full gap-2.5 min-h-0">
              <div className="w-[172px] shrink-0 p-1.5 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] flex flex-col gap-1 min-h-0">
                <div className="px-1 font-bold text-[var(--primary)]" style={{ fontSize: "var(--fs-base)" }}>
                  技能分类
                </div>
                {allSkillsZero && (
                  <div
                    className="px-1.5 py-1 rounded-[2px] bg-[var(--accent-orange)]/10 text-[var(--accent-orange)] leading-snug"
                    style={{ fontSize: "var(--fs-xs)" }}
                  >
                    所有技能均为 0 级：制造/科研时长会偏长、利润偏低，请在右侧填写或同步 ESI。
                  </div>
                )}
                <div className="flex-1 overflow-auto space-y-0.5 min-h-0">
                  {schema.categories.map((cat, idx) => {
                    const active = idx === catIndex;
                    return (
                      <button
                        key={cat.name}
                        type="button"
                        onClick={() => setCatIndex(idx)}
                        className={`w-full flex items-center gap-1.5 px-2 h-7 rounded-[2px] text-left cursor-pointer transition-colors ${
                          active
                            ? "bg-[var(--bg-surface-light)] text-[var(--text-bright)] font-medium"
                            : "text-[var(--text-primary)] hover:bg-[var(--bg-hover)]"
                        }`}
                        style={{ fontSize: "var(--fs-sm)" }}
                      >
                        <RhineIcon name={cat.icon} size={14} className="text-[var(--text-secondary)] shrink-0" />
                        <span className="truncate">{cat.name}</span>
                      </button>
                    );
                  })}
                  {schema.categories.length === 0 && (
                    <div className="p-2 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                      正在加载技能分类…
                    </div>
                  )}
                </div>
              </div>

              <div className="flex-1 p-3 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] flex flex-col gap-2 min-h-0">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <div className="font-bold text-[var(--primary)]" style={{ fontSize: "var(--fs-md)" }}>
                    {activeCategory?.name || "选择左侧分类"}
                  </div>
                  <div className="flex items-center gap-2">
                    {esiStatus && (
                      <span className="text-[var(--text-secondary)] truncate max-w-[260px]" style={{ fontSize: "var(--fs-xs)" }} title={esiStatus}>
                        {esiStatus}
                      </span>
                    )}
                    <RhineButton
                      size="compact"
                      disabled={esiBusy}
                      title="已有绑定则静默刷新当前角色技能与增效体，否则弹出浏览器授权"
                      onClick={() => void runEsiImport(false)}
                    >
                      {esiBusy ? "同步中…" : "从 ESI 刷新技能"}
                    </RhineButton>
                  </div>
                </div>
                <div className="flex-1 overflow-auto space-y-2 pr-1 min-h-0">
                  {(activeCategory?.skills || []).map((skillName) => {
                    const lv = Number(currentSkills[skillName] ?? 0);
                    return (
                      <div key={skillName} className="flex items-center gap-3">
                        <span className="w-[210px] shrink-0 truncate text-[var(--text-primary)]">{skillName}</span>
                        <input
                          type="range"
                          min={0}
                          max={5}
                          step={1}
                          value={lv}
                          onChange={(e) => setSkillLevel(skillName, Number(e.target.value))}
                          className="w-[140px] accent-[var(--primary)] cursor-pointer"
                        />
                        <span className="w-5 text-center font-bold text-[var(--primary)] tabular-nums">{lv}</span>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          ) : tab === 1 ? (
            /* Tab 2: 增效体 */
            <div className="h-full overflow-auto space-y-3 pr-1">
              <div className="font-bold text-[var(--primary)]" style={{ fontSize: "var(--fs-lg)" }}>
                增效体插槽
              </div>
              <div className="text-[var(--text-secondary)]">
                选择植入的工业增效体（最多 3 个），每个提供不同的生产/贸易加成
              </div>
              {[0, 1, 2].map((slotIdx) => {
                const selectedTid = currentImplants[slotIdx];
                const hit = schema.implants.find((imp) => imp.type_id === selectedTid);
                return (
                  <div
                    key={slotIdx}
                    className="p-3 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] space-y-2"
                  >
                    <div className="font-semibold text-[var(--text-bright)]">
                      {schema.slot_titles[slotIdx] || DEFAULT_SLOT_TITLES[slotIdx]}
                    </div>
                    <select
                      value={selectedTid ?? ""}
                      onChange={(e) => setImplantSlot(slotIdx, e.target.value ? Number(e.target.value) : null)}
                      className="w-full bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1.5"
                    >
                      <option value="">-- 无 --</option>
                      {schema.implants.map((imp) => (
                        <option key={imp.type_id} value={imp.type_id}>
                          {imp.bonus_desc ? `${imp.zh_name} (${imp.bonus_desc})` : imp.zh_name}
                        </option>
                      ))}
                    </select>
                    {hit?.bonus_desc && (
                      <div className="text-[var(--accent-green)]" style={{ fontSize: "var(--fs-sm)" }}>
                        {hit.bonus_desc}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          ) : (
            /* Tab 3: 市场费率 */
            <div className="h-full overflow-auto space-y-3 pr-1">
              <div className="font-bold text-[var(--primary)]" style={{ fontSize: "var(--fs-lg)" }}>
                市场费率配置
              </div>
              <div className="text-[var(--text-secondary)]">
                为每个交易中心设置派系声望和军团声望，自动计算经纪人费率和销售税率
              </div>
              <div className="space-y-2.5">
                {schema.trade_hubs.map((hub) => {
                  const vals = currentMarket[hub.key] || { faction_standing: 5.0, corp_standing: 5.0 };
                  return (
                    <div
                      key={hub.key}
                      className="p-3 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] space-y-2"
                    >
                      <div className="font-semibold text-[var(--text-bright)]">{hub.name}</div>
                      <div className="grid grid-cols-[1fr_140px] gap-x-3 gap-y-2 items-center max-w-[480px]">
                        <span className="text-[var(--text-primary)]">{hub.faction_label}</span>
                        <input
                          type="number"
                          min={-10}
                          max={10}
                          step={0.1}
                          value={Number(vals.faction_standing ?? 5.0)}
                          onChange={(e) => setHubStanding(hub.key, "faction_standing", Number(e.target.value))}
                          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 tabular-nums outline-none focus:border-[var(--primary)]"
                        />
                        <span className="text-[var(--text-primary)]">{hub.corp_label}</span>
                        <input
                          type="number"
                          min={-10}
                          max={10}
                          step={0.1}
                          value={Number(vals.corp_standing ?? 5.0)}
                          onChange={(e) => setHubStanding(hub.key, "corp_standing", Number(e.target.value))}
                          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 tabular-nums outline-none focus:border-[var(--primary)]"
                        />
                      </div>
                      <div className="text-[var(--accent-green)] tabular-nums" style={{ fontSize: "var(--fs-sm)" }}>
                        {marketResults[hub.key] || "费率将在后端 calc-market 就绪后实时显示"}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      </div>
    </RhineDialog>
  );
};

/* ============================================================================
 * 3. 机库设置弹窗 (HangarSettingsDialog) — 1:1 复刻双 Tab + 百分数税率 + 互斥改件
 * ========================================================================== */
interface HangarRow {
  id: number;
  name: string;
  system_id?: number | null;
  solar_system_id?: number | null;
  system_name?: string;
  facility_type?: string;
  facility_tax?: number | null;
  rigs?: number[];
}

interface RigCatalogItem {
  type_id: number;
  zh_name: string;
  en_name?: string;
  group_id?: number;
  category_key: string;
  category_label: string;
  effect?: string;
  mat_bonus: number;
  time_bonus: number;
}

interface HangarDraft {
  name: string;
  system_id: number | null;
  system_name: string;
  facility_type: string;
  tax_follow_default: boolean;
  tax_value: number;
  rigs: number[];
}

const FACILITY_OPTIONS = [
  { value: "npc", label: "NPC 空间站", mat: 1.0, cost: 1.0, time: 1.0 },
  { value: "raitaru", label: "莱塔卢 (Raitaru, 中)", mat: 0.99, cost: 0.97, time: 0.85 },
  { value: "azbel", label: "阿兹贝尔 (Azbel, 大)", mat: 0.99, cost: 0.96, time: 0.8 },
  { value: "sotiyo", label: "索迪约 (Sotiyo, 超大)", mat: 0.99, cost: 0.95, time: 0.7 },
];

const DEFAULT_HANGAR_ROWS: { key: "research" | "mat" | "output" | "trade"; label: string }[] = [
  { key: "research", label: "科研机库" },
  { key: "mat", label: "制造材料机库" },
  { key: "output", label: "制造产出机库" },
  { key: "trade", label: "商业机库" },
];

function getBaseBonusText(ftype: string): string {
  const hit = FACILITY_OPTIONS.find((f) => f.value === ftype);
  if (!hit || hit.value === "npc") return "NPC 空间站无结构本体加成，不可装配改装件";
  return `材料 ${hit.mat} / 成本 ${hit.cost} / 时间 ${hit.time}（NPC=1.0）`;
}

function formatRigLabel(item: RigCatalogItem): string {
  const parts: string[] = [];
  if (item.mat_bonus) parts.push(`材料 ${item.mat_bonus > 0 ? "+" : ""}${item.mat_bonus.toFixed(1)}%`);
  if (item.time_bonus) parts.push(`时间 ${item.time_bonus > 0 ? "+" : ""}${item.time_bonus.toFixed(0)}%`);
  const bonus = parts.length > 0 ? parts.join("、") : "加成未拉取（运行数据初始化）";
  return `${item.zh_name}  [${bonus}]`;
}

function parseRigIds(raw: unknown): number[] {
  if (Array.isArray(raw)) return raw.map((x) => Number(x)).filter((n) => Number.isFinite(n) && n > 0);
  if (typeof raw === "string" && raw.trim()) {
    try {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) return parsed.map((x) => Number(x)).filter((n) => Number.isFinite(n) && n > 0);
    } catch {
      return [];
    }
  }
  return [];
}

export const HangarSettingsDialog: React.FC = () => {
  const open = useShellStore((s) => s.activeDialog === "hangar-settings");
  const closeDialog = useShellStore((s) => s.closeDialog);
  const pushToast = useShellStore((s) => s.pushToast);

  const [tab, setTab] = useState<0 | 1>(0);
  const [hangars, setHangars] = useState<HangarRow[]>([]);
  const [drafts, setDrafts] = useState<Record<number, HangarDraft>>({});
  const [dirtyIds, setDirtyIds] = useState<Set<number>>(new Set());
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [defaults, setDefaults] = useState<Record<"research" | "mat" | "output" | "trade", number | "">>({
    research: "",
    mat: "",
    output: "",
    trade: "",
  });
  const [defaultsDirty, setDefaultsDirty] = useState(false);

  // Add / rename inline mode
  const [inlineMode, setInlineMode] = useState<null | "new" | "rename">(null);
  const [inlineName, setInlineName] = useState("");

  // System picker
  const [sysPickerOpen, setSysPickerOpen] = useState(false);

  // Rig catalog cache by facility_type
  const [rigCatalogs, setRigCatalogs] = useState<Record<string, RigCatalogItem[]>>({});

  // Two-step delete confirmation
  const [deleteTarget, setDeleteTarget] = useState<{
    id: number;
    name: string;
    references: string[];
    repointTo: number | "";
  } | null>(null);

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const loadHangars = useCallback(async (keepSelectedId?: number | null) => {
    try {
      const res = await apiGet<{
        hangars: HangarRow[];
        defaults?: { research?: number | null; mat?: number | null; output?: number | null; trade?: number | null };
      }>("/api/system/hangars");
      const list = res.hangars || [];
      setHangars(list);
      const nextDrafts: Record<number, HangarDraft> = {};
      for (const h of list) {
        const sysId = h.system_id ?? h.solar_system_id ?? null;
        const taxRaw = h.facility_tax;
        nextDrafts[h.id] = {
          name: h.name,
          system_id: sysId ? Number(sysId) : null,
          system_name: h.system_name || (sysId ? `#${sysId}` : ""),
          facility_type: h.facility_type || "npc",
          tax_follow_default: taxRaw === null || taxRaw === undefined,
          tax_value: taxRaw === null || taxRaw === undefined ? 0.25 : Number(taxRaw),
          rigs: parseRigIds(h.rigs),
        };
      }
      setDrafts(nextDrafts);
      setDirtyIds(new Set());
      setDefaults({
        research: res.defaults?.research ?? "",
        mat: res.defaults?.mat ?? "",
        output: res.defaults?.output ?? "",
        trade: res.defaults?.trade ?? "",
      });
      setDefaultsDirty(false);
      if (keepSelectedId && list.some((h) => h.id === keepSelectedId)) {
        setSelectedId(keepSelectedId);
      } else {
        setSelectedId((prev) => (prev && list.some((h) => h.id === prev) ? prev : list[0]?.id ?? null));
      }
    } catch (err) {
      setError(`读取机库配置失败：${String(err)}`);
    }
  }, []);

  useEffect(() => {
    if (!open) return;
    setTab(0);
    setInlineMode(null);
    setDeleteTarget(null);
    setError("");
    void loadHangars();
  }, [open, loadHangars]);

  const currentDraft = selectedId !== null ? drafts[selectedId] || null : null;

  // 拉取当前设施类型的结构改装件目录
  useEffect(() => {
    if (!open || !currentDraft) return;
    const ftype = currentDraft.facility_type || "npc";
    if (ftype === "npc" || rigCatalogs[ftype]) return;
    void apiGet<RigCatalogItem[] | { items?: RigCatalogItem[] }>(
      `/api/system/hangars/rig-catalog?facility_type=${encodeURIComponent(ftype)}`
    )
      .then((res) => {
        const list = Array.isArray(res) ? res : res.items || [];
        setRigCatalogs((prev) => ({ ...prev, [ftype]: list }));
      })
      .catch(() => {
        setRigCatalogs((prev) => ({ ...prev, [ftype]: [] }));
      });
  }, [open, currentDraft?.facility_type, rigCatalogs]);

  const patchDraft = (id: number, partial: Partial<HangarDraft>) => {
    setDrafts((prev) => {
      const cur = prev[id];
      if (!cur) return prev;
      return { ...prev, [id]: { ...cur, ...partial } };
    });
    setDirtyIds((prev) => {
      const next = new Set(prev);
      next.add(id);
      return next;
    });
  };

  const toggleRig = (hangarId: number, item: RigCatalogItem, checked: boolean, catalog: RigCatalogItem[]) => {
    const cur = drafts[hangarId];
    if (!cur) return;
    const sameCatIds = new Set(
      catalog.filter((c) => c.category_key === item.category_key).map((c) => c.type_id)
    );
    const nextRigs = cur.rigs.filter((rid) => !sameCatIds.has(rid));
    if (checked) nextRigs.push(item.type_id);
    patchDraft(hangarId, { rigs: nextRigs });
  };

  const rigGroups = useMemo(() => {
    if (!currentDraft || currentDraft.facility_type === "npc") return [];
    const catalog = rigCatalogs[currentDraft.facility_type] || [];
    const grouped = new Map<string, { label: string; items: RigCatalogItem[] }>();
    for (const item of catalog) {
      if (!grouped.has(item.category_key)) {
        grouped.set(item.category_key, { label: item.category_label || item.category_key, items: [] });
      }
      grouped.get(item.category_key)!.items.push(item);
    }
    return Array.from(grouped.entries()).map(([key, val]) => ({ key, ...val }));
  }, [currentDraft, rigCatalogs]);

  const summaryText = useMemo(() => {
    if (!currentDraft) return "";
    const base = FACILITY_OPTIONS.find((f) => f.value === currentDraft.facility_type) || FACILITY_OPTIONS[0];
    const catalog = rigCatalogs[currentDraft.facility_type] || [];
    let matMult = base.mat;
    let timeMult = base.time;
    const costMult = base.cost;
    for (const rid of currentDraft.rigs) {
      const rig = catalog.find((c) => c.type_id === rid);
      if (rig) {
        if (rig.mat_bonus) matMult *= 1 + rig.mat_bonus / 100;
        if (rig.time_bonus) timeMult *= 1 + rig.time_bonus / 100;
      }
    }
    const taxStr = currentDraft.tax_follow_default ? "跟随默认" : `${currentDraft.tax_value.toFixed(3)}%`;
    return `当前加成: 材料 ${matMult.toFixed(4)} / 时间 ${timeMult.toFixed(4)} / 安装费 ${costMult.toFixed(4)} | 设施税 ${taxStr}`;
  }, [currentDraft, rigCatalogs]);

  const handleInlineSubmit = async () => {
    const name = inlineName.trim();
    if (!name) return;
    setError("");
    try {
      if (inlineMode === "new") {
        const res = await apiSend<{ id: number }>("POST", "/api/system/hangars", { name });
        setInlineMode(null);
        setInlineName("");
        pushToast("机库设置", `已新建机库「${name}」`, "success");
        await loadHangars(res.id);
      } else if (inlineMode === "rename" && selectedId !== null) {
        await apiSend("PATCH", `/api/system/hangars/${selectedId}`, { name });
        setInlineMode(null);
        setInlineName("");
        pushToast("机库设置", `已重命名为「${name}」`, "success");
        await loadHangars(selectedId);
      }
    } catch (err) {
      setError(`操作失败：${String(err)}`);
    }
  };

  const requestDelete = async () => {
    if (selectedId === null) return;
    const draft = drafts[selectedId];
    if (!draft) return;
    setError("");
    let refs: string[] = [];
    try {
      const res = await apiGet<{ references?: string[]; items?: string[] } | string[]>(
        `/api/system/hangars/${selectedId}/references`
      );
      refs = Array.isArray(res) ? res : res.references || res.items || [];
    } catch {
      refs = [];
    }
    setDeleteTarget({
      id: selectedId,
      name: draft.name,
      references: refs,
      repointTo: "",
    });
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setError("");
    try {
      const query =
        deleteTarget.references.length > 0 && deleteTarget.repointTo !== ""
          ? `?repoint_to=${encodeURIComponent(String(deleteTarget.repointTo))}`
          : "";
      await apiSend("DELETE", `/api/system/hangars/${deleteTarget.id}${query}`);
      pushToast("机库设置", `已删除机库「${deleteTarget.name}」`, "info");
      setDeleteTarget(null);
      await loadHangars();
    } catch (err) {
      setError(`删除失败：${String(err)}`);
    }
  };

  const saveAll = async () => {
    setSaving(true);
    setError("");
    try {
      for (const hid of dirtyIds) {
        const d = drafts[hid];
        if (!d) continue;
        await apiSend("PATCH", `/api/system/hangars/${hid}`, {
          name: d.name,
          system_id: d.system_id,
          facility_type: d.facility_type,
          facility_tax: d.tax_follow_default ? null : d.tax_value,
          rigs: d.facility_type === "npc" ? [] : d.rigs,
        });
      }
      if (defaultsDirty) {
        await apiSend("PUT", "/api/system/hangars/defaults", {
          research: defaults.research === "" ? null : Number(defaults.research),
          mat: defaults.mat === "" ? null : Number(defaults.mat),
          output: defaults.output === "" ? null : Number(defaults.output),
          trade: defaults.trade === "" ? null : Number(defaults.trade),
        });
      }
      pushToast("机库设置", "机库配置与默认机库已保存", "success");
      closeDialog();
    } catch (err) {
      setError(`保存失败：${String(err)}`);
    } finally {
      setSaving(false);
    }
  };

  const otherHangars = deleteTarget ? hangars.filter((h) => h.id !== deleteTarget.id) : [];

  return (
    <>
      <RhineDialog
        open={open}
        onOpenChange={(v) => !v && closeDialog()}
        title="机库设置"
        subtitle="HANGAR & FACILITY CONFIG"
        width={860}
        height={620}
        error={error}
        footer={
          <>
            <RhineButton onClick={closeDialog}>取消</RhineButton>
            <RhineButton variant="primary" disabled={saving} onClick={() => void saveAll()}>
              {saving ? "保存中…" : "保存"}
            </RhineButton>
          </>
        }
      >
        <div className="flex flex-col h-full gap-3" style={{ fontSize: "var(--fs-base)" }}>
          {/* 双 Tab 标签栏 */}
          <div className="shrink-0 flex items-center gap-1 border-b border-[var(--border)]">
            {["机库配置", "默认机库"].map((label, idx) => {
              const active = tab === idx;
              return (
                <button
                  key={label}
                  type="button"
                  onClick={() => setTab(idx as 0 | 1)}
                  className={`px-3.5 py-1.5 border-b-2 transition-colors cursor-pointer ${
                    active
                      ? "border-[var(--primary)] text-[var(--text-bright)] font-semibold"
                      : "border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  {label}
                </button>
              );
            })}
          </div>

          {/* Tab 正文 */}
          <div className="flex-1 min-h-0">
            {tab === 0 ? (
              <div className="flex h-full gap-3 min-h-0">
                {/* 左侧：增删改 + 列表 */}
                <div className="w-[260px] shrink-0 flex flex-col gap-2 min-h-0">
                  <div className="flex flex-wrap gap-1">
                    <RhineButton
                      size="compact"
                      onClick={() => {
                        setInlineMode("new");
                        setInlineName("");
                      }}
                    >
                      新建机库
                    </RhineButton>
                    <RhineButton
                      size="compact"
                      disabled={selectedId === null}
                      onClick={() => {
                        if (!currentDraft) return;
                        setInlineMode("rename");
                        setInlineName(currentDraft.name);
                      }}
                    >
                      重命名
                    </RhineButton>
                    <RhineButton
                      size="compact"
                      variant="danger"
                      disabled={selectedId === null}
                      onClick={() => void requestDelete()}
                    >
                      删除
                    </RhineButton>
                  </div>

                  {inlineMode && (
                    <div className="p-2 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--primary)]/50 space-y-1.5">
                      <input
                        value={inlineName}
                        onChange={(e) => setInlineName(e.target.value)}
                        onKeyDown={(e) => e.key === "Enter" && void handleInlineSubmit()}
                        placeholder={inlineMode === "new" ? "新机库名称…" : "新名称…"}
                        className="w-full bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 outline-none focus:border-[var(--primary)]"
                      />
                      <div className="flex justify-end gap-1">
                        <RhineButton size="compact" onClick={() => setInlineMode(null)}>
                          取消
                        </RhineButton>
                        <RhineButton size="compact" variant="primary" onClick={() => void handleInlineSubmit()}>
                          确定
                        </RhineButton>
                      </div>
                    </div>
                  )}

                  <div className="flex-1 min-h-0 overflow-auto rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)]">
                    {hangars.length === 0 ? (
                      <div className="p-4 text-center text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                        暂无机库
                      </div>
                    ) : (
                      hangars.map((h) => {
                        const d = drafts[h.id];
                        const active = h.id === selectedId;
                        const label = d?.system_name ? `${d.name} (${d.system_name})` : d?.name || h.name;
                        return (
                          <button
                            key={h.id}
                            type="button"
                            onClick={() => {
                              setSelectedId(h.id);
                              setDeleteTarget(null);
                            }}
                            className={`w-full text-left px-2.5 h-8 truncate cursor-pointer border-b border-[var(--border)]/30 transition-colors ${
                              active
                                ? "bg-[var(--bg-surface-light)] text-[var(--text-bright)] font-medium"
                                : "text-[var(--text-primary)] hover:bg-[var(--bg-hover)]"
                            }`}
                          >
                            {dirtyIds.has(h.id) ? `• ${label}` : label}
                          </button>
                        );
                      })
                    )}
                  </div>
                </div>

                {/* 右侧：当前机库编辑区 */}
                <div className="flex-1 min-h-0 overflow-auto pr-1 space-y-2.5" key={selectedId ?? "empty"}>
                  {!currentDraft || selectedId === null ? (
                    <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
                      还没有机库，点左上角「新建机库」开始
                    </div>
                  ) : (
                    <>
                      {/* 所在星系 */}
                      <div className="p-3 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] space-y-2">
                        <div className="font-semibold text-[var(--text-bright)]">所在星系（成本指数）</div>
                        <div className="flex items-center gap-2">
                          <span className="flex-1 truncate text-[var(--text-primary)]">
                            {currentDraft.system_name || "未设置"}
                          </span>
                          <RhineButton size="compact" onClick={() => setSysPickerOpen(true)}>
                            选择星系…
                          </RhineButton>
                          <RhineButton
                            size="compact"
                            disabled={!currentDraft.system_id}
                            onClick={() => patchDraft(selectedId, { system_id: null, system_name: "" })}
                          >
                            清除
                          </RhineButton>
                        </div>
                      </div>

                      {/* 设施类型 */}
                      <div className="p-3 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] space-y-2">
                        <div className="font-semibold text-[var(--text-bright)]">设施类型（结构本体加成）</div>
                        <div className="grid grid-cols-[72px_1fr] gap-2 items-center">
                          <span className="text-right text-[var(--text-secondary)]">设施类型:</span>
                          <select
                            value={currentDraft.facility_type}
                            onChange={(e) => patchDraft(selectedId, { facility_type: e.target.value, rigs: [] })}
                            className="w-[240px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
                          >
                            {FACILITY_OPTIONS.map((f) => (
                              <option key={f.value} value={f.value}>
                                {f.label}
                              </option>
                            ))}
                          </select>
                          <span className="text-right text-[var(--text-secondary)]">本体加成:</span>
                          <span className="text-[var(--text-secondary)]">
                            {getBaseBonusText(currentDraft.facility_type)}
                          </span>
                        </div>
                      </div>

                      {/* 设施税（百分数单位，0.25 表示 0.25%） */}
                      <div className="p-3 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] space-y-2">
                        <div className="font-semibold text-[var(--text-bright)]">设施税</div>
                        <div className="flex flex-wrap items-center gap-2.5">
                          <input
                            type="number"
                            min={0}
                            max={100}
                            step={0.05}
                            disabled={currentDraft.tax_follow_default}
                            value={currentDraft.tax_value}
                            onChange={(e) => patchDraft(selectedId, { tax_value: Number(e.target.value) })}
                            className="w-[120px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 tabular-nums disabled:opacity-45 outline-none focus:border-[var(--primary)]"
                          />
                          <span className="text-[var(--text-secondary)]">%</span>
                          <label className="flex items-center gap-1.5 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={currentDraft.tax_follow_default}
                              onChange={(e) => patchDraft(selectedId, { tax_follow_default: e.target.checked })}
                              className="accent-[var(--primary)]"
                            />
                            跟随默认（不单独设置）
                          </label>
                        </div>
                      </div>

                      {/* 结构改装件 */}
                      <div className="p-3 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] space-y-2">
                        <div className="font-semibold text-[var(--text-bright)]">结构改装件（每制造类别最多 1 个）</div>
                        {currentDraft.facility_type === "npc" ? (
                          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                            NPC 空间站不可装配结构改装件
                          </div>
                        ) : rigGroups.length === 0 ? (
                          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                            暂无可装配改件目录（若刚启动或未同步，请先运行数据初始化）
                          </div>
                        ) : (
                          <div className="space-y-2">
                            {rigGroups.map((group) => (
                              <div
                                key={group.key}
                                className="p-2 rounded-[2px] bg-[var(--bg-dark)]/50 border border-[var(--border)]/70 space-y-1"
                              >
                                <div className="font-medium text-[var(--primary)]" style={{ fontSize: "var(--fs-sm)" }}>
                                  {group.label}
                                </div>
                                {group.items.map((item) => {
                                  const checked = currentDraft.rigs.includes(item.type_id);
                                  return (
                                    <label
                                      key={item.type_id}
                                      className="flex items-start gap-1.5 cursor-pointer"
                                      style={{ fontSize: "var(--fs-sm)" }}
                                    >
                                      <input
                                        type="checkbox"
                                        checked={checked}
                                        onChange={(e) =>
                                          toggleRig(
                                            selectedId,
                                            item,
                                            e.target.checked,
                                            rigCatalogs[currentDraft.facility_type] || []
                                          )
                                        }
                                        className="mt-0.5 accent-[var(--primary)]"
                                      />
                                      <span className="text-[var(--text-primary)]">{formatRigLabel(item)}</span>
                                    </label>
                                  );
                                })}
                              </div>
                            ))}
                          </div>
                        )}
                      </div>

                      {/* 实时加成汇总 */}
                      <div className="text-[var(--text-secondary)] px-1" style={{ fontSize: "var(--fs-sm)" }}>
                        {summaryText}
                      </div>
                    </>
                  )}
                </div>
              </div>
            ) : (
              /* Tab 2: 4 类默认机库 */
              <div className="p-4 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] space-y-3">
                <div className="font-semibold text-[var(--text-bright)]">
                  默认机库（决定材料来源 / 产品去向）
                </div>
                <div className="space-y-2.5 max-w-[460px]">
                  {DEFAULT_HANGAR_ROWS.map((row) => (
                    <div key={row.key} className="grid grid-cols-[140px_1fr] gap-3 items-center">
                      <span className="text-right text-[var(--text-primary)]">{row.label}:</span>
                      <select
                        value={defaults[row.key]}
                        onChange={(e) => {
                          setDefaults((prev) => ({
                            ...prev,
                            [row.key]: e.target.value ? Number(e.target.value) : "",
                          }));
                          setDefaultsDirty(true);
                        }}
                        className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
                      >
                        <option value="">未指定</option>
                        {hangars.map((h) => (
                          <option key={h.id} value={h.id}>
                            {h.name}
                          </option>
                        ))}
                      </select>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* 删除确认条（两步确认） */}
          {deleteTarget && (
            <div className="shrink-0 p-3 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--accent-orange)] space-y-2">
              <div className="font-semibold text-[var(--accent-orange)]">
                {deleteTarget.references.length > 0
                  ? `「${deleteTarget.name}」正被以下位置引用：`
                  : `删除机库「${deleteTarget.name}」及其所有物品？`}
              </div>
              {deleteTarget.references.length > 0 && (
                <>
                  <ul className="pl-5 space-y-0.5 text-[var(--text-primary)]" style={{ fontSize: "var(--fs-sm)" }}>
                    {deleteTarget.references.map((ref, i) => (
                      <li key={i}>• {ref}</li>
                    ))}
                  </ul>
                  <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                    删除会一并移除该机库内的物品与蓝图（不可撤销）。
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="shrink-0 text-[var(--text-primary)]">将上述引用改为：</span>
                    <select
                      value={deleteTarget.repointTo}
                      onChange={(e) =>
                        setDeleteTarget((prev) =>
                          prev ? { ...prev, repointTo: e.target.value ? Number(e.target.value) : "" } : null
                        )
                      }
                      className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
                    >
                      <option value="">不修改（保留原引用）</option>
                      {otherHangars.map((h) => (
                        <option key={h.id} value={h.id}>
                          {h.name}
                        </option>
                      ))}
                    </select>
                  </div>
                </>
              )}
              <div className="flex justify-end gap-2">
                <RhineButton size="compact" variant="danger" onClick={() => void confirmDelete()}>
                  删除
                </RhineButton>
                <RhineButton size="compact" onClick={() => setDeleteTarget(null)}>
                  取消删除
                </RhineButton>
              </div>
            </div>
          )}
        </div>
      </RhineDialog>

      <SystemSearchDialog
        open={sysPickerOpen}
        onOpenChange={setSysPickerOpen}
        onSelect={(sys) => {
          if (selectedId === null) return;
          const display = sys.zh_name || sys.name || String(sys.solar_system_id);
          patchDraft(selectedId, { system_id: sys.solar_system_id, system_name: display });
        }}
      />
    </>
  );
};
