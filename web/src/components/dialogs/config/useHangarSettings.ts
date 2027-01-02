/**
 * 机库设置对话框的状态、数据加载、草稿编辑、删除与保存逻辑。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useShellStore } from "../../../stores/useShellStore";
import { apiGet, apiSend } from "../../../lib/api";
import {
  FACILITY_OPTIONS,
  parseEsiBinding,
  parseRigIds,
  type HangarDraft,
  type HangarEsiBinding,
  type HangarRow,
  type RigCatalogItem,
} from "./hangarSchema";

export interface EsiPreviewGroupLite {
  key: string;
  label: string;
  location_id?: number | null;
  location_name?: string;
  location_flag?: string;
  division?: string;
  count: number;
}

export interface EsiCharOption {
  character_id: number;
  character_name: string;
}

export function useHangarSettings() {
  const { t, i18n } = useTranslation();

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
  const inlineBusyRef = useRef(false);
  const deletingRef = useRef(false);
  const refCheckingRef = useRef(false);

  // ESI 绑定预览与角色列表
  const [esiChars, setEsiChars] = useState<EsiCharOption[]>([]);
  const [esiPreviewLoading, setEsiPreviewLoading] = useState(false);
  const [esiPreviewError, setEsiPreviewError] = useState("");
  const [esiPreviewGroups, setEsiPreviewGroups] = useState<EsiPreviewGroupLite[]>([]);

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
          system_name: h.system_name || "",
          facility_type: h.facility_type || "npc",
          tax_follow_default: taxRaw === null || taxRaw === undefined,
          tax_value: taxRaw === null || taxRaw === undefined ? 0.25 : Number(taxRaw),
          rigs: parseRigIds(h.rigs),
          esi_binding: parseEsiBinding(h.esi_binding),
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
      setError(i18n.t("dialogs.config.useHangarSettings.loadError", { error: String(err) }));
    }
  }, [i18n]);

  useEffect(() => {
    if (!open) return;
    setTab(0);
    setInlineMode(null);
    setDeleteTarget(null);
    setError("");
    setEsiPreviewError("");
    setEsiPreviewGroups([]);
    void loadHangars();
    void apiGet<{ accounts?: EsiCharOption[] }>("/api/system/esi/status")
      .then((res) => {
        setEsiChars(Array.isArray(res.accounts) ? res.accounts : []);
      })
      .catch(() => {
        setEsiChars([]);
      });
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
      const updatedCur: HangarDraft = { ...cur, ...partial };
      const next: Record<number, HangarDraft> = { ...prev, [id]: updatedCur };

      const sharedPatch: Partial<HangarDraft> = {};
      if ("system_id" in partial) sharedPatch.system_id = partial.system_id;
      if ("system_name" in partial) sharedPatch.system_name = partial.system_name;
      if ("facility_type" in partial) sharedPatch.facility_type = partial.facility_type;
      if ("tax_follow_default" in partial) sharedPatch.tax_follow_default = partial.tax_follow_default;
      if ("tax_value" in partial) sharedPatch.tax_value = partial.tax_value;
      if ("rigs" in partial) sharedPatch.rigs = partial.rigs;

      const locId = Number(updatedCur.esi_binding?.location_id ?? 0);
      if (locId > 0 && Object.keys(sharedPatch).length > 0) {
        for (const [key, draft] of Object.entries(prev)) {
          const otherId = Number(key);
          if (otherId === id) continue;
          if (Number(draft.esi_binding?.location_id ?? 0) === locId) {
            next[otherId] = { ...draft, ...sharedPatch };
          }
        }
      }
      return next;
    });
    setDirtyIds((prev) => {
      const next = new Set(prev);
      next.add(id);
      return next;
    });
  };

  const patchEsiBinding = (id: number, partial: Partial<HangarEsiBinding>) => {
    const cur = drafts[id];
    if (!cur) return;
    patchDraft(id, {
      esi_binding: {
        ...cur.esi_binding,
        ...partial,
      },
    });
  };

  const fetchEsiPreview = async (hangarId: number) => {
    const cur = drafts[hangarId];
    if (!cur || cur.esi_binding.mode === "manual") return;
    setEsiPreviewLoading(true);
    setEsiPreviewError("");
    try {
      const params = new URLSearchParams();
      params.set("scope", cur.esi_binding.mode);
      params.set("kind", "items");
      if (cur.esi_binding.char_id) params.set("char_id", String(cur.esi_binding.char_id));
      const res = await apiGet<{
        ok?: boolean;
        corp_id?: number | null;
        groups?: EsiPreviewGroupLite[];
        warnings?: string[];
        divisions_warning?: string | null;
        error?: string;
        message?: string;
      }>(`/api/inventory/esi/preview?${params.toString()}`);
      if (res.ok === false) {
        setEsiPreviewGroups([]);
        setEsiPreviewError(res.error || res.message || t("dialogs.config.useHangarSettings.esiPreviewFailed"));
        return;
      }
      if (res.corp_id && cur.esi_binding.mode === "corp") {
        patchEsiBinding(hangarId, { corporation_id: Number(res.corp_id) });
      }
      const groups = Array.isArray(res.groups) ? res.groups : [];
      setEsiPreviewGroups(groups);
      const warns = [...(res.warnings ?? []), ...(res.divisions_warning ? [res.divisions_warning] : [])].filter(Boolean);
      if (groups.length === 0) {
        setEsiPreviewError(t("dialogs.config.useHangarSettings.esiPreviewEmpty"));
      } else {
        if (warns.length > 0) setEsiPreviewError(warns.join(t("dialogs.config.useHangarSettings.esiPreviewWarnSep")));
        pushToast(
          t("dialogs.config.useHangarSettings.esiPreviewSuccessTitle"),
          t("dialogs.config.useHangarSettings.esiPreviewSuccessMsg", { count: groups.length }),
          "success"
        );
      }
    } catch (err) {
      setEsiPreviewGroups([]);
      setEsiPreviewError(String(err));
    } finally {
      setEsiPreviewLoading(false);
    }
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
    const taxStr = currentDraft.tax_follow_default
      ? i18n.t("dialogs.config.useHangarSettings.summaryTaxFollowDefault")
      : `${currentDraft.tax_value.toFixed(3)}%`;
    return i18n.t("dialogs.config.useHangarSettings.summary", {
      mat: matMult.toFixed(4),
      time: timeMult.toFixed(4),
      cost: costMult.toFixed(4),
      tax: taxStr,
    });
  }, [currentDraft, rigCatalogs, i18n.language]);

  const handleInlineSubmit = async () => {
    if (inlineBusyRef.current) return;
    const name = inlineName.trim();
    if (!name) return;
    inlineBusyRef.current = true;
    setError("");
    try {
      if (inlineMode === "new") {
        const res = await apiSend<{ id: number }>("POST", "/api/system/hangars", { name });
        setInlineMode(null);
        setInlineName("");
        pushToast(
          t("dialogs.config.useHangarSettings.toastTitle"),
          t("dialogs.config.useHangarSettings.createSuccess", { name }),
          "success"
        );
        await loadHangars(res.id);
      } else if (inlineMode === "rename" && selectedId !== null) {
        await apiSend("PATCH", `/api/system/hangars/${selectedId}`, { name });
        setInlineMode(null);
        setInlineName("");
        pushToast(
          t("dialogs.config.useHangarSettings.toastTitle"),
          t("dialogs.config.useHangarSettings.renameSuccess", { name }),
          "success"
        );
        await loadHangars(selectedId);
      }
    } catch (err) {
      setError(t("dialogs.config.useHangarSettings.operationFailed", { error: String(err) }));
    } finally {
      inlineBusyRef.current = false;
    }
  };

  const requestDelete = async () => {
    if (selectedId === null || refCheckingRef.current || deletingRef.current) return;
    const draft = drafts[selectedId];
    if (!draft) return;
    refCheckingRef.current = true;
    setError("");
    let refs: string[] = [];
    try {
      const res = await apiGet<{ references?: string[]; items?: string[] } | string[]>(
        `/api/system/hangars/${selectedId}/references`
      );
      refs = Array.isArray(res) ? res : res.references || res.items || [];
    } catch (err) {
      setError(t("dialogs.config.useHangarSettings.refCheckFailed", { error: String(err) }));
      return;
    } finally {
      refCheckingRef.current = false;
    }
    setDeleteTarget({
      id: selectedId,
      name: draft.name,
      references: refs,
      repointTo: "",
    });
  };

  const confirmDelete = async () => {
    if (!deleteTarget || deletingRef.current) return;
    deletingRef.current = true;
    setError("");
    try {
      const query =
        deleteTarget.references.length > 0 && deleteTarget.repointTo !== ""
          ? `?repoint_to=${encodeURIComponent(String(deleteTarget.repointTo))}`
          : "";
      await apiSend("DELETE", `/api/system/hangars/${deleteTarget.id}${query}`);
      pushToast(
        t("dialogs.config.useHangarSettings.toastTitle"),
        t("dialogs.config.useHangarSettings.deleteSuccess", { name: deleteTarget.name }),
        "info"
      );
      setDeleteTarget(null);
      await loadHangars();
    } catch (err) {
      setError(t("dialogs.config.useHangarSettings.deleteError", { error: String(err) }));
    } finally {
      deletingRef.current = false;
    }
  };

  const saveAll = async () => {
    if (saving) return;
    setSaving(true);
    setError("");
    const savedIds: number[] = [];
    try {
      for (const hid of Array.from(dirtyIds)) {
        const d = drafts[hid];
        if (!d) {
          savedIds.push(hid);
          continue;
        }
        await apiSend("PATCH", `/api/system/hangars/${hid}`, {
          name: d.name,
          system_id: d.system_id,
          facility_type: d.facility_type,
          facility_tax: d.tax_follow_default ? null : d.tax_value,
          rigs: d.facility_type === "npc" ? [] : d.rigs,
          esi_binding: d.esi_binding.mode === "manual" ? { mode: "manual" } : d.esi_binding,
        });
        savedIds.push(hid);
      }
      if (defaultsDirty) {
        await apiSend("PUT", "/api/system/hangars/defaults", {
          research: defaults.research === "" ? null : Number(defaults.research),
          mat: defaults.mat === "" ? null : Number(defaults.mat),
          output: defaults.output === "" ? null : Number(defaults.output),
          trade: defaults.trade === "" ? null : Number(defaults.trade),
        });
        setDefaultsDirty(false);
      }
      if (savedIds.length > 0) {
        setDirtyIds((prev) => {
          const next = new Set(prev);
          for (const sid of savedIds) next.delete(sid);
          return next;
        });
      }
      pushToast(
        t("dialogs.config.useHangarSettings.toastTitle"),
        t("dialogs.config.useHangarSettings.saveSuccess"),
        "success"
      );
      closeDialog();
    } catch (err) {
      if (savedIds.length > 0) {
        setDirtyIds((prev) => {
          const next = new Set(prev);
          for (const sid of savedIds) next.delete(sid);
          return next;
        });
      }
      setError(t("dialogs.config.useHangarSettings.saveError", { error: String(err) }));
    } finally {
      setSaving(false);
    }
  };

  const requestClose = useCallback(async () => {
    if (dirtyIds.size > 0 || defaultsDirty) {
      const ok = await useShellStore.getState().openConfirm({
        title: t("dialogs.config.useHangarSettings.unsavedCloseTitle"),
        message: t("dialogs.config.useHangarSettings.unsavedCloseMsg"),
        danger: true,
      });
      if (!ok) return;
    }
    closeDialog();
  }, [dirtyIds.size, defaultsDirty, closeDialog, t]);

  const otherHangars = deleteTarget ? hangars.filter((h) => h.id !== deleteTarget.id) : [];

  return {
    open,
    closeDialog,
    requestClose,
    tab,
    setTab,
    hangars,
    drafts,
    dirtyIds,
    selectedId,
    setSelectedId,
    defaults,
    setDefaults,
    defaultsDirty,
    setDefaultsDirty,
    inlineMode,
    setInlineMode,
    inlineName,
    setInlineName,
    sysPickerOpen,
    setSysPickerOpen,
    rigCatalogs,
    deleteTarget,
    setDeleteTarget,
    saving,
    error,
    currentDraft,
    rigGroups,
    summaryText,
    patchDraft,
    patchEsiBinding,
    esiChars,
    esiPreviewLoading,
    esiPreviewError,
    setEsiPreviewError,
    esiPreviewGroups,
    setEsiPreviewGroups,
    fetchEsiPreview,
    toggleRig,
    handleInlineSubmit,
    requestDelete,
    confirmDelete,
    saveAll,
    loadHangars,
    otherHangars,
  };
}
