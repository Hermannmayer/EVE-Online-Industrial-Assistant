/**
 * 人物设置对话框的状态、数据加载、费率计算请求与保存逻辑。
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useShellStore } from "../../../stores/useShellStore";
import { apiGet, apiSend } from "../../../lib/api";
import {
  DEFAULT_SLOT_TITLES,
  FALLBACK_HUBS,
  makeDefaultChar,
  normalizeSchema,
  type CharSchema,
} from "./charSchema";

export function useCharSettings() {
  const { t, i18n } = useTranslation();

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
  const [esiMeta, setEsiMeta] = useState<Record<string, { esi_character_id?: number; esi_name?: string }>>({});
  const [orphanNames, setOrphanNames] = useState<string[]>([]);
  const [orphanCounts, setOrphanCounts] = useState<Record<string, number>>({});
  const [renamingChar, setRenamingChar] = useState(false);
  const [renameDraft, setRenameDraft] = useState("");
  const [renameBusy, setRenameBusy] = useState(false);
  const [addingChar, setAddingChar] = useState(false);
  const [newCharName, setNewCharName] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [tab, setTab] = useState<0 | 1 | 2 | "esi">(0);
  const [catIndex, setCatIndex] = useState(0);
  const [marketResults, setMarketResults] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [esiBusy, setEsiBusy] = useState(false);
  const [esiStatus, setEsiStatus] = useState("");
  const [error, setError] = useState("");

  const calcTimerRef = useRef<number | null>(null);
  const calcReqIdRef = useRef(0);
  const rawMarketRef = useRef<Record<string, string | Record<string, unknown>>>({});

  const charMap = useMemo(
    () =>
      rootData.characters && typeof rootData.characters === "object"
        ? (rootData.characters as Record<string, Record<string, unknown>>)
        : {},
    [rootData]
  );

  const currentChar = selected ? charMap[selected] || null : null;

  const reloadCharacters = async () => {
    try {
      const res = await apiGet<{
        names: string[];
        data: Record<string, unknown>;
        esi_meta?: Record<string, { esi_character_id?: number; esi_name?: string }>;
        orphan_names?: string[];
        orphan_counts?: Record<string, number>;
      }>("/api/system/characters");
      const raw = res.data && typeof res.data === "object" ? res.data : {};
      const wrapped = raw.characters && typeof raw.characters === "object" ? raw : { characters: raw };
      const cmap = wrapped.characters as Record<string, Record<string, unknown>>;
      const list = res.names?.length ? res.names : Object.keys(cmap);
      setRootData(wrapped);
      setNames(list);
      setEsiMeta(res.esi_meta && typeof res.esi_meta === "object" ? res.esi_meta : {});
      setOrphanNames(Array.isArray(res.orphan_names) ? res.orphan_names : []);
      setOrphanCounts(res.orphan_counts && typeof res.orphan_counts === "object" ? res.orphan_counts : {});
      setSelected((prev) => (prev && list.includes(prev) ? prev : list[0] || ""));
    } catch (err) {
      setError(i18n.t("dialogs.config.useCharSettings.loadError", { error: String(err) }));
    }
  };

  useEffect(() => {
    if (!open) return;
    setTab(0);
    setCatIndex(0);
    setConfirmDelete(false);
    setAddingChar(false);
    setRenamingChar(false);
    setRenameDraft("");
    setNewCharName("");
    setError("");
    setSchemaError("");
    setEsiStatus("");

    void apiGet<Record<string, unknown>>("/api/system/characters/schema")
      .then((res) => setSchema(normalizeSchema(res)))
      .catch((err) =>
        setSchemaError(i18n.t("dialogs.config.useCharSettings.schemaError", { error: String(err) }))
      );

    void reloadCharacters();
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

  const formatMarketFees = (row: Record<string, unknown>) => {
    const broker = Number(row.broker_fee ?? row.broker ?? 0);
    const tax = Number(row.sales_tax ?? row.tax ?? 0);
    const relist = Number(row.relist_discount ?? row.relist ?? 0);
    const maxOrders = Number(row.max_orders ?? 15);
    return i18n.t("dialogs.config.useCharSettings.marketFees", {
      broker: broker.toFixed(2),
      tax: tax.toFixed(2),
      relist: relist.toFixed(0),
      maxOrders,
    });
  };

  useEffect(() => {
    if (!open || !currentChar) return;
    if (calcTimerRef.current) window.clearTimeout(calcTimerRef.current);
    let cancelled = false;
    calcTimerRef.current = window.setTimeout(() => {
      const reqId = ++calcReqIdRef.current;
      void apiSend<Record<string, unknown>>("POST", "/api/system/characters/calc-market", {
        skills: currentSkills,
        standings: currentMarket,
      })
        .then((res) => {
          if (cancelled || reqId !== calcReqIdRef.current) return;
          const next: Record<string, string> = {};
          const rawResults: Record<string, string | Record<string, unknown>> = {};
          const items = (res.results ?? res.hubs ?? res) as Record<string, unknown>;
          if (Array.isArray(items)) {
            schema.trade_hubs.forEach((h, idx) => {
              const row = items[idx] as Record<string, unknown> | string | undefined;
              if (typeof row === "string") {
                next[h.key] = row;
                rawResults[h.key] = row;
              } else if (row && typeof row === "object") {
                rawResults[h.key] = row;
                next[h.key] = formatMarketFees(row);
              }
            });
          } else if (items && typeof items === "object") {
            for (const h of schema.trade_hubs) {
              const row = items[h.key] as Record<string, unknown> | string | undefined;
              if (typeof row === "string") {
                next[h.key] = row;
                rawResults[h.key] = row;
              } else if (row && typeof row === "object") {
                rawResults[h.key] = row;
                next[h.key] = formatMarketFees(row);
              }
            }
          }
          rawMarketRef.current = rawResults;
          setMarketResults(next);
        })
        .catch(() => {
          // calc-market 未就绪时保持空或上次结果，不中断编辑
        });
    }, 150);
    return () => {
      cancelled = true;
      if (calcTimerRef.current) window.clearTimeout(calcTimerRef.current);
    };
  }, [open, currentChar, currentSkills, currentMarket, schema.trade_hubs]);

  useEffect(() => {
    if (Object.keys(rawMarketRef.current).length === 0) return;
    const next: Record<string, string> = {};
    for (const [key, row] of Object.entries(rawMarketRef.current)) {
      next[key] = typeof row === "string" ? row : formatMarketFees(row);
    }
    setMarketResults(next);
  }, [i18n.language]);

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

  const applyCharSyncResponse = (res: {
    data?: Record<string, unknown>;
    names?: string[];
    esi_meta?: Record<string, { esi_character_id?: number; esi_name?: string }>;
    orphan_names?: string[];
    orphan_counts?: Record<string, number>;
  }, nextSelected?: string) => {
    if (res.data) setRootData(res.data);
    if (Array.isArray(res.names)) setNames(res.names);
    if (res.esi_meta) setEsiMeta(res.esi_meta);
    if (Array.isArray(res.orphan_names)) setOrphanNames(res.orphan_names);
    if (res.orphan_counts) setOrphanCounts(res.orphan_counts);
    if (nextSelected) setSelected(nextSelected);
  };

  const confirmRename = async () => {
    const trimmed = renameDraft.trim();
    if (!selected || !trimmed || trimmed === selected) {
      setRenamingChar(false);
      setRenameDraft("");
      return;
    }
    if (charMap[trimmed]) {
      setError(t("dialogs.config.useCharSettings.characterExists", { name: trimmed }));
      return;
    }
    setRenameBusy(true);
    setError("");
    try {
      const res = await apiSend<{
        ok: boolean;
        new_name: string;
        updated_plans: number;
        names: string[];
        data: Record<string, unknown>;
        esi_meta?: Record<string, { esi_character_id?: number; esi_name?: string }>;
        orphan_names?: string[];
        orphan_counts?: Record<string, number>;
      }>("POST", "/api/system/characters/rename", {
        old_name: selected,
        new_name: trimmed,
      });
      applyCharSyncResponse(res, res.new_name);
      setRenamingChar(false);
      setRenameDraft("");
      pushToast(
        t("dialogs.config.useCharSettings.renameSuccessTitle"),
        t("dialogs.config.useCharSettings.renameSuccessMsg", {
          name: res.new_name,
          count: res.updated_plans ?? 0,
        }),
        "success"
      );
    } catch (err) {
      setError(String(err));
    } finally {
      setRenameBusy(false);
    }
  };

  const adoptOrphan = async (orphanName: string, mergeFrom?: string) => {
    setRenameBusy(true);
    setError("");
    try {
      const res = await apiSend<{
        ok: boolean;
        character_name: string;
        updated_plans: number;
        names: string[];
        data: Record<string, unknown>;
        esi_meta?: Record<string, { esi_character_id?: number; esi_name?: string }>;
        orphan_names?: string[];
        orphan_counts?: Record<string, number>;
      }>("POST", "/api/system/characters/adopt-orphan", {
        orphan_name: orphanName,
        ...(mergeFrom ? { merge_from: mergeFrom } : {}),
      });
      applyCharSyncResponse(res, res.character_name);
      pushToast(
        mergeFrom
          ? t("dialogs.config.useCharSettings.adoptMergedTitle")
          : t("dialogs.config.useCharSettings.adoptCreatedTitle"),
        mergeFrom
          ? t("dialogs.config.useCharSettings.adoptMergedMsg", { from: mergeFrom, to: res.character_name })
          : t("dialogs.config.useCharSettings.adoptCreatedMsg", { name: res.character_name }),
        "success"
      );
    } catch (err) {
      setError(String(err));
    } finally {
      setRenameBusy(false);
    }
  };

  const confirmAddCharacter = () => {
    const trimmed = newCharName.trim();
    if (!trimmed) return;
    if (charMap[trimmed]) {
      setError(t("dialogs.config.useCharSettings.characterExists", { name: trimmed }));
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
    setConfirmDelete(false);
  };

  const runEsiImport = async (forceBrowser: boolean) => {
    if (esiBusy) return;
    setEsiBusy(true);
    setError("");
    setEsiStatus(
      forceBrowser
        ? t("dialogs.config.useCharSettings.esiWaitingAuthorization")
        : t("dialogs.config.useCharSettings.esiRefreshing")
    );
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
      if (res.current) setSelected(res.current);
      if ((res as { esi_name?: string }).esi_name && res.current) {
        const ename = (res as { esi_name?: string }).esi_name;
        setEsiMeta((prev) => ({
          ...prev,
          [res.current]: { ...prev[res.current], esi_name: ename },
        }));
      }
      setEsiStatus(res.note || t("dialogs.config.useCharSettings.esiImported"));
      pushToast(
        t("dialogs.config.useCharSettings.esiImportDoneTitle"),
        res.note || res.character_name,
        "success"
      );
    } catch (err) {
      setEsiStatus("");
      setError(t("dialogs.config.useCharSettings.esiImportError", { error: String(err) }));
    } finally {
      setEsiBusy(false);
    }
  };

  const saveAll = async () => {
    setSaving(true);
    setError("");
    try {
      await apiSend("PUT", "/api/system/characters", { data: rootData });
      pushToast(
        t("dialogs.config.useCharSettings.saveToastTitle"),
        t("dialogs.config.useCharSettings.saveToastMessage"),
        "success"
      );
      closeDialog();
    } catch (err) {
      setError(t("dialogs.config.useCharSettings.saveError", { error: String(err) }));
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

  return {
    open,
    closeDialog,
    schema,
    schemaError,
    names,
    selected,
    setSelected,
    esiMeta,
    orphanNames,
    orphanCounts,
    renamingChar,
    setRenamingChar,
    renameDraft,
    setRenameDraft,
    renameBusy,
    addingChar,
    setAddingChar,
    newCharName,
    setNewCharName,
    confirmDelete,
    setConfirmDelete,
    tab,
    setTab,
    catIndex,
    setCatIndex,
    marketResults,
    saving,
    esiBusy,
    esiStatus,
    error,
    currentChar,
    currentSkills,
    currentMarket,
    currentImplants,
    allSkillsZero,
    activeCategory,
    canDelete,
    confirmRename,
    adoptOrphan,
    confirmAddCharacter,
    executeDeleteCharacter,
    runEsiImport,
    setSkillLevel,
    setImplantSlot,
    setHubStanding,
    reloadCharacters,
    saveAll,
  };
}
