/**
 * 机库设置的设施类型、默认机库与改装件辅助类型和函数。
 */

import i18n from "../../../i18n";

export type HangarEsiMode = "manual" | "personal" | "corp";

export interface HangarEsiBinding {
  mode: HangarEsiMode;
  char_id?: number;
  corporation_id?: number;
  char_name?: string;
  location_id?: number;
  location_name?: string;
  location_flag?: string;
  division?: string;
  division_label?: string;
  include_containers?: boolean;
  sync_blueprints?: boolean;
  last_synced_at?: string;
}

export interface HangarRow {
  id: number;
  name: string;
  system_id?: number | null;
  solar_system_id?: number | null;
  system_name?: string;
  facility_type?: string;
  facility_tax?: number | null;
  rigs?: number[];
  esi_binding?: HangarEsiBinding | string | null;
}

export const ESI_BINDING_MODE_OPTIONS: { value: HangarEsiMode; label: string }[] = [
  {
    value: "manual",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.esiMode.manual");
    },
  },
  {
    value: "personal",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.esiMode.personal");
    },
  },
  {
    value: "corp",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.esiMode.corp");
    },
  },
];

export const CORP_DIVISION_OPTIONS: { value: string; label: string }[] = [
  {
    value: "CorpSAG1",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.corpDivision.CorpSAG1");
    },
  },
  {
    value: "CorpSAG2",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.corpDivision.CorpSAG2");
    },
  },
  {
    value: "CorpSAG3",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.corpDivision.CorpSAG3");
    },
  },
  {
    value: "CorpSAG4",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.corpDivision.CorpSAG4");
    },
  },
  {
    value: "CorpSAG5",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.corpDivision.CorpSAG5");
    },
  },
  {
    value: "CorpSAG6",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.corpDivision.CorpSAG6");
    },
  },
  {
    value: "CorpSAG7",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.corpDivision.CorpSAG7");
    },
  },
  { value: "CorpDeliveries", label: "CorpDeliveries" },
];

/** 解析并归一化后端返回的机库 esi_binding 字段。 */
export function parseEsiBinding(raw: unknown): HangarEsiBinding {
  let obj: Record<string, unknown> | null = null;
  if (raw && typeof raw === "object" && !Array.isArray(raw)) {
    obj = raw as Record<string, unknown>;
  } else if (typeof raw === "string" && raw.trim()) {
    try {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        obj = parsed as Record<string, unknown>;
      }
    } catch {
      obj = null;
    }
  }
  if (!obj) return { mode: "manual" };
  const modeRaw = String(obj.mode ?? "manual");
  const mode: HangarEsiMode =
    modeRaw === "personal" || modeRaw === "corp" ? modeRaw : "manual";
  const charId = obj.char_id != null && Number.isFinite(Number(obj.char_id)) ? Number(obj.char_id) : undefined;
  const corpId =
    obj.corporation_id != null && Number.isFinite(Number(obj.corporation_id))
      ? Number(obj.corporation_id)
      : undefined;
  const locationId =
    obj.location_id != null && Number.isFinite(Number(obj.location_id)) ? Number(obj.location_id) : undefined;
  return {
    mode,
    char_id: charId,
    corporation_id: corpId,
    char_name: typeof obj.char_name === "string" && obj.char_name.trim() ? obj.char_name.trim() : undefined,
    location_id: locationId,
    location_name:
      typeof obj.location_name === "string" && obj.location_name.trim() ? obj.location_name.trim() : undefined,
    location_flag:
      typeof obj.location_flag === "string" && obj.location_flag.trim() ? obj.location_flag.trim() : undefined,
    division: typeof obj.division === "string" && obj.division.trim() ? obj.division.trim() : undefined,
    division_label:
      typeof obj.division_label === "string" && obj.division_label.trim() ? obj.division_label.trim() : undefined,
    include_containers: typeof obj.include_containers === "boolean" ? obj.include_containers : undefined,
    sync_blueprints: typeof obj.sync_blueprints === "boolean" ? obj.sync_blueprints : undefined,
    last_synced_at:
      typeof obj.last_synced_at === "string" && obj.last_synced_at.trim() ? obj.last_synced_at.trim() : undefined,
  };
}

export interface RigCatalogItem {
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

export interface HangarDraft {
  name: string;
  system_id: number | null;
  system_name: string;
  facility_type: string;
  tax_follow_default: boolean;
  tax_value: number;
  rigs: number[];
  esi_binding: HangarEsiBinding;
}

export const FACILITY_OPTIONS: { value: string; label: string; mat: number; cost: number; time: number }[] = [
  {
    value: "npc",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.facility.npc");
    },
    mat: 1.0,
    cost: 1.0,
    time: 1.0,
  },
  {
    value: "raitaru",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.facility.raitaru");
    },
    mat: 0.99,
    cost: 0.97,
    time: 0.85,
  },
  {
    value: "azbel",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.facility.azbel");
    },
    mat: 0.99,
    cost: 0.96,
    time: 0.8,
  },
  {
    value: "sotiyo",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.facility.sotiyo");
    },
    mat: 0.99,
    cost: 0.95,
    time: 0.7,
  },
];

export const DEFAULT_HANGAR_ROWS: { key: "research" | "mat" | "output" | "trade"; label: string }[] = [
  {
    key: "research",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.defaultHangar.research");
    },
  },
  {
    key: "mat",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.defaultHangar.mat");
    },
  },
  {
    key: "output",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.defaultHangar.output");
    },
  },
  {
    key: "trade",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.defaultHangar.trade");
    },
  },
];

export function getBaseBonusText(ftype: string): string {
  const hit = FACILITY_OPTIONS.find((f) => f.value === ftype);
  if (!hit || hit.value === "npc") return i18n.t("dialogs.config.hangarSchema.baseBonus.npc");
  return i18n.t("dialogs.config.hangarSchema.baseBonus.text", {
    mat: hit.mat,
    cost: hit.cost,
    time: hit.time,
  });
}

export function formatRigLabel(item: RigCatalogItem): string {
  const parts: string[] = [];
  if (item.mat_bonus) {
    const value = `${item.mat_bonus > 0 ? "+" : ""}${item.mat_bonus.toFixed(1)}%`;
    parts.push(i18n.t("dialogs.config.hangarSchema.rig.mat", { value }));
  }
  if (item.time_bonus) {
    const value = `${item.time_bonus > 0 ? "+" : ""}${item.time_bonus.toFixed(0)}%`;
    parts.push(i18n.t("dialogs.config.hangarSchema.rig.time", { value }));
  }
  const bonus =
    parts.length > 0
      ? parts.join(i18n.t("dialogs.config.hangarSchema.rig.separator"))
      : i18n.t("dialogs.config.hangarSchema.rig.missingBonus");
  return i18n.t("dialogs.config.hangarSchema.rig.label", { name: item.zh_name, bonus });
}

export function parseRigIds(raw: unknown): number[] {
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
